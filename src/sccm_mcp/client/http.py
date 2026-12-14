"""Low-level HTTP layer shared by the read and write clients."""

from __future__ import annotations

import asyncio
import logging
import ssl
from typing import Any

import httpx

from sccm_mcp import __version__
from sccm_mcp.auth import build_auth
from sccm_mcp.config import Settings
from sccm_mcp.errors import (
    AdminServiceError,
    ConnectionFailure,
    ReadOnlyViolation,
    RequestTimeoutError,
    ServerSideError,
    TlsError,
    error_for_status,
)

log = logging.getLogger("sccm_mcp.http")

_RETRY_STATUS = {502, 503, 504}
_MAX_BODY_ECHO = 200


def build_httpx_client(settings: Settings, *, get_only: bool) -> httpx.AsyncClient:
    verify: bool | ssl.SSLContext = True
    if settings.insecure_skip_tls_verify:
        log.warning(
            "TLS certificate verification is DISABLED (SCCM_MCP_INSECURE_SKIP_TLS_VERIFY). "
            "Traffic and credentials can be intercepted. Use SCCM_MCP_CA_BUNDLE instead."
        )
        verify = False
    elif settings.ca_bundle is not None:
        verify = ssl.create_default_context(
            cafile=str(settings.ca_bundle)
        )  # str form is deprecated

    hooks: dict[str, list[Any]] = {}
    if get_only:

        async def _guard(request: httpx.Request) -> None:
            if request.method != "GET":
                raise ReadOnlyViolation("The read-only client can only send GET requests.")

        hooks["request"] = [_guard]

    transport = None
    if settings.demo:
        from sccm_mcp import demo

        transport = demo.transport()  # no network: a fictional site served in memory

    return httpx.AsyncClient(
        transport=transport,
        base_url=settings.base_url + "/",
        auth=build_auth(settings),
        verify=verify,
        timeout=httpx.Timeout(settings.timeout_seconds),
        headers={"Accept": "application/json", "User-Agent": f"sccm-mcp/{__version__}"},
        follow_redirects=False,
        event_hooks=hooks,
    )


def _detail(response: httpx.Response) -> str | None:
    """Best-effort, truncated server error text (untrusted; only shown in error messages)."""
    try:
        data = response.json()
        msg = data["error"]["message"]
        if isinstance(msg, str):
            return msg[:_MAX_BODY_ECHO]
    except Exception:  # noqa: S110 - body is optional
        pass
    return None


def _is_tls(exc: BaseException) -> bool:
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:  # exception chains can be cyclic
        if isinstance(cur, ssl.SSLError):
            return True
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__
    return False


class HttpCore:
    """Sends requests, maps errors. GETs are retried with backoff; other methods never are."""

    def __init__(self, client: httpx.AsyncClient, *, get_only: bool, max_retries: int) -> None:
        self._client = client
        self._get_only = get_only
        self._max_retries = max_retries

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
    ) -> Any:
        method = method.upper()
        if self._get_only and method != "GET":
            raise ReadOnlyViolation("The read-only client can only send GET requests.")
        attempts = (self._max_retries + 1) if method == "GET" else 1
        for attempt in range(attempts):
            try:
                response = await self._client.request(method, path, params=params, json=json)
            except ReadOnlyViolation:
                raise
            except httpx.TimeoutException:
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.5 * 2**attempt)
                    continue
                raise RequestTimeoutError(
                    "The AdminService did not answer in time. Check connectivity or raise "
                    "SCCM_MCP_TIMEOUT_SECONDS."
                ) from None
            except httpx.HTTPError as exc:
                if _is_tls(exc):
                    raise TlsError(
                        "TLS verification failed. The SMS Provider uses a self-signed certificate "
                        "by default: provide its CA via ca_bundle (SCCM_MCP_CA_BUNDLE) (preferred) or, for a "
                        "lab only, enable insecure_skip_tls_verify (SCCM_MCP_INSECURE_SKIP_TLS_VERIFY)."
                    ) from None
                if isinstance(exc, httpx.ConnectError) and attempt + 1 < attempts:
                    await asyncio.sleep(0.5 * 2**attempt)
                    continue
                raise ConnectionFailure(
                    f"Could not reach the AdminService ({type(exc).__name__}). Check the server "
                    "name, port 443 and firewall."
                ) from None
            if response.status_code in _RETRY_STATUS and attempt + 1 < attempts:
                await asyncio.sleep(0.5 * 2**attempt)
                continue
            if response.status_code >= 300:  # redirects are never followed (credential safety)
                raise error_for_status(response.status_code, _detail(response))
            if response.status_code == 204 or not response.content:
                return {}
            try:
                return response.json()
            except ValueError:
                raise ServerSideError("AdminService returned a non-JSON response.") from None
        raise AdminServiceError("Request failed.")  # pragma: no cover
