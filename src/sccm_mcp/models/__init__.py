"""Result models returned by the read tools (all values originate from ConfigMgr: untrusted)."""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

T = TypeVar("T")
MAX_STR = 500


def _trunc(v: Any) -> Any:
    if isinstance(v, str) and len(v) > MAX_STR:
        return v[:MAX_STR] + "...[truncated]"
    return v


def _trunc_deep(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _trunc_deep(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_trunc_deep(x) for x in v]
    return _trunc(v)


def _trunc_list(v: Any) -> Any:
    if isinstance(v, list):
        return [_trunc(x) for x in v[:20]]
    return v


Str = Annotated[str | None, BeforeValidator(_trunc)]
StrList = Annotated[list[str] | None, BeforeValidator(_trunc_list)]
# the same cut for required values
Text = Annotated[str, BeforeValidator(_trunc)]
TextList = Annotated[list[str], BeforeValidator(_trunc_list)]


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
        cls._sccm_names = cls._sccm_names | {  # a subclass keeps its parent's names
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


class RefreshSchedule(_Model):
    """One ConfigMgr schedule token. Only the fields of its kind are set."""

    kind: Str = Field(
        None,
        validation_alias="@odata.type",
        description="RecurInterval, RecurWeekly, RecurMonthlyByDate, RecurMonthlyByWeekday "
        "or NonRecurring",
    )
    start_time: Str = Field(None, validation_alias="StartTime")
    is_gmt: bool | None = Field(None, validation_alias="IsGMT")
    day_span: int | None = Field(None, validation_alias="DaySpan", description="Every N days")
    hour_span: int | None = Field(None, validation_alias="HourSpan", description="Every N hours")
    minute_span: int | None = Field(
        None, validation_alias="MinuteSpan", description="Every N minutes"
    )
    day_of_week: int | None = Field(None, validation_alias="Day", description="1=Sunday")
    week_order: int | None = Field(
        None, validation_alias="WeekOrder", description="0=last, 1=first ... 4=fourth"
    )
    month_day: int | None = Field(None, validation_alias="MonthDay", description="0=last day")
    every_n_weeks: int | None = Field(None, validation_alias="ForNumberOfWeeks")
    every_n_months: int | None = Field(None, validation_alias="ForNumberOfMonths")

    @field_validator("kind")
    @classmethod
    def _short_kind(cls, value: str | None) -> str | None:
        return value.rpartition("SMS_ST_")[2] if value else value


class CollectionDetail(Collection):
    refresh_type: int | None = Field(
        None,
        validation_alias="RefreshType",
        description="1=manual, 2=scheduled, 4=incremental, 6=scheduled and incremental",
    )
    current_status: int | None = Field(
        None, validation_alias="CurrentStatus", description="1=ready; other values: not ready"
    )
    last_change_time: Str = Field(None, validation_alias="LastChangeTime")
    last_member_change_time: Str = Field(None, validation_alias="LastMemberChangeTime")
    last_incremental_refresh_time: Str = Field(
        None, validation_alias="IncrementalEvaluationLastRefreshTime"
    )
    next_full_refresh_time: Str = Field(None, validation_alias="FullEvaluationNextRefreshTime")
    include_exclude_rules: int | None = Field(
        None, validation_alias="IncludeExcludeCollectionsCount"
    )
    folder: Str = Field(None, validation_alias="ObjectPath")
    refresh_schedule: list[RefreshSchedule] | None = Field(
        None, description="Full refresh schedule; null unless refresh_type is 2 or 6"
    )


class ClientApproval(_Model):
    resource_id: int = Field(validation_alias="ResourceID")
    name: Str = Field(None, validation_alias="Name")
    domain: Str = Field(None, validation_alias="Domain")
    is_client: bool | None = Field(None, validation_alias="IsClient")
    approval: int | None = Field(
        None, validation_alias="IsApproved", description="0=not approved, 1=approved, 2=n/a"
    )
    blocked: bool | None = Field(None, validation_alias="IsBlocked")
    last_active_time: Str = Field(None, validation_alias="LastActiveTime")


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
    boundary_groups: Str = Field(None, description="Boundary groups the device is in")


class Application(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    version: Str = Field(None, validation_alias="SoftwareVersion")
    is_expired: bool | None = Field(None, validation_alias="IsExpired")
    is_enabled: bool | None = Field(None, validation_alias="IsEnabled")
    deployments: int | None = Field(None, validation_alias="NumberOfDeployments")
    devices_with_app: int | None = Field(None, validation_alias="NumberOfDevicesWithApp")
    last_modified: Str = Field(None, validation_alias="DateLastModified")


class ApplicationDetail(Application):
    manufacturer: Str = Field(None, validation_alias="Manufacturer")
    is_superseded: bool | None = Field(None, validation_alias="IsSuperseded")
    is_superseding: bool | None = Field(None, validation_alias="IsSuperseding")
    is_deployed: bool | None = Field(None, validation_alias="IsDeployed")
    has_content: bool | None = Field(None, validation_alias="HasContent")
    created: Str = Field(None, validation_alias="DateCreated")
    created_by: Str = Field(None, validation_alias="CreatedBy")
    modified_by: Str = Field(None, validation_alias="LastModifiedBy")
    deployment_types: int | None = Field(None, validation_alias="NumberOfDeploymentTypes")
    dependent_task_sequences: int | None = Field(None, validation_alias="NumberOfDependentTS")
    devices_with_failure: int | None = Field(None, validation_alias="NumberOfDevicesWithFailure")
    users_with_app: int | None = Field(None, validation_alias="NumberOfUsersWithApp")
    users_with_failure: int | None = Field(None, validation_alias="NumberOfUsersWithFailure")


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


class DeploymentDetail(Deployment):
    intent: int | None = Field(
        None, validation_alias="DeploymentIntent", description="1=required, 2=available"
    )
    enforcement_deadline: Str = Field(None, validation_alias="EnforcementDeadline")
    enabled: bool | None = Field(None, validation_alias="Enabled")
    created: Str = Field(None, validation_alias="CreationTime")
    modified: Str = Field(None, validation_alias="ModificationTime")
    summarized: Str = Field(
        None, validation_alias="SummarizationTime", description="When the counts were computed"
    )
    unknown: int | None = Field(None, validation_alias="NumberUnknown")
    other: int | None = Field(None, validation_alias="NumberOther")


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


class BaselineDetail(ConfigurationBaseline):
    description: Str = Field(None, validation_alias="LocalizedDescription")
    is_enabled: bool | None = Field(None, validation_alias="IsEnabled")
    in_use: bool | None = Field(None, validation_alias="InUse")
    activated: int | None = Field(None, validation_alias="ActivatedCount")
    created: Str = Field(None, validation_alias="DateCreated")
    created_by: Str = Field(None, validation_alias="CreatedBy")
    modified: Str = Field(None, validation_alias="DateLastModified")
    modified_by: Str = Field(None, validation_alias="LastModifiedBy")


class OsBuildDevice(_Model):
    resource_id: int | None = Field(None, validation_alias="ResourceID")
    name: Str = Field(None, validation_alias="Name")
    os: Str = Field(None, validation_alias="DeviceOS")
    os_build: Str = Field(None, validation_alias="DeviceOSBuild")
    primary_user: Str = Field(None, validation_alias="PrimaryUser")
    last_active: Str = Field(None, validation_alias="LastActiveTime")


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
    active: bool | None = Field(None, validation_alias="IsActive")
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


class SoftwareUpdateDetail(SoftwareUpdate):
    description: Str = Field(None, validation_alias="LocalizedDescription")
    url: Str = Field(None, validation_alias="LocalizedInformativeURL")
    custom_severity: int | None = Field(None, validation_alias="CustomSeverity")
    date_revised: Str = Field(None, validation_alias="DateRevised")
    percent_compliant: float | None = Field(None, validation_alias="PercentCompliant")
    not_applicable: int | None = Field(None, validation_alias="NumNotApplicable")
    max_run_seconds: int | None = Field(None, validation_alias="MaxExecutionTime")
    content_downloaded: bool | None = Field(None, validation_alias="IsContentProvisioned")
    is_superseded: bool | None = Field(None, validation_alias="IsSuperseded")
    is_expired: bool | None = Field(None, validation_alias="IsExpired")


class NoncompliantDevice(_Model):
    device_id: int | None = Field(None, validation_alias="MachineID")
    device_name: Str = None
    last_checked: Str = Field(None, validation_alias="LastStatusCheckTime")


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


class User(_Model):
    resource_id: int | None = Field(None, validation_alias="ResourceId")
    name: Str = Field(None, validation_alias="Name")
    full_name: Str = Field(None, validation_alias="FullUserName")
    user_name: Str = Field(None, validation_alias="UserName")
    unique_name: Str = Field(None, validation_alias="UniqueUserName")
    mail: Str = Field(None, validation_alias="Mail")
    upn: Str = Field(None, validation_alias="UserPrincipalName")
    domain: Str = Field(None, validation_alias="FullDomainName")
    created: Str = Field(None, validation_alias="CreationDate")


class UserDetail(User):
    sid: Str = Field(None, validation_alias="SID")
    distinguished_name: Str = Field(None, validation_alias="DistinguishedName")
    ou_names: StrList = Field(None, validation_alias="UserOUName")
    disabled: bool | None = Field(
        None,
        validation_alias="UserAccountControl",
        description="Active Directory account disabled, as of the last discovery",
    )

    @field_validator("disabled", mode="before")
    @classmethod
    def _account_disabled_bit(cls, v: Any) -> Any:
        return v if v is None or isinstance(v, bool) else bool(v & 2)


class AutoDeploymentRule(_Model):
    rule_id: int | None = Field(None, validation_alias="AutoDeploymentID")
    name: Str = Field(None, validation_alias="Name")
    description: Str = Field(None, validation_alias="Description")
    collection_id: Str = Field(None, validation_alias="CollectionID")
    enabled: bool | None = Field(None, validation_alias="AutoDeploymentEnabled")
    last_run: Str = Field(None, validation_alias="LastRunTime")
    last_error_code: int | None = Field(None, validation_alias="LastErrorCode")
    last_error_time: Str = Field(None, validation_alias="LastErrorTime")


class UpdateDeployment(_Model):
    assignment_id: int | None = Field(None, validation_alias="AssignmentID")
    name: Str = Field(None, validation_alias="AssignmentName")
    deployment_id: Str = Field(None, validation_alias="AssignmentUniqueID")
    collection_id: Str = Field(None, validation_alias="TargetCollectionID")
    created: Str = Field(None, validation_alias="CreationTime")
    start: Str = Field(None, validation_alias="StartTime")
    deadline: Str = Field(None, validation_alias="EnforcementDeadline")
    enabled: bool | None = Field(None, validation_alias="Enabled")
    modified: Str = Field(None, validation_alias="LastModificationTime")
    modified_by: Str = Field(None, validation_alias="LastModifiedBy")


class AppDeployment(_Model):
    assignment_id: int | None = Field(None, validation_alias="AssignmentID")
    name: Str = Field(None, validation_alias="AssignmentName")
    application: Str = Field(None, validation_alias="ApplicationName")
    deployment_id: Str = Field(None, validation_alias="AssignmentUniqueID")
    collection_id: Str = Field(None, validation_alias="TargetCollectionID")
    collection_name: Str = Field(None, validation_alias="CollectionName")
    created: Str = Field(None, validation_alias="CreationTime")
    start: Str = Field(None, validation_alias="StartTime")
    deadline: Str = Field(None, validation_alias="EnforcementDeadline")
    offer_type: int | None = Field(
        None, validation_alias="OfferTypeID", description="0 required, 2 available"
    )
    enabled: bool | None = Field(None, validation_alias="Enabled")


class SecurityScope(_Model):
    scope_id: Str = Field(None, validation_alias="CategoryID")
    name: Str = Field(None, validation_alias="CategoryName")
    description: Str = Field(None, validation_alias="CategoryDescription")
    objects: int | None = Field(None, validation_alias="NumberOfObjects")
    admins: int | None = Field(None, validation_alias="NumberOfAdmins")


class SiteAlert(_Model):
    alert_id: int | None = Field(None, validation_alias="ID")
    name: Str = Field(None, validation_alias="Name")
    state: int | None = Field(
        None,
        validation_alias="AlertState",
        description="0 active, 1 postponed, 2 canceled, 3 unknown, 4 disabled, 5 never triggered",
    )
    severity: int | None = Field(None, validation_alias="Severity")
    created: Str = Field(None, validation_alias="DateCreated")
    modified: Str = Field(None, validation_alias="DateLastModified")
    enabled: bool | None = Field(None, validation_alias="Enabled")
    feature_area: int | None = Field(None, validation_alias="FeatureArea")
    modified_by: Str = Field(None, validation_alias="LastModifiedBy")


class Folder(_Model):
    folder_id: int | None = Field(None, validation_alias="ContainerNodeID")
    name: Str = Field(None, validation_alias="Name")
    object_type: int | None = Field(None, validation_alias="ObjectType")
    object_type_name: Str = Field(None, validation_alias="ObjectTypeName")
    parent_id: int | None = Field(None, validation_alias="ParentContainerNodeID")


class ClientOperation(_Model):
    operation_id: int | None = Field(None, validation_alias="ID")
    collection_id: Str = Field(None, validation_alias="CollectionID")
    created_by: Str = Field(None, validation_alias="CreatedBy")
    action_type: int | None = Field(
        None, validation_alias="PrimaryActionType", description="Raw ConfigMgr code"
    )
    requested: Str = Field(None, validation_alias="RequestedTime")
    state: int | None = Field(None, validation_alias="State")
    total_clients: int | None = Field(None, validation_alias="TotalClients")
    completed_clients: int | None = Field(None, validation_alias="CompletedClients")
    expired: bool | None = Field(None, validation_alias="IsExpired")
    updated: Str = Field(None, validation_alias="TimeLastUpdated")


class NetworkAdapter(_Model):
    host_name: Str = Field(None, validation_alias="DNSHostName")
    ip_addresses: Str = Field(None, validation_alias="IPAddress", description="Comma separated")
    subnets: Str = Field(None, validation_alias="IPSubnet")
    gateways: Str = Field(None, validation_alias="DefaultIPGateway")
    mac: Str = Field(None, validation_alias="MACAddress")
    dhcp: bool | None = Field(None, validation_alias="DHCPEnabled")
    dns_domain: Str = Field(None, validation_alias="DNSDomain")
    ip_enabled: bool | None = Field(None, validation_alias="IPEnabled")
    service: Str = Field(None, validation_alias="ServiceName")


class DeviceSecurity(BaseModel):
    resource_id: int
    tpm_present: bool
    tpm_enabled: bool | None = None
    tpm_activated: bool | None = None
    tpm_owned: bool | None = None
    tpm_version: Str = None
    tpm_manufacturer: Str = None
    encryptable_volumes: int
    inventory_time: Str = None
    notice: str = "Encryption state (BitLocker on/off) is not in hardware inventory by default."


class ConsoleUsage(_Model):
    top_user: Str = Field(None, validation_alias="TopConsoleUser")
    total_minutes: int | None = Field(None, validation_alias="TotalConsoleTime")
    users: int | None = Field(None, validation_alias="TotalConsoleUsers")
    inventory_time: Str = Field(None, validation_alias="TimeStamp")


class SoftwareHit(BaseModel):
    resource_id: int
    device_name: str | None = None
    product: str | None = None
    version: str | None = None


class FleetSummary(BaseModel):
    devices: int
    with_client: int
    without_client: int
    by_os: dict[str, int]
    by_os_build: dict[str, int]
    by_client_version: dict[str, int]
    truncated: bool
    notice: str | None = None


class LowDiskDevice(BaseModel):
    resource_id: int
    device_name: str | None = None
    drive: str | None = None
    free_mb: int | None = None
    size_mb: int | None = None


class DeviceBatch(BaseModel):
    devices: list[Device] = Field(description="All records with a requested name")
    not_found: list[str]
    notice: str | None = None


class SoftwareDifference(BaseModel):
    name: Text
    first: TextList
    second: TextList


class DeviceComparison(BaseModel):
    first: Device
    second: Device
    different_fields: list[str] = Field(description="Device properties whose values differ")
    collections_only_first: list[str]
    collections_only_second: list[str]
    software_only_first: list[str]
    software_only_second: list[str]
    software_versions_differ: list[SoftwareDifference]
    complete: bool = Field(description="False if a list was cut: differences may be wrong")
    notice: str | None = None


class DuplicateDevice(BaseModel):
    name: str
    records: list[StaleDevice]


class DuplicateDevices(BaseModel):
    groups: list[DuplicateDevice]
    devices_scanned: int
    truncated: bool
    notice: str | None = None


class CollectionComparison(BaseModel):
    first: Collection
    second: Collection
    in_both: int
    only_first_count: int
    only_second_count: int
    only_first: list[CollectionMember]
    only_second: list[CollectionMember]
    notice: str | None = None


class Deadline(BaseModel):
    kind: str = Field(description="application or software_update")
    assignment_id: int | None = None
    name: Str = None
    collection_id: Str = None
    deadline: Text


class Deadlines(BaseModel):
    items: list[Deadline] = Field(description="Enabled deployments, earliest deadline first")
    truncated: bool
    notice: str | None = None


class AuditEntries(BaseModel):
    entries: list[Annotated[dict[str, Any], BeforeValidator(_trunc_deep)]] = Field(
        description="Newest first"
    )
    truncated: bool = Field(description="True if older entries exist")
    notice: str | None = None


class DeviceDeployments(BaseModel):
    resource_id: int
    collections_checked: int
    deployments: list[Deployment] = Field(
        description="Deployments targeted at the device's collections (not proof of installation)"
    )
    truncated: bool
    notice: str | None = None


class UserDeployments(BaseModel):
    resource_id: int
    collections_checked: int
    deployments: list[Deployment] = Field(
        description="Deployments targeted at the user's collections (not proof of installation)"
    )
    truncated: bool
    notice: str | None = None


class TimelineEvent(BaseModel):
    time: Text
    event: Text
    detail: Str = None


class DeviceTimeline(BaseModel):
    resource_id: int
    name: Str = None
    events: list[TimelineEvent] = Field(description="Newest first")
    truncated: bool
    unavailable: list[str] = Field(description="Sources that could not be read")


class SiteHealth(BaseModel):
    healthy: bool | None = Field(description="None when a section could not be read")
    components_with_problems: list[ComponentStatus]
    site_systems_with_problems: list[SiteSystemStatus]
    active_alerts: list[SiteAlert]
    update_sync: list[UpdateSyncStatus]
    unavailable: list[str] = Field(
        description="Sections that could not be read, returned no rows, or were cut"
    )


class SiteSnapshot(BaseModel):
    name: str
    info: SiteInfo | None = None
    fleet: FleetSummary | None = None
    error: str | None = None


class SiteComparison(BaseModel):
    sites: list[SiteSnapshot]


class MaintenanceTask(_Model):
    name: Str = Field(None, validation_alias="TaskName")
    site_code: Str = Field(None, validation_alias="SiteCode")
    enabled: bool | None = Field(None, validation_alias="Enabled")
    days_of_week: int | None = Field(
        None, validation_alias="DaysOfWeek", description="Raw ConfigMgr bit mask"
    )
    delete_older_than_days: int | None = Field(None, validation_alias="DeleteOlderThan")
    refresh_days: int | None = Field(None, validation_alias="NumRefreshDays")


class ContentStatus(_Model):
    package_id: Str = Field(None, validation_alias="PackageID")
    name: Str = Field(None, validation_alias="SoftwareName")
    size_kb: int | None = Field(None, validation_alias="SourceSize")
    source_version: int | None = Field(None, validation_alias="SourceVersion")
    targeted: int | None = Field(None, validation_alias="Targeted")
    succeeded: int | None = Field(None, validation_alias="NumberSuccess")
    failed: int | None = Field(None, validation_alias="NumberErrors")
    in_progress: int | None = Field(None, validation_alias="NumberInProgress")
    unknown: int | None = Field(None, validation_alias="NumberUnknown")
    updated: Str = Field(None, validation_alias="LastUpdateDate")


class ContentOnDistributionPoint(_Model):
    server: Str = Field(None, validation_alias="ServerNALPath")
    state: int | None = Field(None, validation_alias="State", description="Raw code; 0=installed")
    site_code: Str = Field(None, validation_alias="SiteCode")
    source_version: int | None = Field(None, validation_alias="SourceVersion")
    last_copied: Str = Field(None, validation_alias="LastCopied")
    summarized: Str = Field(None, validation_alias="SummaryDate")


class ContentDetail(BaseModel):
    content: ContentStatus
    distribution_points: list[ContentOnDistributionPoint]


class BaselineState(_Model):
    baseline_unique_id: Str = Field(None, validation_alias="BaselineID")
    baseline_name: Str = None
    collection_id: Str = Field(None, validation_alias="CollectionID")
    state: int | None = Field(
        None,
        validation_alias="ComplianceState",
        description="1=compliant, 3=not compliant, 4=error",
    )


class DeviceCompliance(BaseModel):
    resource_id: int
    baselines: list[BaselineState]


class NoncompliantRule(_Model):
    resource_id: int | None = Field(None, validation_alias="AssetID")
    device_name: Str = Field(None, validation_alias="AssetName")
    baseline: Str = Field(None, validation_alias="BLName")
    configuration_item: Str = Field(None, validation_alias="CIName")
    rule: Str = Field(None, validation_alias="RuleName")
    severity: int | None = Field(None, validation_alias="RuleSeverity")
    assignment_id: int | None = Field(None, validation_alias="AssignmentID")


class ConfigurationItem(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    description: Str = Field(None, validation_alias="LocalizedDescription")
    ci_type: int | None = Field(
        None, validation_alias="CIType_ID", description="3=OS, 4=general, 5=application"
    )
    version: int | None = Field(None, validation_alias="CIVersion")
    is_enabled: bool | None = Field(None, validation_alias="IsEnabled")
    in_use: bool | None = Field(None, validation_alias="InUse")
    modified: Str = Field(None, validation_alias="DateLastModified")


class SavedQuery(_Model):
    query_id: Str = Field(None, validation_alias="QueryID")
    name: Str = Field(None, validation_alias="Name")
    target_class: Str = Field(None, validation_alias="TargetClassName")


class SavedQueryDetail(SavedQuery):
    expression: Str = Field(None, validation_alias="Expression", description="WQL, not executed")


class InventoryMatch(BaseModel):
    resource_id: int
    device_name: str | None = None
    value: str = Field(description="The inventory value that matched")


class SerialDevice(_Model):
    resource_id: int | None = Field(None, validation_alias="ResourceID")
    device_name: Str = None
    serial: Str = Field(None, validation_alias="SerialNumber")


class ModelDevice(_Model):
    resource_id: int | None = Field(None, validation_alias="ResourceID")
    device_name: Str = None
    manufacturer: Str = Field(None, validation_alias="Manufacturer")
    model: Str = Field(None, validation_alias="Model")


class ModelCount(BaseModel):
    manufacturer: str | None
    model: str | None
    devices: int


class HardwareModelReport(BaseModel):
    models: list[ModelCount]
    devices: int = Field(description="Devices with hardware inventory that were counted")
    truncated: bool


class VersionCount(BaseModel):
    product: str | None
    version: str | None
    devices: int


class SoftwareVersionReport(BaseModel):
    versions: list[VersionCount]
    devices: int = Field(description="Devices with any matching product")
    truncated: bool


class DeviceName(BaseModel):
    resource_id: int
    device_name: str | None = None


class MissingDevices(BaseModel):
    items: list[DeviceName]
    total: int
    checked: int = Field(description="Clients with hardware inventory that were compared")
    has_more: bool


class DeploymentType(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    technology: Str = Field(None, validation_alias="Technology")
    priority: int | None = Field(None, validation_alias="PriorityInLatestApp")
    is_enabled: bool | None = Field(None, validation_alias="IsEnabled")
    is_expired: bool | None = Field(None, validation_alias="IsExpired")
    modified: Str = Field(None, validation_alias="DateLastModified")


class RelatedApplication(_Model):
    ci_id: int | None = Field(None, validation_alias="CI_ID")
    name: Str = Field(None, validation_alias="LocalizedDisplayName")
    version: Str = Field(None, validation_alias="SoftwareVersion")


class ApplicationDependencies(BaseModel):
    ci_id: int
    depends_on: list[RelatedApplication]
    required_by: list[RelatedApplication]
    supersedes: list[RelatedApplication]
    superseded_by: list[RelatedApplication]


class CollectionVariable(_Model):
    name: Str = Field(None, validation_alias="Name")
    is_masked: bool | None = Field(None, validation_alias="IsMasked")


class CollectionVariables(BaseModel):
    collection_id: str
    variables: list[CollectionVariable] = Field(description="Names only; values are not returned")


class DeviceService(_Model):
    name: Str = Field(None, validation_alias="Name")
    display_name: Str = Field(None, validation_alias="DisplayName")
    start_mode: Str = Field(None, validation_alias="StartMode")
    state: Str = Field(None, validation_alias="Status")
    account: Str = Field(None, validation_alias="StartName")


class DeviceProfile(_Model):
    sid: Str = Field(None, validation_alias="SID")
    path: Str = Field(None, validation_alias="LocalPath")
    special: bool | None = Field(None, validation_alias="Special")
    roaming: bool | None = Field(None, validation_alias="RoamingConfigured")
    health_status: int | None = Field(None, validation_alias="HealthStatus")


class DefenderStatus(_Model):
    enabled: bool | None = Field(None, validation_alias="Enabled")
    antivirus_enabled: bool | None = Field(None, validation_alias="AntivirusEnabled")
    antispyware_enabled: bool | None = Field(None, validation_alias="AntispywareEnabled")
    real_time_protection: bool | None = Field(None, validation_alias="RtpEnabled")
    behavior_monitor: bool | None = Field(None, validation_alias="BehaviorMonitorEnabled")
    signature_version: Str = Field(None, validation_alias="AntivirusSignatureVersion")
    signature_age_days: int | None = Field(None, validation_alias="AntivirusSignatureAge")
    signature_updated: Str = Field(None, validation_alias="AntivirusSignatureUpdateDateTime")
    engine_version: Str = Field(None, validation_alias="EngineVersion")
    quick_scan_age_days: int | None = Field(None, validation_alias="LastQuickScanAge")
    full_scan_age_days: int | None = Field(None, validation_alias="LastFullScanAge")


class EncryptableVolume(_Model):
    volume: Str = Field(None, validation_alias="DeviceID")
    protection_status: int | None = Field(
        None, validation_alias="ProtectionStatus", description="0=off, 1=on, 2=unknown"
    )


class UserDevice(_Model):
    resource_id: int | None = Field(None, validation_alias="ResourceID")
    name: Str = Field(None, validation_alias="Name")
    primary_users: Str = Field(None, validation_alias="PrimaryUser")


class UpdateGroupDeployment(_Model):
    deployment_id: Str = Field(None, validation_alias="AssignmentUniqueID")
    name: Str = Field(None, validation_alias="AssignmentName")
    collection_id: Str = Field(None, validation_alias="TargetCollectionID")
    deadline: Str = Field(None, validation_alias="EnforcementDeadline")
    enabled: bool | None = Field(None, validation_alias="Enabled")


class UpdateGroupDetail(BaseModel):
    group_id: int
    name: str | None = Field(None, description="Null if this account cannot see the group itself")
    deployments: list[UpdateGroupDeployment]
    updates: Page[SoftwareUpdate]


class DistributionPointDetail(DistributionPoint):
    content_items: int | None = Field(None, description="Content objects assigned to this point")
    notice: str | None = None


class MaintenanceWindow(_Model):
    collection_id: str = ""
    name: Str = Field(None, validation_alias="Name")
    description: Str = Field(None, validation_alias="Description")
    window_type: int | None = Field(
        None,
        validation_alias="ServiceWindowType",
        description="1=all deployments, 4=software updates, 5=task sequences",
    )
    enabled: bool | None = Field(None, validation_alias="IsEnabled")
    start_time: Str = Field(None, validation_alias="StartTime")
    is_gmt: bool | None = Field(None, validation_alias="IsGMT")
    duration_minutes: int | None = Field(None, validation_alias="Duration")
    recurrence_type: int | None = Field(
        None,
        validation_alias="RecurrenceType",
        description="1=none, 2=daily, 3=weekly, 4=monthly by weekday, 5=monthly by date",
    )


class MaintenanceWindows(BaseModel):
    windows: list[MaintenanceWindow]


class DeviceVariables(BaseModel):
    resource_id: int
    variables: list[CollectionVariable] = Field(description="Names only; values are not returned")
