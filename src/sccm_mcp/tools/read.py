"""Read-tier tools. GET-only; they hold a ``Reader`` and nothing that can write."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.errors import SccmMcpError
from sccm_mcp.models import (
    Administrator,
    AppDeployment,
    Application,
    ApplicationDependencies,
    ApplicationDetail,
    AuditEntries,
    AutoDeploymentRule,
    BaselineAssignment,
    BaselineDetail,
    ClientApproval,
    ClientOperation,
    ClientStatus,
    Collection,
    CollectionComparison,
    CollectionDetail,
    CollectionMember,
    CollectionRules,
    CollectionVariables,
    ComponentStatus,
    ConfigurationBaseline,
    ConfigurationItem,
    ConsoleUsage,
    ContentDetail,
    ContentStatus,
    Deadlines,
    DefenderStatus,
    Deployment,
    DeploymentDetail,
    DeploymentResults,
    DeploymentType,
    Device,
    DeviceBatch,
    DeviceComparison,
    DeviceCompliance,
    DeviceDeployments,
    DeviceHardware,
    DeviceProfile,
    DeviceSecurity,
    DeviceService,
    DeviceTimeline,
    DeviceVariables,
    DistributionPoint,
    DistributionPointDetail,
    DuplicateDevices,
    EncryptableVolume,
    FleetSummary,
    Folder,
    HardwareModelReport,
    InstalledSoftware,
    InventoryMatch,
    LowDiskDevice,
    MaintenanceTask,
    MaintenanceWindows,
    MissingDevices,
    ModelDevice,
    MyPermissions,
    NetworkAdapter,
    NoncompliantDevice,
    NoncompliantRule,
    OsBuildDevice,
    Page,
    PrimaryUser,
    SavedQuery,
    SavedQueryDetail,
    SecurityScope,
    SerialDevice,
    SiteAlert,
    SiteComparison,
    SiteHealth,
    SiteInfo,
    SitePackage,
    SiteRef,
    SiteSnapshot,
    SiteSystemStatus,
    SoftwareHit,
    SoftwareUpdate,
    SoftwareUpdateDetail,
    SoftwareVersionReport,
    StaleDevice,
    TaskSequence,
    UpdateCompliance,
    UpdateDeployment,
    UpdateGroup,
    UpdateGroupDetail,
    UpdateSyncStatus,
    User,
    UserDeployments,
    UserDetail,
    UserDevice,
)
from sccm_mcp.tools.common import (
    READ_ONLY,
    CollectionId,
    Limit,
    NameFragment,
    Offset,
    ResourceId,
    Site,
    register_tool,
)

DeploymentId = Annotated[
    str, Field(description="DeploymentID GUID, e.g. {90115A75-6E9F-40CF-898D-7A17045ABD41}.")
]
AnyDeploymentId = Annotated[
    str,
    Field(
        pattern=r"^\{?[0-9A-Za-z-]{8,36}\}?$",
        description="DeploymentID from list_deployments: a GUID or an ID like ABC20001.",
    ),
]
ArticleRef = Annotated[
    str, Field(pattern=r"^(?:[Kk][Bb])?\d{4,10}$", description="KB article, e.g. KB5031539.")
]
OsBuild = Annotated[
    str,
    Field(pattern=r"^\d{1,6}(\.\d{1,6}){2,3}$", description="OS build, e.g. 10.0.26100."),
]
ContentId = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9]{8}$", description="Package ID, e.g. ABC00012.")
]
QueryRef = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9]{3,10}$", description="query_id from list_queries.")
]
ServerName = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9.\-]{1,253}$", description="Server name, usually an FQDN.")
]
SerialNumber = Annotated[
    str, Field(min_length=2, max_length=100, description="BIOS serial number, exact.")
]
IpAddress = Annotated[str, Field(max_length=45, description="IPv4 or IPv6 address.")]
StatusCode = Annotated[
    int | None, Field(ge=0, le=100, description="Only devices with this raw status code.")
]
LogonName = Annotated[
    str | None,
    Field(max_length=128, description="Account as DOMAIN\\user; default: the account in use."),
]
UserRef = Annotated[
    str,
    Field(max_length=128, pattern=r"^[\w .\-@\\]+$", description="DOMAIN\\user or user name."),
]
FolderType = Annotated[
    int | None,
    Field(ge=0, le=100000, description="Object type code, e.g. 5000 device collections."),
]
MacAddress = Annotated[
    str, Field(pattern=r"^[0-9A-Fa-f:\-]{12,17}$", description="MAC address, 12 hex digits.")
]
ProductName = Annotated[
    str, Field(min_length=2, max_length=100, description="Part of the product name.")
]
StaleDays = Annotated[
    int, Field(ge=1, le=3650, description="Not seen for at least this many days.")
]
ArticleId = Annotated[
    str | None, Field(pattern=r"^\d{1,10}$", description="KB number, digits only (e.g. 5031539).")
]
UpdateFilter = Literal["required", "installed", "not_required", "unknown", "all"]


def register(mcp: MCPServer[Any], ctx: AppContext) -> None:
    @register_tool(mcp, ctx, name="list_sites", title="List sites", annotations=READ_ONLY)
    async def list_sites() -> list[SiteRef]:
        """List the configured ConfigMgr sites (profiles). Pass a name as `site` to other tools."""
        pool = ctx.sites or {ctx.name: ctx}
        return [SiteRef(name=n, server=c.settings.server or "") for n, c in pool.items()]

    @register_tool(
        mcp, ctx, name="get_site_info", title="Get site information", annotations=READ_ONLY
    )
    async def get_site_info(site: Site = None) -> SiteInfo:
        """Return site code, name, version and build of the connected ConfigMgr site."""
        return await ctx.site(site).reader.get_site_info()

    @register_tool(mcp, ctx, name="get_device", title="Get device", annotations=READ_ONLY)
    async def get_device(
        resource_id: ResourceId | None = None,
        name: NameFragment | None = None,
        site: Site = None,
    ) -> Device:
        """Get one device by exact ResourceID or exact name (provide exactly one)."""
        return await ctx.site(site).reader.get_device(resource_id=resource_id, name=name)

    @register_tool(mcp, ctx, name="search_devices", title="Search devices", annotations=READ_ONLY)
    async def search_devices(
        name: NameFragment,
        match: Literal["startswith", "contains"] = "startswith",
        client_only: bool = False,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Device]:
        """Search devices by name (prefix match by default; 'contains' is unverified). Paginated."""
        return await ctx.site(site).reader.search_devices(
            name, match=match, client_only=client_only, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_collections",
        title="Get device collections",
        annotations=READ_ONLY,
    )
    async def get_device_collections(
        resource_id: ResourceId, site: Site = None
    ) -> list[Collection]:
        """List the collections a device is a member of."""
        return await ctx.site(site).reader.get_device_collections(resource_id)

    @register_tool(
        mcp, ctx, name="list_collections", title="List collections", annotations=READ_ONLY
    )
    async def list_collections(
        name_prefix: NameFragment | None = None,
        collection_type: Literal[1, 2] | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Collection]:
        """List collections, optionally by name prefix and type (1=user, 2=device). Paginated."""
        return await ctx.site(site).reader.list_collections(
            name_prefix=name_prefix, collection_type=collection_type, limit=limit, offset=offset
        )

    @register_tool(mcp, ctx, name="get_collection", title="Get collection", annotations=READ_ONLY)
    async def get_collection(collection_id: CollectionId, site: Site = None) -> CollectionDetail:
        """One collection with its refresh type and schedule, status, last and next refresh
        times and folder."""
        return await ctx.site(site).reader.get_collection_detail(collection_id)

    @register_tool(
        mcp,
        ctx,
        name="list_unapproved_or_blocked_devices",
        title="List unapproved or blocked devices",
        annotations=READ_ONLY,
    )
    async def list_unapproved_or_blocked_devices(
        limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[ClientApproval]:
        """Devices whose client is not approved or is blocked in the site. Paginated."""
        return await ctx.site(site).reader.list_unapproved_or_blocked_devices(
            limit=limit, offset=offset
        )

    @register_tool(mcp, ctx, name="get_user", title="Get user", annotations=READ_ONLY)
    async def get_user(
        resource_id: ResourceId | None = None,
        name: UserRef | None = None,
        site: Site = None,
    ) -> UserDetail:
        """Get one discovered user by ResourceID or exact name, DOMAIN\\user or user (one of the two)."""
        return await ctx.site(site).reader.get_user(resource_id=resource_id, name=name)

    @register_tool(
        mcp, ctx, name="get_user_collections", title="Get user collections", annotations=READ_ONLY
    )
    async def get_user_collections(resource_id: ResourceId, site: Site = None) -> list[Collection]:
        """Collections a user is a member of; resource_id comes from get_user or list_users."""
        return await ctx.site(site).reader.get_user_collections(resource_id)

    @register_tool(
        mcp, ctx, name="get_user_deployments", title="Get user deployments", annotations=READ_ONLY
    )
    async def get_user_deployments(resource_id: ResourceId, site: Site = None) -> UserDeployments:
        """Deployments targeted at a user's collections; resource_id comes from get_user."""
        return await ctx.site(site).reader.get_user_deployments(resource_id)

    @register_tool(mcp, ctx, name="get_deployment", title="Get deployment", annotations=READ_ONLY)
    async def get_deployment(deployment_id: AnyDeploymentId, site: Site = None) -> DeploymentDetail:
        """One deployment: intent, deadline, state counts and when they were computed."""
        return await ctx.site(site).reader.get_deployment(deployment_id)

    @register_tool(
        mcp, ctx, name="get_software_update", title="Get software update", annotations=READ_ONLY
    )
    async def get_software_update(
        update_id: ResourceId | None = None,
        article_id: ArticleRef | None = None,
        site: Site = None,
    ) -> list[SoftwareUpdateDetail]:
        """Details of an update by update_id (CI_ID) or KB article; one article can have several."""
        return await ctx.site(site).reader.get_software_update(
            update_id=update_id, article_id=article_id
        )

    @register_tool(
        mcp,
        ctx,
        name="list_noncompliant_devices",
        title="List devices missing an update",
        annotations=READ_ONLY,
    )
    async def list_noncompliant_devices(
        update_id: ResourceId, limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[NoncompliantDevice]:
        """Devices that require an update (status 2); update_id comes from list_software_updates."""
        return await ctx.site(site).reader.list_noncompliant_devices(
            update_id, limit=limit, offset=offset
        )

    @register_tool(mcp, ctx, name="get_application", title="Get application", annotations=READ_ONLY)
    async def get_application(ci_id: ResourceId, site: Site = None) -> ApplicationDetail:
        """One application: state and install counts. ci_id comes from list_applications."""
        return await ctx.site(site).reader.get_application(ci_id)

    @register_tool(
        mcp,
        ctx,
        name="list_superseded_applications",
        title="List superseded applications",
        annotations=READ_ONLY,
    )
    async def list_superseded_applications(
        limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[Application]:
        """Applications replaced by a newer one; deployments and device counts show what still uses them."""
        return await ctx.site(site).reader.list_superseded_applications(limit=limit, offset=offset)

    @register_tool(
        mcp, ctx, name="get_baseline", title="Get configuration baseline", annotations=READ_ONLY
    )
    async def get_baseline(ci_id: ResourceId, site: Site = None) -> BaselineDetail:
        """One configuration baseline with compliance counts; ci_id from list_configuration_baselines."""
        return await ctx.site(site).reader.get_baseline(ci_id)

    @register_tool(
        mcp,
        ctx,
        name="find_devices_by_os_build",
        title="Find devices by OS build",
        annotations=READ_ONLY,
    )
    async def find_devices_by_os_build(
        build: OsBuild, limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[OsBuildDevice]:
        """Devices on an OS build, e.g. 10.0.26100 (all revisions) or 10.0.26100.1000 (exactly that)."""
        return await ctx.site(site).reader.find_devices_by_os_build(
            build, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_site_maintenance_tasks",
        title="Get site maintenance tasks",
        annotations=READ_ONLY,
    )
    async def get_site_maintenance_tasks(
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[MaintenanceTask]:
        """Site maintenance tasks, whether each is enabled and how old the data it deletes must be."""
        return await ctx.site(site).reader.get_site_maintenance_tasks(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_content_status",
        title="List content distribution status",
        annotations=READ_ONLY,
    )
    async def list_content_status(
        name_contains: NameFragment | None = None,
        failed_only: bool = False,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[ContentStatus]:
        """Distribution counts per content package; name_contains finds an application's package_id, failed_only keeps packages with errors."""
        return await ctx.site(site).reader.list_content_status(
            name_contains=name_contains, failed_only=failed_only, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_content_status",
        title="Get content status per distribution point",
        annotations=READ_ONLY,
    )
    async def get_content_status(
        package_id: ContentId,
        site: Site = None,
    ) -> ContentDetail:
        """One package and its state on every distribution point; package_id from list_content_status."""
        return await ctx.site(site).reader.get_content_status(package_id)

    @register_tool(
        mcp,
        ctx,
        name="get_device_compliance",
        title="Get device baseline compliance",
        annotations=READ_ONLY,
    )
    async def get_device_compliance(
        resource_id: ResourceId,
        site: Site = None,
    ) -> DeviceCompliance:
        """Configuration baselines evaluated on one device and the state of each."""
        return await ctx.site(site).reader.get_device_compliance(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="list_noncompliant_baseline_devices",
        title="List devices failing a baseline",
        annotations=READ_ONLY,
    )
    async def list_noncompliant_baseline_devices(
        ci_id: ResourceId,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[NoncompliantRule]:
        """One row per device and failing rule for a baseline (ci_id from list_configuration_baselines). Empty does not prove compliance: results of older baseline revisions and evaluation errors are not listed."""
        return await ctx.site(site).reader.list_noncompliant_baseline_devices(
            ci_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_configuration_items",
        title="List configuration items",
        annotations=READ_ONLY,
    )
    async def list_configuration_items(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[ConfigurationItem]:
        """Operating system, general and application configuration items."""
        return await ctx.site(site).reader.list_configuration_items(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(mcp, ctx, name="list_queries", title="List saved queries", annotations=READ_ONLY)
    async def list_queries(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[SavedQuery]:
        """Saved ConfigMgr queries (names only; get_query shows the WQL)."""
        return await ctx.site(site).reader.list_queries(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(mcp, ctx, name="get_query", title="Get saved query", annotations=READ_ONLY)
    async def get_query(
        query_id: QueryRef,
        site: Site = None,
    ) -> SavedQueryDetail:
        """The WQL text of one saved query. It is not executed."""
        return await ctx.site(site).reader.get_query(query_id)

    @register_tool(
        mcp,
        ctx,
        name="find_devices_by_serial",
        title="Find devices by serial number",
        annotations=READ_ONLY,
    )
    async def find_devices_by_serial(
        serial: SerialNumber, limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[SerialDevice]:
        """Devices whose BIOS reports this exact serial number; vendor placeholders match many."""
        return await ctx.site(site).reader.find_devices_by_serial(
            serial, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="find_devices_by_ip",
        title="Find devices by IP address",
        annotations=READ_ONLY,
    )
    async def find_devices_by_ip(
        address: IpAddress,
        site: Site = None,
    ) -> list[InventoryMatch]:
        """Devices that last reported this exact IP address; inventory can be days old."""
        return await ctx.site(site).reader.find_devices_by_ip(address)

    @register_tool(
        mcp, ctx, name="find_devices_by_model", title="Find devices by model", annotations=READ_ONLY
    )
    async def find_devices_by_model(
        model: NameFragment,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[ModelDevice]:
        """Devices whose hardware model contains the text."""
        return await ctx.site(site).reader.find_devices_by_model(model, limit=limit, offset=offset)

    @register_tool(
        mcp, ctx, name="hardware_model_report", title="Hardware model report", annotations=READ_ONLY
    )
    async def hardware_model_report(
        site: Site = None,
    ) -> HardwareModelReport:
        """Device count per manufacturer and model, from hardware inventory."""
        return await ctx.site(site).reader.hardware_model_report()

    @register_tool(
        mcp,
        ctx,
        name="software_version_report",
        title="Software version report",
        annotations=READ_ONLY,
    )
    async def software_version_report(
        product: ProductName,
        site: Site = None,
    ) -> SoftwareVersionReport:
        """Device count per version of the products whose name contains the text."""
        return await ctx.site(site).reader.software_version_report(product)

    @register_tool(
        mcp,
        ctx,
        name="find_devices_without_software",
        title="Find devices without a product",
        annotations=READ_ONLY,
    )
    async def find_devices_without_software(
        product: ProductName,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> MissingDevices:
        """Clients with no installed product whose name contains the text. Only clients with hardware inventory are compared."""
        return await ctx.site(site).reader.find_devices_without_software(
            product, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="find_devices_without_tpm",
        title="Find devices without a TPM",
        annotations=READ_ONLY,
    )
    async def find_devices_without_tpm(
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> MissingDevices:
        """Clients that report no TPM (virtual machines included). Only clients with hardware inventory are compared."""
        return await ctx.site(site).reader.find_devices_without_tpm(limit=limit, offset=offset)

    @register_tool(
        mcp, ctx, name="list_deployment_types", title="List deployment types", annotations=READ_ONLY
    )
    async def list_deployment_types(
        ci_id: ResourceId,
        site: Site = None,
    ) -> list[DeploymentType]:
        """Deployment types of an application in priority order; ci_id from list_applications."""
        return await ctx.site(site).reader.list_deployment_types(ci_id)

    @register_tool(
        mcp,
        ctx,
        name="get_application_dependencies",
        title="Get application dependencies",
        annotations=READ_ONLY,
    )
    async def get_application_dependencies(
        ci_id: ResourceId,
        site: Site = None,
    ) -> ApplicationDependencies:
        """Applications this one depends on, is required by, supersedes or is superseded by. Relation codes are undocumented and were inferred from a live site."""
        return await ctx.site(site).reader.get_application_dependencies(ci_id)

    @register_tool(
        mcp,
        ctx,
        name="get_collection_variables",
        title="Get collection variables",
        annotations=READ_ONLY,
    )
    async def get_collection_variables(
        collection_id: CollectionId,
        site: Site = None,
    ) -> CollectionVariables:
        """Names of a collection's variables and whether each is masked. Values are never returned."""
        return await ctx.site(site).reader.get_collection_variables(collection_id)

    @register_tool(
        mcp, ctx, name="get_device_services", title="Get device services", annotations=READ_ONLY
    )
    async def get_device_services(
        resource_id: ResourceId,
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[DeviceService]:
        """Windows services from hardware inventory."""
        return await ctx.site(site).reader.get_device_services(
            resource_id, name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_profiles",
        title="Get device user profiles",
        annotations=READ_ONLY,
    )
    async def get_device_profiles(
        resource_id: ResourceId,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[DeviceProfile]:
        """User profiles present on the device, from hardware inventory."""
        return await ctx.site(site).reader.get_device_profiles(
            resource_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_defender",
        title="Get device Defender status",
        annotations=READ_ONLY,
    )
    async def get_device_defender(
        resource_id: ResourceId,
        site: Site = None,
    ) -> DefenderStatus:
        """Microsoft Defender protection and signature state from hardware inventory."""
        return await ctx.site(site).reader.get_device_defender(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="get_device_bitlocker",
        title="Get device BitLocker status",
        annotations=READ_ONLY,
    )
    async def get_device_bitlocker(
        resource_id: ResourceId,
        site: Site = None,
    ) -> list[EncryptableVolume]:
        """BitLocker protection per volume. An empty list means no volume was inventoried."""
        return await ctx.site(site).reader.get_device_bitlocker(resource_id)

    @register_tool(
        mcp, ctx, name="get_user_devices", title="Get user devices", annotations=READ_ONLY
    )
    async def get_user_devices(
        user: UserRef,
        site: Site = None,
    ) -> list[UserDevice]:
        """Devices that have this person as a primary user; DOMAIN\\\\user or the bare user name."""
        return await ctx.site(site).reader.get_user_devices(user)

    # --- verified live against a real site (rows returned, filters and paging work) ---
    @register_tool(
        mcp,
        ctx,
        name="get_collection_members",
        title="Get collection members",
        annotations=READ_ONLY,
    )
    async def get_collection_members(
        collection_id: CollectionId,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[CollectionMember]:
        """List members of a collection. Paginated."""
        return await ctx.site(site).reader.get_collection_members(
            collection_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_collection_rules",
        title="Get collection rules",
        annotations=READ_ONLY,
    )
    async def get_collection_rules(
        collection_id: CollectionId,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> CollectionRules:
        """Membership rules of a collection (direct, query, include, exclude) and the collections whose limit or rules refer to it. Rules are paginated."""
        return await ctx.site(site).reader.get_collection_rules(
            collection_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_hardware",
        title="Get device hardware inventory",
        annotations=READ_ONLY,
    )
    async def get_device_hardware(resource_id: ResourceId, site: Site = None) -> DeviceHardware:
        """Hardware inventory of a device: model, serial, BIOS, OS, CPU, memory and local disks (sizes in MB), as of its last hardware scan."""
        return await ctx.site(site).reader.get_device_hardware(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="get_device_software",
        title="Get device installed software",
        annotations=READ_ONLY,
    )
    async def get_device_software(
        resource_id: ResourceId,
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[InstalledSoftware]:
        """List software installed on a device (from inventory), optionally filtered by product name. Paginated."""
        return await ctx.site(site).reader.get_device_software(
            resource_id, name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_deployment_results",
        title="Get deployment results per device",
        annotations=READ_ONLY,
    )
    async def get_deployment_results(
        deployment_id: DeploymentId,
        status_code: StatusCode = None,
        resource_id: ResourceId | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> DeploymentResults:
        """Per-device results of an application or software update deployment (find the deployment_id with list_deployments). Codes are raw ConfigMgr values; updates also carry a status text and error code. resource_id limits it to one device. Paginated."""
        return await ctx.site(site).reader.get_deployment_results(
            deployment_id,
            status_code=status_code,
            resource_id=resource_id,
            limit=limit,
            offset=offset,
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_update_compliance",
        title="Get device update compliance",
        annotations=READ_ONLY,
    )
    async def get_device_update_compliance(
        resource_id: ResourceId,
        status: UpdateFilter = "required",
        limit: Limit = None,
        site: Site = None,
    ) -> UpdateCompliance:
        """Software update status of one device: counts per status plus the updates of the chosen status (default: required = missing). Statuses: required, installed, not_required, unknown, all."""
        return await ctx.site(site).reader.get_device_update_compliance(
            resource_id, status=status, limit=limit
        )

    @register_tool(
        mcp,
        ctx,
        name="get_client_status",
        title="Get client status",
        annotations=READ_ONLY,
    )
    async def get_client_status(resource_id: ResourceId, site: Site = None) -> ClientStatus:
        """Client health: active status, last active, policy request, DDR, HW/SW scan, version."""
        return await ctx.site(site).reader.get_client_status(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="list_applications",
        title="List applications",
        annotations=READ_ONLY,
    )
    async def list_applications(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Application]:
        """List applications (latest revision), optionally filtered by name. Paginated."""
        return await ctx.site(site).reader.list_applications(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_task_sequences",
        title="List task sequences",
        annotations=READ_ONLY,
    )
    async def list_task_sequences(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[TaskSequence]:
        """List task sequences (PackageID, name, version, last refresh, references), optionally filtered by name. Paginated. Deployments of a task sequence show up in list_deployments."""
        return await ctx.site(site).reader.list_task_sequences(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_my_permissions",
        title="Get my ConfigMgr permissions",
        annotations=READ_ONLY,
        verified=False,  # needs Read on Administrative Users, which the test account lacks
    )
    async def get_my_permissions(logon_name: LogonName = None, site: Site = None) -> MyPermissions:
        """Roles, security scopes and collections of the account this server uses (or of logon_name, as DOMAIN\\user). Explains empty results elsewhere: objects outside your scope are hidden, not refused."""
        return await ctx.site(site).reader.get_my_permissions(logon_name)

    @register_tool(
        mcp,
        ctx,
        name="list_administrators",
        title="List administrative users",
        annotations=READ_ONLY,
        verified=False,  # needs Read on Administrative Users, which the test account lacks
    )
    async def list_administrators(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Administrator]:
        """List ConfigMgr administrative users and groups (logon name, display name), optionally filtered. Paginated."""
        return await ctx.site(site).reader.list_administrators(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_users",
        title="List users",
        annotations=READ_ONLY,
    )
    async def list_users(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[User]:
        """List discovered users (name, UPN, mail), optionally filtered by name. Paginated."""
        return await ctx.site(site).reader.list_users(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_auto_deployment_rules",
        title="List automatic deployment rules",
        annotations=READ_ONLY,
    )
    async def list_auto_deployment_rules(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[AutoDeploymentRule]:
        """List automatic deployment rules (ADR): target collection, enabled flag, last run and last error. Paginated."""
        return await ctx.site(site).reader.list_auto_deployment_rules(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_update_deployments",
        title="List software update deployments",
        annotations=READ_ONLY,
    )
    async def list_update_deployments(
        collection_id: CollectionId | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[UpdateDeployment]:
        """List software update deployments (name, target collection, start time, deadline), optionally for one collection. Paginated."""
        return await ctx.site(site).reader.list_update_deployments(
            collection_id=collection_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_application_deployments",
        title="List application deployments",
        annotations=READ_ONLY,
    )
    async def list_application_deployments(
        collection_id: CollectionId | None = None,
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[AppDeployment]:
        """List application deployments with deadline and purpose (offer_type), optionally for one collection or application name. Paginated."""
        return await ctx.site(site).reader.list_application_deployments(
            collection_id=collection_id, name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_security_scopes",
        title="List security scopes",
        annotations=READ_ONLY,
    )
    async def list_security_scopes(
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[SecurityScope]:
        """List security scopes (name, number of objects and administrators). Paginated."""
        return await ctx.site(site).reader.list_security_scopes(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_alerts",
        title="List alerts",
        annotations=READ_ONLY,
    )
    async def list_alerts(
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[SiteAlert]:
        """List site alerts (state, severity, created, enabled). Paginated."""
        return await ctx.site(site).reader.list_alerts(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_folders",
        title="List console folders",
        annotations=READ_ONLY,
    )
    async def list_folders(
        object_type: FolderType = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Folder]:
        """List console folders, optionally for one object type (e.g. 5000 device collections, 5001 user collections). Paginated."""
        return await ctx.site(site).reader.list_folders(
            object_type=object_type, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_client_operations",
        title="List client operations",
        annotations=READ_ONLY,
    )
    async def list_client_operations(
        collection_id: CollectionId | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[ClientOperation]:
        """History of client operations started from the console (collection, who, when, raw action_type code, progress), optionally for one collection. Paginated."""
        return await ctx.site(site).reader.list_client_operations(
            collection_id=collection_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_network",
        title="Get device network inventory",
        annotations=READ_ONLY,
    )
    async def get_device_network(
        resource_id: ResourceId,
        all_adapters: bool = False,
        site: Site = None,
    ) -> Page[NetworkAdapter]:
        """Network adapters of a device from inventory (IP, subnet, gateway, MAC, DHCP). By default only IP-enabled adapters."""
        return await ctx.site(site).reader.get_device_network(
            resource_id, all_adapters=all_adapters
        )

    @register_tool(
        mcp,
        ctx,
        name="get_device_console_usage",
        title="Get device console usage",
        annotations=READ_ONLY,
    )
    async def get_device_console_usage(
        resource_id: ResourceId,
        site: Site = None,
    ) -> ConsoleUsage:
        """Who uses a device: top console user, total console minutes and number of users, from inventory."""
        return await ctx.site(site).reader.get_device_console_usage(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="get_device_security",
        title="Get device security inventory",
        annotations=READ_ONLY,
    )
    async def get_device_security(
        resource_id: ResourceId,
        site: Site = None,
    ) -> DeviceSecurity:
        """TPM state (enabled, activated, owned, spec version) and number of encryptable volumes of a device from inventory."""
        return await ctx.site(site).reader.get_device_security(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="find_devices_by_mac",
        title="Find devices by MAC address",
        annotations=READ_ONLY,
    )
    async def find_devices_by_mac(
        mac: MacAddress,
        site: Site = None,
    ) -> list[SoftwareHit]:
        """Find devices that report a network adapter with this MAC address (00:15:5D:00:00:01 or 00-15-5D-00-00-01). resource_id and device_name are filled; product holds the normalised MAC."""
        return await ctx.site(site).reader.find_devices_by_mac(mac)

    @register_tool(
        mcp,
        ctx,
        name="find_devices_with_software",
        title="Find devices with a software product",
        annotations=READ_ONLY,
    )
    async def find_devices_with_software(
        product: ProductName,
        limit: Annotated[
            int | None, Field(ge=1, le=50, description="Max rows (default 25).")
        ] = None,
        site: Site = None,
    ) -> list[SoftwareHit]:
        """Fleet-wide search: devices whose inventory has a product whose name contains the text, with name and version. At most 50 rows; narrow the text to see others."""
        return await ctx.site(site).reader.find_devices_with_software(product, limit=limit)

    @register_tool(
        mcp,
        ctx,
        name="list_devices_low_disk",
        title="List devices with low disk space",
        annotations=READ_ONLY,
    )
    async def list_devices_low_disk(
        free_mb_below: Annotated[
            int, Field(ge=1, le=100000000, description="Free space threshold in MB.")
        ] = 10240,
        limit: Annotated[
            int | None, Field(ge=1, le=50, description="Max rows (default 25).")
        ] = None,
        site: Site = None,
    ) -> list[LowDiskDevice]:
        """List local disks (drive type 3) with less free space than the threshold (default 10 GB) and the device they belong to, from hardware inventory. At most 50 rows."""
        return await ctx.site(site).reader.list_devices_low_disk(
            free_mb_below=free_mb_below, limit=limit
        )

    @register_tool(
        mcp,
        ctx,
        name="get_fleet_summary",
        title="Get fleet summary",
        annotations=READ_ONLY,
    )
    async def get_fleet_summary(
        site: Site = None,
    ) -> FleetSummary:
        """Counts of devices with and without a client, by operating system, OS build and client version (first 5000 devices)."""
        return await ctx.site(site).reader.get_fleet_summary()

    @register_tool(
        mcp,
        ctx,
        name="list_stale_devices",
        title="List stale devices",
        annotations=READ_ONLY,
    )
    async def list_stale_devices(
        days: StaleDays = 30,
        no_client: bool = False,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[StaleDevice]:
        """List clients not seen for N days (default 30), or with no_client=true the devices that have no ConfigMgr client at all. Candidates for cleanup; nothing is changed. Paginated."""
        return await ctx.site(site).reader.list_stale_devices(
            days=days, no_client=no_client, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_software_updates",
        title="List software updates",
        annotations=READ_ONLY,
    )
    async def list_software_updates(
        name_contains: NameFragment | None = None,
        article_id: ArticleId = None,
        missing_only: bool = True,
        include_superseded: bool = False,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[SoftwareUpdate]:
        """List software updates with fleet-wide counts (missing / installed / unknown / total devices). By default only non-expired, non-superseded updates that are missing on at least one device. Filter by title fragment or KB number. Paginated."""
        return await ctx.site(site).reader.list_software_updates(
            name_contains=name_contains,
            article_id=article_id,
            missing_only=missing_only,
            include_superseded=include_superseded,
            limit=limit,
            offset=offset,
        )

    @register_tool(
        mcp,
        ctx,
        name="list_update_groups",
        title="List software update groups",
        annotations=READ_ONLY,
    )
    async def list_update_groups(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[UpdateGroup]:
        """List software update groups with update counts and compliance, optionally filtered by name. Paginated."""
        return await ctx.site(site).reader.list_update_groups(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_update_sync_status",
        title="Get software update sync status",
        annotations=READ_ONLY,
    )
    async def get_update_sync_status(site: Site = None) -> list[UpdateSyncStatus]:
        """Software update point synchronisation: WSUS server, last successful sync, last state and error code."""
        return await ctx.site(site).reader.get_update_sync_status()

    @register_tool(
        mcp,
        ctx,
        name="list_distribution_points",
        title="List distribution points",
        annotations=READ_ONLY,
    )
    async def list_distribution_points(
        limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[DistributionPoint]:
        """List distribution points (server, site code, SSL state). Paginated."""
        return await ctx.site(site).reader.list_distribution_points(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_packages",
        title="List packages",
        annotations=READ_ONLY,
    )
    async def list_packages(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[SitePackage]:
        """List legacy packages (PackageID, name, version, size in KB, programs), optionally filtered by name. Paginated."""
        return await ctx.site(site).reader.list_packages(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_site_systems",
        title="List site system status",
        annotations=READ_ONLY,
    )
    async def list_site_systems(
        limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[SiteSystemStatus]:
        """Status of site systems by role: server, status (0 OK, 1 warning, 2 critical), availability, free and total disk space in KB. Paginated."""
        return await ctx.site(site).reader.list_site_systems(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_component_status",
        title="List component status",
        annotations=READ_ONLY,
    )
    async def list_component_status(
        problems_only: bool = True,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[ComponentStatus]:
        """Site component status with error, warning and info counts. By default only components with errors or warnings. Paginated."""
        return await ctx.site(site).reader.list_component_status(
            problems_only=problems_only, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_configuration_baselines",
        title="List configuration baselines",
        annotations=READ_ONLY,
    )
    async def list_configuration_baselines(
        name_contains: NameFragment | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[ConfigurationBaseline]:
        """List configuration baselines with their compliance counts (compliant / non-compliant / failed), optionally filtered by name. Paginated."""
        return await ctx.site(site).reader.list_configuration_baselines(
            name_contains=name_contains, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_baseline_assignments",
        title="List baseline deployments",
        annotations=READ_ONLY,
    )
    async def list_baseline_assignments(
        collection_id: CollectionId | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[BaselineAssignment]:
        """List configuration baseline deployments (which baseline targets which collection, remediation on/off), optionally for one collection. Paginated."""
        return await ctx.site(site).reader.list_baseline_assignments(
            collection_id=collection_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_deployments",
        title="List deployments",
        annotations=READ_ONLY,
    )
    async def list_deployments(
        collection_id: CollectionId | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Deployment]:
        """List deployment summaries, optionally for one collection. Paginated."""
        return await ctx.site(site).reader.list_deployments(
            collection_id=collection_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp, ctx, name="get_primary_users", title="Get primary users", annotations=READ_ONLY
    )
    async def get_primary_users(resource_id: ResourceId, site: Site = None) -> list[PrimaryUser]:
        """List the primary users (user-device affinity) of a device, as shown in the console."""
        return await ctx.site(site).reader.get_primary_users(resource_id)

    @register_tool(mcp, ctx, name="get_devices", title="Get devices by name", annotations=READ_ONLY)
    async def get_devices(
        names: Annotated[list[NameFragment], Field(min_length=1, max_length=50)], site: Site = None
    ) -> DeviceBatch:
        """Get up to 50 devices by exact name in one call. Missing names are listed in not_found."""
        return await ctx.site(site).reader.get_devices(names)

    @register_tool(
        mcp, ctx, name="compare_devices", title="Compare two devices", annotations=READ_ONLY
    )
    async def compare_devices(
        first_name: NameFragment, second_name: NameFragment, site: Site = None
    ) -> DeviceComparison:
        """Compare two devices: properties, collections and installed software (inventory)."""
        return await ctx.site(site).reader.compare_devices(first_name, second_name)

    @register_tool(
        mcp,
        ctx,
        name="find_duplicate_devices",
        title="Find duplicate devices",
        annotations=READ_ONLY,
    )
    async def find_duplicate_devices(site: Site = None) -> DuplicateDevices:
        """Device records that share a name (up to 5000 devices checked). Same name does not prove a duplicate."""
        return await ctx.site(site).reader.find_duplicate_devices()

    @register_tool(
        mcp, ctx, name="compare_collections", title="Compare two collections", annotations=READ_ONLY
    )
    async def compare_collections(
        first_collection_id: CollectionId,
        second_collection_id: CollectionId,
        limit: Limit = None,
        site: Site = None,
    ) -> CollectionComparison:
        """Members in only one of two collections, and how many are in both."""
        return await ctx.site(site).reader.compare_collections(
            first_collection_id, second_collection_id, limit=limit
        )

    @register_tool(
        mcp,
        ctx,
        name="list_empty_collections",
        title="List empty collections",
        annotations=READ_ONLY,
    )
    async def list_empty_collections(
        collection_type: Literal[1, 2] | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Collection]:
        """Collections with no members (1=user, 2=device). Empty does not mean unused or safe to delete. Paginated."""
        return await ctx.site(site).reader.list_empty_collections(
            collection_type=collection_type, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="list_unused_applications",
        title="List undeployed applications",
        annotations=READ_ONLY,
    )
    async def list_unused_applications(
        limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[Application]:
        """Applications (not expired) with no deployments. Task sequences and dependencies are not checked, so this does not mean safe to delete. References outside the account's security scope are hidden. Paginated."""
        return await ctx.site(site).reader.list_unused_applications(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_failed_deployments",
        title="List deployments with errors",
        annotations=READ_ONLY,
    )
    async def list_failed_deployments(
        limit: Limit = None, offset: Offset = 0, site: Site = None
    ) -> Page[Deployment]:
        """Deployments that report at least one error. Use get_deployment_results for the devices. Paginated."""
        return await ctx.site(site).reader.list_failed_deployments(limit=limit, offset=offset)

    @register_tool(
        mcp,
        ctx,
        name="list_upcoming_deadlines",
        title="List upcoming deadlines",
        annotations=READ_ONLY,
    )
    async def list_upcoming_deadlines(
        days: Annotated[int, Field(ge=1, le=365, description="Look ahead this many days.")] = 14,
        site: Site = None,
    ) -> Deadlines:
        """Enabled application and software update deployments whose deadline falls in the coming days. Deadlines set in client local time are not converted and may be off by the time zone difference."""
        return await ctx.site(site).reader.list_upcoming_deadlines(days)

    @register_tool(mcp, ctx, name="get_audit_log", title="Get audit log", annotations=READ_ONLY)
    async def get_audit_log(limit: Limit = None, site: Site = None) -> AuditEntries:
        """Newest entries of this server's own audit log (plans and changes made through it); needs a log file."""
        if site:
            ctx.site(site)  # rejects an unknown name
        # Single-site entries carry no `site` field: filtering would hide all of them.
        found = ctx.audit.tail(limit or 25, site if ctx.sites else None)
        if found is None:
            return AuditEntries(
                entries=[],
                truncated=False,
                notice="The audit log goes to stderr; set SCCM_MCP_AUDIT_LOG_PATH to read it here.",
            )
        return AuditEntries(entries=found[0], truncated=found[1])

    @register_tool(
        mcp,
        ctx,
        name="get_device_deployments",
        title="Get device deployments",
        annotations=READ_ONLY,
    )
    async def get_device_deployments(
        resource_id: ResourceId, site: Site = None
    ) -> DeviceDeployments:
        """Deployments targeted at the collections of a device. Targeted does not mean installed; user-targeted deployments are not included."""
        return await ctx.site(site).reader.get_device_deployments(resource_id)

    @register_tool(
        mcp, ctx, name="get_device_timeline", title="Get device timeline", annotations=READ_ONLY
    )
    async def get_device_timeline(
        resource_id: ResourceId, limit: Limit = None, site: Site = None
    ) -> DeviceTimeline:
        """Dated events of one device (logon, client health, boot, software installs), newest first. Inventory times may be client local time, so the order between sources can be off by hours."""
        return await ctx.site(site).reader.get_device_timeline(resource_id, limit=limit)

    @register_tool(
        mcp,
        ctx,
        name="list_unused_collections",
        title="List unused collections",
        annotations=READ_ONLY,
    )
    async def list_unused_collections(
        collection_type: Literal[1, 2] | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> Page[Collection]:
        """Custom collections with no deployment, baseline, automatic deployment rule or other collection referring to them. Maintenance windows, variables and client settings are not checked, so this does not mean safe to delete. Paginated."""
        return await ctx.site(site).reader.list_unused_collections(
            collection_type=collection_type, limit=limit, offset=offset
        )

    @register_tool(mcp, ctx, name="get_site_health", title="Get site health", annotations=READ_ONLY)
    async def get_site_health(site: Site = None) -> SiteHealth:
        """Components and site systems with warnings or errors, active alerts and update sync, in one call. Component status covers the time since midnight."""
        return await ctx.site(site).reader.get_site_health()

    @register_tool(mcp, ctx, name="compare_sites", title="Compare sites", annotations=READ_ONLY)
    async def compare_sites() -> SiteComparison:
        """Version and fleet counts of every configured site side by side; a failing site reports its error."""
        snapshots = []
        for name, c in (ctx.sites or {ctx.name: ctx}).items():
            try:
                info = await c.reader.get_site_info()
                fleet = await c.reader.get_fleet_summary()
                snapshots.append(SiteSnapshot(name=name, info=info, fleet=fleet))
            except SccmMcpError as exc:
                snapshots.append(SiteSnapshot(name=name, error=str(exc)))
        return SiteComparison(sites=snapshots)

    @register_tool(
        mcp,
        ctx,
        name="get_update_group",
        title="Get software update group",
        annotations=READ_ONLY,
    )
    async def get_update_group(
        group_id: ResourceId | None = None,
        deployment_id: DeploymentId | None = None,
        limit: Limit = None,
        offset: Offset = 0,
        site: Site = None,
    ) -> UpdateGroupDetail:
        """Updates in a software update group and where it is deployed. Give group_id (from list_update_groups) or deployment_id (from list_update_deployments); the latter works even when the group itself is hidden. Updates are paginated."""
        return await ctx.site(site).reader.get_update_group(
            group_id=group_id, deployment_id=deployment_id, limit=limit, offset=offset
        )

    @register_tool(
        mcp,
        ctx,
        name="get_distribution_point",
        title="Get distribution point",
        annotations=READ_ONLY,
    )
    async def get_distribution_point(
        server_name: ServerName,
        site: Site = None,
    ) -> DistributionPointDetail:
        """One distribution point by full server name (from list_distribution_points), with the number of content objects assigned to it."""
        return await ctx.site(site).reader.get_distribution_point(server_name)

    @register_tool(
        mcp,
        ctx,
        name="get_package",
        title="Get package",
        annotations=READ_ONLY,
        verified=False,  # no such object is visible on the test sites
    )
    async def get_package(
        package_id: ContentId,
        site: Site = None,
    ) -> SitePackage:
        """One legacy package by PackageID (from list_packages)."""
        return await ctx.site(site).reader.get_package(package_id)

    @register_tool(
        mcp,
        ctx,
        name="get_task_sequence",
        title="Get task sequence",
        annotations=READ_ONLY,
        verified=False,  # no such object is visible on the test sites
    )
    async def get_task_sequence(
        package_id: ContentId,
        site: Site = None,
    ) -> TaskSequence:
        """One task sequence by PackageID (from list_task_sequences). Steps are not returned."""
        return await ctx.site(site).reader.get_task_sequence(package_id)

    @register_tool(
        mcp,
        ctx,
        name="get_maintenance_windows",
        title="Get collection maintenance windows",
        annotations=READ_ONLY,
        verified=False,  # no such object is visible on the test sites
    )
    async def get_maintenance_windows(
        collection_id: CollectionId,
        site: Site = None,
    ) -> MaintenanceWindows:
        """Maintenance windows set on a collection."""
        return await ctx.site(site).reader.get_maintenance_windows(collection_id)

    @register_tool(
        mcp,
        ctx,
        name="get_device_maintenance_windows",
        title="Get device maintenance windows",
        annotations=READ_ONLY,
        verified=False,  # no such object is visible on the test sites
    )
    async def get_device_maintenance_windows(
        resource_id: ResourceId,
        site: Site = None,
    ) -> MaintenanceWindows:
        """Maintenance windows a device gets from all its collections."""
        return await ctx.site(site).reader.get_device_maintenance_windows(resource_id)

    @register_tool(
        mcp,
        ctx,
        name="get_device_variables",
        title="Get device variables",
        annotations=READ_ONLY,
        verified=False,  # no such object is visible on the test sites
    )
    async def get_device_variables(
        resource_id: ResourceId,
        site: Site = None,
    ) -> DeviceVariables:
        """Names of a device's own variables and whether each is masked. Values are never returned."""
        return await ctx.site(site).reader.get_device_variables(resource_id)
