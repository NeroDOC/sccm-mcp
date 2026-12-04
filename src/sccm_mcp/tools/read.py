"""Read-tier tools. GET-only; they hold a ``Reader`` and nothing that can write."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from sccm_mcp.context import AppContext
from sccm_mcp.models import (
    Application,
    ClientStatus,
    Collection,
    CollectionMember,
    Deployment,
    Device,
    Page,
    PrimaryUser,
    SiteInfo,
)
from sccm_mcp.tools.common import (
    READ_ONLY,
    CollectionId,
    Limit,
    NameFragment,
    Offset,
    ResourceId,
    register_tool,
)


def register(mcp: FastMCP[Any], ctx: AppContext) -> None:
    r = ctx.reader

    @register_tool(
        mcp, ctx, name="get_site_info", title="Get site information", annotations=READ_ONLY
    )
    async def get_site_info() -> SiteInfo:
        """Return site code, name, version and build of the connected ConfigMgr site."""
        return await r.get_site_info()

    @register_tool(mcp, ctx, name="get_device", title="Get device", annotations=READ_ONLY)
    async def get_device(
        resource_id: ResourceId | None = None, name: NameFragment | None = None
    ) -> Device:
        """Get one device by exact ResourceID or exact name (provide exactly one)."""
        return await r.get_device(resource_id=resource_id, name=name)

    @register_tool(mcp, ctx, name="search_devices", title="Search devices", annotations=READ_ONLY)
    async def search_devices(
        name: NameFragment,
        match: Literal["startswith", "contains"] = "startswith",
        client_only: bool = False,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> Page[Device]:
        """Search devices by name (prefix match by default; 'contains' is unverified). Paginated."""
        return await r.search_devices(
            name, match=match, client_only=client_only, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_collections",
        title="Get device collections",
        annotations=READ_ONLY,
    )
    async def get_device_collections(resource_id: ResourceId) -> list[Collection]:
        """List the collections a device is a member of."""
        return await r.get_device_collections(resource_id)

    @register_tool(
        mcp, ctx, name="list_collections", title="List collections", annotations=READ_ONLY
    )
    async def list_collections(
        name_prefix: NameFragment | None = None,
        collection_type: Literal[1, 2] | None = None,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> Page[Collection]:
        """List collections, optionally by name prefix and type (1=user, 2=device). Paginated."""
        return await r.list_collections(
            name_prefix=name_prefix, collection_type=collection_type, limit=limit, offset=offset
        )

    # --- verified live against a real site (rows returned, filters and paging work) ---
    @register_tool(
        mcp,
        ctx,
        name="get_collection_members",
        title="Get collection members",
        annotations=READ_ONLY,
    )
    async def get_collection_members(
        collection_id: CollectionId, limit: Limit = None, offset: Offset = 0
    ) -> Page[CollectionMember]:
        """List members of a collection. Paginated."""
        return await r.get_collection_members(collection_id, limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="get_client_status",
        title="Get client status",
        annotations=READ_ONLY,
    )
    async def get_client_status(resource_id: ResourceId) -> ClientStatus:
        """Client health: active status, last active, policy request, DDR, HW/SW scan, version."""
        return await r.get_client_status(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="list_applications",
        title="List applications",
        annotations=READ_ONLY,
    )
    async def list_applications(
        name_contains: NameFragment | None = None, limit: Limit = None, offset: Offset = 0
    ) -> Page[Application]:
        """List applications (latest revision), optionally filtered by name. Paginated."""
        return await r.list_applications(name_contains=name_contains, limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_deployments",
        title="List deployments",
        annotations=READ_ONLY,
    )
    async def list_deployments(
        collection_id: CollectionId | None = None, limit: Limit = None, offset: Offset = 0
    ) -> Page[Deployment]:
        """List deployment summaries, optionally for one collection. Paginated."""
        return await r.list_deployments(collection_id=collection_id, limit=limit, offset=offset)

    # Unverified: the query is accepted, but the test site has no user-device affinity rows, so
    # the property mapping was never seen on real data. Registered only with ENABLE_UNVERIFIED.
    @register_tool(
        mcp,
        ctx,
        name="get_primary_users",
        title="Get primary users",
        annotations=READ_ONLY,
        verified=False,
    )
    async def get_primary_users(resource_id: ResourceId) -> list[PrimaryUser]:
        """List the active primary users (user-device affinity) of a device."""
        return await r.get_primary_users(resource_id)
