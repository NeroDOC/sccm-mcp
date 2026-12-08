from __future__ import annotations

import base64
import ssl
from typing import Any

import httpx
import pytest
import respx

from sccm_mcp.auth.negotiate import NegotiateAuth
from sccm_mcp.client.read import ReadClient
from sccm_mcp.client.write import WriteClient
from sccm_mcp.errors import AuthenticationError, BadRequestError, TlsError
from tests.conftest import make_settings


async def test_tls_failure_message(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(self: httpx.AsyncClient, *a: Any, **k: Any) -> httpx.Response:
        raise httpx.ConnectError("x") from ssl.SSLCertVerificationError("bad cert")

    monkeypatch.setattr(httpx.AsyncClient, "request", boom)
    with pytest.raises(TlsError, match="CA_BUNDLE"):
        await ReadClient.from_settings(make_settings()).get("wmi/SMS_Site")


async def test_writes_are_never_retried(api: respx.MockRouter) -> None:
    route = api.post("/wmi/X").respond(503)
    wc = WriteClient.from_settings(make_settings(enable_write=True, max_retries=5))
    with pytest.raises(Exception, match="503"):
        await wc.post("wmi/X", {})
    assert route.call_count == 1


async def test_server_error_text_is_truncated(api: respx.MockRouter) -> None:
    api.get("/wmi/X").respond(400, json={"error": {"message": "m" * 1000}})
    with pytest.raises(BadRequestError) as ei:
        await ReadClient.from_settings(make_settings()).get("wmi/X")
    assert len(str(ei.value)) < 400


async def test_no_redirects_followed(api: respx.MockRouter) -> None:
    api.get("/wmi/X").respond(302, headers={"Location": "https://evil.example.net/"})
    with pytest.raises(BadRequestError):
        await ReadClient.from_settings(make_settings()).get("wmi/X")


def test_insecure_mode_warns(caplog: pytest.LogCaptureFixture) -> None:
    ReadClient.from_settings(make_settings(insecure_skip_tls_verify=True))
    assert "DISABLED" in caplog.text


def test_negotiate_repr_hides_password() -> None:
    assert "hunter2" not in repr(NegotiateAuth("svc", "hunter2"))


def test_negotiate_flow_with_fake_context(monkeypatch: pytest.MonkeyPatch) -> None:
    class Ctx:
        def __init__(self) -> None:
            self.calls = 0

        def step(self, token: bytes | None = None) -> bytes | None:
            self.calls += 1
            return b"leg1" if token is None else (b"leg2" if token == b"chal" else None)

    monkeypatch.setattr("sccm_mcp.auth.negotiate.spnego.client", lambda **_: Ctx())
    auth = NegotiateAuth()
    req = httpx.Request("GET", "https://sccm.example.com/AdminService/x")
    flow = auth.auth_flow(req)
    assert "Authorization" not in next(flow).headers  # unauthenticated probe
    first = flow.send(httpx.Response(401, request=req))
    assert first.headers["Authorization"] == "Negotiate " + base64.b64encode(b"leg1").decode()
    resp = httpx.Response(
        401,
        headers={"WWW-Authenticate": "Negotiate " + base64.b64encode(b"chal").decode()},
        request=req,
    )
    second = flow.send(resp)
    assert second.headers["Authorization"] == "Negotiate " + base64.b64encode(b"leg2").decode()
    with pytest.raises(StopIteration):
        flow.send(httpx.Response(200, request=req))


def test_negotiate_stops_on_plain_401(monkeypatch: pytest.MonkeyPatch) -> None:
    class Ctx:
        def step(self, token: bytes | None = None) -> bytes | None:
            return b"x"

    monkeypatch.setattr("sccm_mcp.auth.negotiate.spnego.client", lambda **_: Ctx())
    req = httpx.Request("GET", "https://sccm.example.com/a")
    flow = NegotiateAuth().auth_flow(req)
    next(flow)
    flow.send(httpx.Response(401, request=req))  # probe -> first Negotiate leg
    with pytest.raises(StopIteration):
        flow.send(httpx.Response(401, request=req))


async def test_spnego_failure_becomes_friendly_auth_error(
    monkeypatch: pytest.MonkeyPatch, api: respx.MockRouter
) -> None:
    api.get("wmi/SMS_Site").respond(401, headers={"WWW-Authenticate": "Negotiate"})

    def broken(**_: Any) -> Any:
        raise RuntimeError("no credential cache")

    monkeypatch.setattr("sccm_mcp.auth.negotiate.spnego.client", broken)
    s = make_settings(auth="negotiate")
    with pytest.raises(AuthenticationError, match="kinit"):
        await ReadClient.from_settings(s).get("wmi/SMS_Site")


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_ca_bundle_builds_client_without_deprecation(tmp_path: Any) -> None:
    import certifi

    ca = tmp_path / "ca.pem"
    ca.write_bytes(open(certifi.where(), "rb").read())  # noqa: SIM115
    ReadClient.from_settings(make_settings(ca_bundle=ca))


def test_tls_server_end_point_binding() -> None:
    import datetime
    import hashlib

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    from sccm_mcp.auth.negotiate import tls_server_end_point

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "t")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA384())
    )
    der = cert.public_bytes(serialization.Encoding.DER)
    cb = tls_server_end_point(der)
    assert cb.application_data == b"tls-server-end-point:" + hashlib.sha384(der).digest()


def test_missing_wmi_right_is_a_permission_error_not_transient() -> None:
    from sccm_mcp.errors import PermissionDeniedError, ServerSideError, error_for_status

    e = error_for_status(500, 'User "X\\u" does not have create rights to limiting collection A')
    assert isinstance(e, PermissionDeniedError) and "lacks a ConfigMgr permission" in str(e)
    assert isinstance(error_for_status(500, "boom"), ServerSideError)
