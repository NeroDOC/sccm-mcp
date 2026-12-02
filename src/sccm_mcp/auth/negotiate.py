"""HTTP Negotiate (SPNEGO: Kerberos, falling back to NTLM) via ``pyspnego``.

Kerberos is the recommended mechanism: it is a single round trip and works on any connection.
NTLM needs a multi-leg handshake bound to one TCP connection; it is supported on a best-effort
basis and is *unverified* against a real SMS Provider.

With no username/password the ambient credentials are used (Windows SSPI logon session or a
Kerberos ticket cache on Linux/macOS).
"""

from __future__ import annotations

import base64
from collections.abc import Generator

import httpx
import spnego

_MAX_LEGS = 4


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
        ctx = spnego.client(
            username=self._username,
            password=self._password,
            hostname=request.url.host,
            service="HTTP",
            protocol="negotiate",
        )
        out = ctx.step()
        for _ in range(_MAX_LEGS):
            if out is None:
                return
            request.headers["Authorization"] = "Negotiate " + base64.b64encode(out).decode("ascii")
            response = yield request
            if response.status_code != 401:
                return
            token = _challenge(response)
            if token is None:
                return
            out = ctx.step(token)
