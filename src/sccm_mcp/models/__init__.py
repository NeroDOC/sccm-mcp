"""Result models returned by the read tools (all values originate from ConfigMgr: untrusted)."""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

T = TypeVar("T")
MAX_STR = 500


def _trunc(v: Any) -> Any:
    if isinstance(v, str) and len(v) > MAX_STR:
        return v[:MAX_STR] + "...[truncated]"
    return v


def _trunc_list(v: Any) -> Any:
    if isinstance(v, list):
        return [_trunc(x) for x in v[:20]]
    return v


Str = Annotated[str | None, BeforeValidator(_trunc)]
StrList = Annotated[list[str] | None, BeforeValidator(_trunc_list)]


class _Model(BaseModel):
    """Fields declare the ConfigMgr property name as ``validation_alias``.

    Pydantic would publish that alias as the *required* property of the MCP output schema, while
    results are serialised under the snake_case field names, so the client's schema validation
    would reject every result. Hence the aliases are moved into a before-validator.
    """

    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    _sccm_names: ClassVar[dict[str, str]] = {}

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        cls._sccm_names = {
            f.validation_alias: n
            for n, f in cls.model_fields.items()
            if isinstance(f.validation_alias, str)
        }
        for f in cls.model_fields.values():
            f.validation_alias = None
        cls.model_rebuild(force=True)

    @model_validator(mode="before")
    @classmethod
    def _rename(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {cls._sccm_names.get(k, k): v for k, v in data.items()}
        return data


class Page(BaseModel, Generic[T]):
    items: list[T]
    count: int
    offset: int
    truncated: bool = Field(description="True if more results exist beyond this page.")
    next_offset: int | None = None
    notice: str | None = None


class SiteInfo(_Model):
    site_code: Str = Field(None, validation_alias="SiteCode")
    site_name: Str = Field(None, validation_alias="SiteName")
    server_name: Str = Field(None, validation_alias="ServerName")
    version: Str = Field(None, validation_alias="Version")
    build_number: int | None = Field(None, validation_alias="BuildNumber")


class SiteRef(BaseModel):
    name: str
    server: str


class Device(_Model):
    resource_id: int = Field(validation_alias="ResourceId")
    name: Str = Field(None, validation_alias="Name")
    domain: Str = Field(None, validation_alias="ResourceDomainORWorkgroup")
    has_client: bool | None = Field(None, validation_alias="Client")
    active: bool | None = Field(None, validation_alias="Active")
    client_version: Str = Field(None, validation_alias="ClientVersion")
    operating_system: Str = Field(None, validation_alias="OperatingSystemNameandVersion")
    last_logon_user: Str = Field(None, validation_alias="LastLogonUserName")
    last_logon_timestamp: Str = Field(None, validation_alias="LastLogonTimestamp")
    ip_addresses: StrList = Field(None, validation_alias="IPAddresses")
    mac_addresses: StrList = Field(None, validation_alias="MACAddresses")
    ad_site: Str = Field(None, validation_alias="ADSiteName")


class Collection(_Model):
    collection_id: str = Field(validation_alias="CollectionID")
    name: Str = Field(None, validation_alias="Name")
    comment: Str = Field(None, validation_alias="Comment")
    collection_type: int | None = Field(
        None, validation_alias="CollectionType", description="1=user, 2=device"
    )
    member_count: int | None = Field(None, validation_alias="MemberCount")
    limiting_collection_id: Str = Field(None, validation_alias="LimitToCollectionID")
    is_builtin: bool | None = Field(None, validation_alias="IsBuiltIn")
    last_refresh_time: Str = Field(None, validation_alias="FullEvaluationLastRefreshTime")


class CollectionMember(_Model):
    resource_id: int = Field(validation_alias="ResourceID")
    name: Str = Field(None, validation_alias="Name")
    domain: Str = Field(None, validation_alias="Domain")
    is_client: bool | None = Field(None, validation_alias="IsClient")
    is_active: bool | None = Field(None, validation_alias="IsActive")
    client_version: Str = Field(None, validation_alias="ClientVersion")


class ClientStatus(_Model):
    resource_id: int = Field(validation_alias="ResourceID")
    client_version: Str = None
    active_status: int | None = Field(
        None, validation_alias="ClientActiveStatus", description="1=active, 0=inactive"
    )
    last_active_time: Str = Field(None, validation_alias="LastActiveTime")
    last_policy_request: Str = Field(None, validation_alias="LastPolicyRequest")
    last_ddr: Str = Field(None, validation_alias="LastDDR")
    last_hardware_scan: Str = Field(None, validation_alias="LastHardwareScan")
    last_software_scan: Str = Field(None, validation_alias="LastSoftwareScan")


class Application(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    version: Str = Field(None, validation_alias="SoftwareVersion")
    is_expired: bool | None = Field(None, validation_alias="IsExpired")
    is_enabled: bool | None = Field(None, validation_alias="IsEnabled")
    deployments: int | None = Field(None, validation_alias="NumberOfDeployments")
    devices_with_app: int | None = Field(None, validation_alias="NumberOfDevicesWithApp")
    last_modified: Str = Field(None, validation_alias="DateLastModified")


class Deployment(_Model):
    deployment_id: Str = Field(None, validation_alias="DeploymentID")
    assignment_id: int | None = Field(None, validation_alias="AssignmentID")
    software_name: Str = Field(None, validation_alias="SoftwareName")
    collection_id: Str = Field(None, validation_alias="CollectionID")
    collection_name: Str = Field(None, validation_alias="CollectionName")
    feature_type: int | None = Field(None, validation_alias="FeatureType")
    deployment_time: Str = Field(None, validation_alias="DeploymentTime")
    targeted: int | None = Field(None, validation_alias="NumberTargeted")
    success: int | None = Field(None, validation_alias="NumberSuccess")
    errors: int | None = Field(None, validation_alias="NumberErrors")
    in_progress: int | None = Field(None, validation_alias="NumberInProgress")


class PrimaryUser(_Model):
    user_name: Str = None  # DOMAIN\user


class CollectionRule(BaseModel):
    rule_type: str = Field(
        description="direct, query, include, exclude (or other:<ConfigMgr type>)"
    )
    name: Str = None
    resource_id: int | None = Field(None, description="direct rules: the device ResourceID")
    collection_id: Str = Field(None, description="include/exclude rules: the referenced collection")
    query_expression: Str = Field(None, description="query rules: the WQL text (untrusted data)")


class CollectionRelation(BaseModel):
    collection_id: str
    name: Str = None
    relation: str = Field(description="limited_to, include or exclude: how it refers to this one")


class CollectionRules(BaseModel):
    collection_id: str
    name: Str = None
    limiting_collection_id: Str = None
    rules: Page[CollectionRule]
    used_by: list[CollectionRelation] = Field(
        description="Collections whose limit or rules refer to this collection"
    )


class InstalledSoftware(_Model):
    name: Str = Field(None, validation_alias="ProductName")
    version: Str = Field(None, validation_alias="ProductVersion")
    publisher: Str = Field(None, validation_alias="Publisher")
    install_date: Str = Field(None, validation_alias="InstallDate")


class Disk(BaseModel):
    drive: Str = None
    file_system: Str = None
    volume_name: Str = None
    size_mb: int | None = None
    free_mb: int | None = None


class DeviceHardware(BaseModel):
    resource_id: int
    manufacturer: Str = None
    model: Str = None
    system_type: Str = None
    serial_number: Str = None
    bios_version: Str = None
    bios_release_date: Str = None
    os_caption: Str = None
    os_version: Str = None
    os_build: Str = None
    os_install_date: Str = None
    last_boot_time: Str = None
    cpu_name: Str = None
    cpu_cores: int | None = None
    cpu_logical_processors: int | None = None
    memory_mb: int | None = None
    disks: list[Disk] = Field(default_factory=list)
    last_hardware_scan: Str = None


class DeploymentResult(_Model):
    """One device's result for a deployment. Codes are raw ConfigMgr values."""

    device_id: int | None = Field(None, validation_alias="ResourceID")
    device_name: Str = Field(None, validation_alias="DeviceName")
    status: Str = Field(None, validation_alias="StatusDescription")
    status_code: int | None = Field(None, validation_alias="StatusType")
    error_code: int | None = Field(None, validation_alias="StatusErrorCode")
    time: Str = Field(None, validation_alias="StatusTime")


class AppDeploymentResult(_Model):
    device_id: int | None = Field(None, validation_alias="MachineID")
    device_name: Str = Field(None, validation_alias="MachineName")
    compliance_state: int | None = Field(None, validation_alias="ComplianceState")
    enforcement_state: int | None = Field(None, validation_alias="EnforcementState")
    installed_state: int | None = Field(None, validation_alias="InstalledState")
    status_code: int | None = Field(None, validation_alias="StatusType")
    time: Str = Field(None, validation_alias="StartTime")


class DeploymentResults(BaseModel):
    deployment: Deployment
    kind: str = Field(description="application or software_update")
    results: Page[DeploymentResult] | Page[AppDeploymentResult]


class UpdateStatus(_Model):
    update_id: int | None = Field(None, validation_alias="CI_ID")
    title: Str = Field(None, validation_alias="LocalizedDisplayName")
    article_id: Str = Field(None, validation_alias="ArticleID")
    bulletin_id: Str = Field(None, validation_alias="BulletinID")
    status_code: int | None = Field(None, validation_alias="Status")
    last_checked: Str = Field(None, validation_alias="LastStatusCheckTime")


class UpdateCompliance(BaseModel):
    resource_id: int
    counts: dict[str, int] = Field(description="Updates per status over everything we read")
    compliant: bool = Field(description="True when no update is required (status 2)")
    items: list[UpdateStatus]
    truncated: bool = Field(description="True if items or the underlying read was cut off")
    notice: str | None = None


class TaskSequence(_Model):
    package_id: Str = Field(None, validation_alias="PackageID")
    name: Str = Field(None, validation_alias="Name")
    description: Str = Field(None, validation_alias="Description")
    version: Str = Field(None, validation_alias="Version")
    last_refresh: Str = Field(None, validation_alias="LastRefreshTime")
    source_date: Str = Field(None, validation_alias="SourceDate")
    references: int | None = Field(None, validation_alias="ReferencesCount")


class ConfigurationBaseline(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    version: int | None = Field(None, validation_alias="CIVersion")
    is_assigned: bool | None = Field(None, validation_alias="IsAssigned")
    assigned: int | None = Field(None, validation_alias="AssignedCount")
    compliant: int | None = Field(None, validation_alias="ComplianceCount")
    non_compliant: int | None = Field(None, validation_alias="NonComplianceCount")
    failed: int | None = Field(None, validation_alias="FailureCount")
    compliant_percentage: float | None = Field(None, validation_alias="CompliantPercentage")


class BaselineAssignment(_Model):
    assignment_id: int | None = Field(None, validation_alias="AssignmentID")
    name: Str = Field(None, validation_alias="AssignmentName")
    collection_id: Str = Field(None, validation_alias="TargetCollectionID")
    baseline_unique_id: Str = Field(None, validation_alias="AssignedCI_UniqueID")
    enabled: bool | None = Field(None, validation_alias="Enabled")
    remediation: bool | None = Field(None, validation_alias="EnforcementEnabled")


class StaleDevice(_Model):
    resource_id: int | None = Field(None, validation_alias="ResourceID")
    name: Str = Field(None, validation_alias="Name")
    has_client: bool | None = Field(None, validation_alias="IsClient")
    last_active: Str = Field(None, validation_alias="LastActiveTime")
    last_ad_logon: Str = Field(None, validation_alias="ADLastLogonTime")
    last_logon_user: Str = Field(None, validation_alias="LastLogonUser")
    operating_system: Str = Field(None, validation_alias="DeviceOS")
    os_build: Str = Field(None, validation_alias="DeviceOSBuild")
    client_version: Str = Field(None, validation_alias="ClientVersion")


class SoftwareUpdate(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    title: Str = Field(None, validation_alias="LocalizedDisplayName")
    article_id: Str = Field(None, validation_alias="ArticleID")
    bulletin_id: Str = Field(None, validation_alias="BulletinID")
    severity: int | None = Field(None, validation_alias="Severity")
    date_posted: Str = Field(None, validation_alias="DatePosted")
    is_deployed: bool | None = Field(None, validation_alias="IsDeployed")
    missing: int | None = Field(None, validation_alias="NumMissing")
    installed: int | None = Field(None, validation_alias="NumPresent")
    unknown: int | None = Field(None, validation_alias="NumUnknown")
    total: int | None = Field(None, validation_alias="NumTotal")


class UpdateGroup(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    updates: int | None = Field(None, validation_alias="NumberOfUpdates")
    is_deployed: bool | None = Field(None, validation_alias="IsDeployed")
    compliant: int | None = Field(None, validation_alias="NumCompliant")
    non_compliant: int | None = Field(None, validation_alias="NumNonCompliant")
    unknown: int | None = Field(None, validation_alias="NumUnknown")
    percent_compliant: float | None = Field(None, validation_alias="PercentCompliant")
    last_status: Str = Field(None, validation_alias="LastStatusTime")
    created: Str = Field(None, validation_alias="DateCreated")
    modified: Str = Field(None, validation_alias="DateLastModified")


class DistributionPoint(_Model):
    server: Str = Field(None, validation_alias="ServerName")
    site_code: Str = Field(None, validation_alias="SiteCode")
    ssl_state: int | None = Field(None, validation_alias="SslState")


class SitePackage(_Model):
    package_id: Str = Field(None, validation_alias="PackageID")
    name: Str = Field(None, validation_alias="Name")
    version: Str = Field(None, validation_alias="Version")
    manufacturer: Str = Field(None, validation_alias="Manufacturer")
    description: Str = Field(None, validation_alias="Description")
    size_kb: int | None = Field(None, validation_alias="PackageSize")
    last_refresh: Str = Field(None, validation_alias="LastRefreshTime")
    programs: int | None = Field(None, validation_alias="NumOfPrograms")


class SiteSystemStatus(_Model):
    site_system: Str = Field(None, validation_alias="SiteSystem", exclude=True)
    server: Str = Field(None, description="Server name, taken from the site system path")
    role: Str = Field(None, validation_alias="Role")
    site_code: Str = Field(None, validation_alias="SiteCode")
    status: int | None = Field(
        None, validation_alias="Status", description="0 OK, 1 warning, 2 critical"
    )
    availability_state: int | None = Field(None, validation_alias="AvailabilityState")
    percent_free: int | None = Field(None, validation_alias="PercentFree")
    free_kb: int | None = Field(None, validation_alias="BytesFree")
    total_kb: int | None = Field(None, validation_alias="BytesTotal")
    down_since: Str = Field(None, validation_alias="DownSince")


class ComponentStatus(_Model):
    component: Str = Field(None, validation_alias="ComponentName")
    server: Str = Field(None, validation_alias="MachineName")
    site_code: Str = Field(None, validation_alias="SiteCode")
    status: int | None = Field(
        None, validation_alias="Status", description="0 OK, 1 warning, 2 critical"
    )
    state: int | None = Field(None, validation_alias="State")
    availability_state: int | None = Field(None, validation_alias="AvailabilityState")
    errors: int | None = Field(None, validation_alias="Errors")
    warnings: int | None = Field(None, validation_alias="Warnings")
    infos: int | None = Field(None, validation_alias="Infos")
    last_contacted: Str = Field(None, validation_alias="LastContacted")


class UpdateSyncStatus(_Model):
    site_code: Str = Field(None, validation_alias="SiteCode")
    wsus_server: Str = Field(None, validation_alias="WSUSServerName")
    source: Str = Field(None, validation_alias="WSUSSourceServer")
    last_successful_sync: Str = Field(None, validation_alias="LastSuccessfulSyncTime")
    last_sync_state: int | None = Field(None, validation_alias="LastSyncState")
    last_sync_state_time: Str = Field(None, validation_alias="LastSyncStateTime")
    last_error_code: int | None = Field(None, validation_alias="LastSyncErrorCode")
    catalog_version: int | None = Field(None, validation_alias="SyncCatalogVersion")


class Administrator(_Model):
    admin_id: int | None = Field(None, validation_alias="AdminID")
    logon_name: Str = Field(None, validation_alias="LogonName")
    display_name: Str = Field(None, validation_alias="DisplayName")
    is_group: bool | None = Field(None, validation_alias="IsGroup")
    created: Str = Field(None, validation_alias="CreatedDate")
    modified: Str = Field(None, validation_alias="LastModifiedDate")


class MyPermissions(BaseModel):
    logon_name: str = Field(description="The account that was looked up")
    found: bool
    administrator: Administrator | None = None
    roles: list[str] | None = None
    security_scopes: list[str] | None = None
    collections: list[str] | None = None
    notice: str | None = None
