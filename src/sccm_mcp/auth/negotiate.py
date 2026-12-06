"""HTTP Negotiate (SPNEGO: Kerberos, falling back to NTLM) via ``pyspnego``.

Kerberos is the recommended mechanism: it is a single round trip and works on any connection.
NTLM needs a multi-leg handshake bound to one TCP connection; it is supported on a best-effort
basis and is *unverified* against a real SMS Provider.

With no username/password the ambient credentials are used (Windows SSPI logon session or a
Kerberos ticket cache on Linux/macOS).
"""

from __future__ import annotations

import base64
import hashlib
import logging
from collections.abc import Generator

import httpx
import spnego
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from spnego.channel_bindings import GssChannelBindings

from sccm_mcp.errors import AuthenticationError

log = logging.getLogger("sccm_mcp.auth")
_MAX_LEGS = 4
_NO_CREDENTIALS = (
    "Could not build Negotiate (Kerberos/NTLM) credentials. Obtain a Kerberos ticket (kinit) or "
    "set SCCM_MCP_USERNAME and SCCM_MCP_PASSWORD. On Linux/macOS, using an existing Kerberos "
    "ticket requires pyspnego's 'kerberos' extra (system krb5 + gssapi libraries)."
)


def _challenge(response: httpx.Response) -> bytes | None:
    for value in response.headers.get_list("www-authenticate"):
        scheme, _, token = value.partition(" ")
        if scheme.lower() == "negotiate":
            token = token.strip()
            return base64.b64decode(token) if token else None
    return None


def _is_weak(alg: hashes.HashAlgorithm | None) -> bool:
    return alg is None or alg.name in ("md5", "sha1")


def tls_server_end_point(der_cert: bytes) -> GssChannelBindings:
    """Channel bindings per RFC 5929 (tls-server-end-point), as required by Extended Protection."""
    cert = x509.load_der_x509_certificate(der_cert)
    alg = cert.signature_hash_algorithm
    digest = hashlib.new("sha256" if _is_weak(alg) else alg.name, der_cert).digest()  # type: ignore[union-attr]
    return GssChannelBindings(application_data=b"tls-server-end-point:" + digest)


def _bindings(response: httpx.Response) -> GssChannelBindings | None:
    """Bindings for the TLS connection this response arrived on, or None if unavailable."""
    stream = response.extensions.get("network_stream")
    ssl_obj = stream.get_extra_info("ssl_object") if stream is not None else None
    der = ssl_obj.getpeercert(binary_form=True) if ssl_obj is not None else None
    return tls_server_end_point(der) if der else None


class NegotiateAuth(httpx.Auth):
    requires_response_body = False

    def __init__(self, username: str | None = None, password: str | None = None) -> None:
        self._username = username
        self._password = password

    def __repr__(self) -> str:  # never leak credentials
        masked = "***" if self._password else None
        return f"NegotiateAuth(username={self._username!r}, password={masked})"

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        # Unauthenticated probe: yields the server's TLS certificate for channel binding (EPA).
        probe = yield request
        bindings = _bindings(probe)
        if probe.status_code != 401:
            return
        try:
            ctx = spnego.client(
                username=self._username,
                password=self._password,
                hostname=request.url.host,
                service="HTTP",
                protocol="negotiate",
                channel_bindings=bindings,
            )
            out = ctx.step()
        except Exception as exc:  # pyspnego raises its own hierarchy, not httpx errors
            raise AuthenticationError(_NO_CREDENTIALS) from exc
        for leg in range(_MAX_LEGS):
            if out is None:
                return
            request.headers["Authorization"] = "Negotiate " + base64.b64encode(out).decode("ascii")
            # Debug only: which mechanism the token carries and what the server answered (no secrets).
            log.debug(
                "Negotiate leg %d: %s token, user=%r",
                leg + 1,
                "NTLM" if b"NTLMSSP" in out else "Kerberos/SPNEGO",
                self._username,
            )
            response = yield request
            log.debug(
                "Negotiate leg %d: HTTP %d, www-authenticate=%s",
                leg + 1,
                response.status_code,
                [
                    "Negotiate" if v.lower().startswith("negotiate") else "other"
                    for v in response.headers.get_list("www-authenticate")
                ],
            )
            if response.status_code != 401:
                return
            token = _challenge(response)
            if token is None:
                return
            try:
                out = ctx.step(token)
            except Exception as exc:
                raise AuthenticationError(_NO_CREDENTIALS) from exc
