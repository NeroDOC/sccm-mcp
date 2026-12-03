"""HTTP Negotiate (SPNEGO: Kerberos, falling back to NTLM) via ``pyspnego``.

Kerberos is the recommended mechanism: it is a single round trip and works on any connection.
NTLM needs a multi-leg handshake bound to one TCP connection; it is supported on a best-effort
basis and is *unverified* against a real SMS Provider.

With no username/password the ambient credentials are used (Windows SSPI logon session or a
Kerberos ticket cache on Linux/macOS).
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Generator

import httpx
import spnego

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


class NegotiateAuth(httpx.Auth):
    requires_response_body = False

    def __init__(self, username: str | None = None, password: str | None = None) -> None:
        self._username = username
        self._password = password

    def __repr__(self) -> str:  # never leak credentials
        masked = "***" if self._password else None
        return f"NegotiateAuth(username={self._username!r}, password={masked})"

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        try:
            ctx = spnego.client(
                username=self._username,
                password=self._password,
                hostname=request.url.host,
                service="HTTP",
                protocol="negotiate",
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
                [v.split(" ")[0] for v in response.headers.get_list("www-authenticate")],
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
