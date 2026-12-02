"""Read-only checks against a REAL ConfigMgr site. Skipped unless SCCM_MCP_INTEGRATION=1.

Configure the normal SCCM_MCP_* variables plus:
  SCCM_MCP_TEST_DEVICE_NAME      exact name of a test device
  SCCM_MCP_TEST_COLLECTION_ID    ID of a dedicated test collection (never a built-in one)
These double as the manual verification script for endpoints marked unverified: run with
SCCM_MCP_ENABLE_UNVERIFIED=true to exercise those tools too. No writes are performed here.
"""

from __future__ import annotations

import os
from typing import Any

import pytest

from sccm_mcp.config import load_settings
from sccm_mcp.server import build_context, build_server
from tests.conftest import call

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCCM_MCP_INTEGRATION") != "1", reason="set SCCM_MCP_INTEGRATION=1"
    ),
]


@pytest.fixture
def live() -> Any:
    settings = load_settings()
    return build_server(settings, ctx=build_context(settings))


async def test_site_info(live: Any) -> None:
    assert (await call(live, "get_site_info"))["site_code"]


async def test_collections_listed(live: Any) -> None:
    assert (await call(live, "list_collections", {"limit": 5}))["count"] >= 1


async def test_test_device_roundtrip(live: Any) -> None:
    name = os.environ.get("SCCM_MCP_TEST_DEVICE_NAME")
    if not name:
        pytest.skip("SCCM_MCP_TEST_DEVICE_NAME not set")
    device = await call(live, "get_device", {"name": name})
    cols = await call(live, "get_device_collections", {"resource_id": device["resource_id"]})
    assert isinstance(cols, list)


async def test_unverified_member_listing(live: Any) -> None:
    coll = os.environ.get("SCCM_MCP_TEST_COLLECTION_ID")
    if not coll or os.environ.get("SCCM_MCP_ENABLE_UNVERIFIED") != "true":
        pytest.skip("needs SCCM_MCP_TEST_COLLECTION_ID and SCCM_MCP_ENABLE_UNVERIFIED=true")
    assert "items" in await call(live, "get_collection_members", {"collection_id": coll})
