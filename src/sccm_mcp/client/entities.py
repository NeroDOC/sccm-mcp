"""Entity catalogue: which AdminService routes and properties the read tier may touch.

VERIFICATION STATUS (see docs/DECISIONS.md): the *routes* marked ``verified=True`` appear in the
Microsoft Learn AdminService "usage" page. Property names come from the ConfigMgr SDK class
documentation; the entities not marked ``verified=False`` were additionally checked against a live
site's ``$metadata`` and real rows. If a site rejects a ``$select`` (AdminService answers with
HTTP 400 or 404), fix the name here (single source of truth). Entities with ``verified=False`` are
documentation only: unverified *tools* are gated in ``tools/`` (``verified=False``).
"""

from __future__ import annotations

from sccm_mcp.client.odata import Entity

SITE = Entity(
    "wmi/SMS_Site",
    frozenset({"SiteCode", "SiteName", "ServerName", "Version", "BuildNumber", "Type", "Status"}),
)

DEVICE = Entity(
    "wmi/SMS_R_System",
    frozenset(
        {
            "ResourceId",
            "Name",
            "ResourceDomainORWorkgroup",
            "Client",
            "Active",
            "ClientVersion",
            "OperatingSystemNameandVersion",
            "LastLogonUserName",
            "LastLogonTimestamp",
            "IPAddresses",
            "MACAddresses",
            "CreationDate",
            "ADSiteName",
            "Obsolete",
            "Decommissioned",
        }
    ),
)

COLLECTION = Entity(
    "wmi/SMS_Collection",
    frozenset(
        {
            "CollectionID",
            "Name",
            "Comment",
            "CollectionType",
            "MemberCount",
            "LimitToCollectionID",
            "IsBuiltIn",
            "FullEvaluationLastRefreshTime",
        }
    ),
)

# v1.0 route; documented: Device(<id>)/ResourceCollectionMembership?$expand=Collection&$select=Collection
V1_DEVICE = Entity(
    "v1.0/Device",
    frozenset({"Collection"}),
    expandable=frozenset({"Collection"}),
)

# --- Checked against a live site (metadata + real rows) -------------------------------------
COLLECTION_MEMBER = Entity(
    "wmi/SMS_FullCollectionMembership",
    frozenset({"CollectionID", "ResourceID", "Name", "Domain", "IsClient", "IsActive"}),
)
CLIENT_SUMMARY = Entity(
    "wmi/SMS_G_System_CH_ClientSummary",
    frozenset(
        {
            "ResourceID",
            "ClientActiveStatus",
            "LastActiveTime",
            "LastPolicyRequest",
            "LastDDR",
            "LastHardwareScan",
            "LastSoftwareScan",
            "LastStatusMessage",
        }
    ),
)
APPLICATION = Entity(
    "wmi/SMS_ApplicationLatest",
    frozenset(
        {
            "CI_ID",
            "CI_UniqueID",
            "LocalizedDisplayName",
            "SoftwareVersion",
            "IsExpired",
            "IsEnabled",
            "NumberOfDeployments",
            "NumberOfDevicesWithApp",
            "DateLastModified",
            "IsSuperseded",
        }
    ),
)
DEPLOYMENT = Entity(
    "wmi/SMS_DeploymentSummary",
    frozenset(
        {
            "DeploymentID",
            "AssignmentID",
            "SoftwareName",
            "CollectionID",
            "CollectionName",
            "FeatureType",
            "DeploymentTime",
            "NumberTargeted",
            "NumberSuccess",
            "NumberErrors",
            "NumberInProgress",
        }
    ),
)
# Single-collection view: the list properties plus the refresh state.
COLLECTION_DETAIL = Entity(
    COLLECTION.path,
    COLLECTION.fields
    | {
        "RefreshType",
        "CurrentStatus",
        "LastChangeTime",
        "LastMemberChangeTime",
        "IncrementalEvaluationLastRefreshTime",
        "FullEvaluationNextRefreshTime",
        "IncludeExcludeCollectionsCount",
        "ObjectPath",
    },
)
# Verified on two live sites: the console's "Primary User(s)" column is PrimaryUser here
# (comma-separated DOMAIN\user). SMS_UserMachineRelationship returns no rows via AdminService.
COMBINED_DEVICE = Entity(
    "wmi/SMS_CombinedDeviceResources",
    frozenset(
        {
            "ResourceID",
            "PrimaryUser",
            "Name",
            "Domain",
            "IsClient",
            "IsApproved",
            "IsBlocked",
            "LastActiveTime",
        }
    ),
)
# Verified live: SourceCollectionID is the referenced collection, DependentCollectionID the one whose
# rule/limit refers to it; RelationshipType 1 = limited to, 2 = include, 3 = exclude.
COLLECTION_DEPENDENCY = Entity(
    "wmi/SMS_CollectionDependencies",
    frozenset({"SourceCollectionID", "DependentCollectionID", "RelationshipType"}),
)


# Hardware inventory classes. Checked on a live site (rows for a real device): sizes of
# LOGICAL_DISK are MB, X86_PC_MEMORY.TotalPhysicalMemory is KB. COMPUTER_SYSTEM.TotalPhysicalMemory
# is empty on current clients, hence the separate memory class.
def _inv(cls: str, *fields: str) -> Entity:
    return Entity(f"wmi/SMS_G_System_{cls}", frozenset({"ResourceID", *fields}))


INV_SYSTEM = _inv("COMPUTER_SYSTEM", "Manufacturer", "Model", "SystemType")
INV_OS = _inv(
    "OPERATING_SYSTEM", "Caption", "Version", "BuildNumber", "InstallDate", "LastBootUpTime"
)
INV_BIOS = _inv("PC_BIOS", "SMBIOSBIOSVersion", "SerialNumber", "ReleaseDate")
INV_CPU = _inv("PROCESSOR", "Name", "NumberOfCores", "NumberOfLogicalProcessors")
INV_MEMORY = _inv("X86_PC_MEMORY", "TotalPhysicalMemory")
INV_DISK = _inv(
    "LOGICAL_DISK", "DeviceID", "DriveType", "FileSystem", "Size", "FreeSpace", "VolumeName"
)
INV_SCAN = _inv("WORKSTATION_STATUS", "LastHardwareScan")
# One row per installed product (superset of Add/Remove Programs 32+64 bit on the checked device).
INV_SOFTWARE = _inv(
    "INSTALLED_SOFTWARE", "ProductName", "ProductVersion", "Publisher", "InstallDate"
)

# Per-device deployment results, verified live on two sites. Applications (FeatureType 1) and
# software updates (FeatureType 5) live in different classes; both are keyed by AssignmentID.
DEPLOYMENT_APP_RESULT = Entity(
    "wmi/SMS_AppDeploymentAssetDetails",
    frozenset(
        {
            "AssignmentID",
            "MachineID",
            "MachineName",
            "ComplianceState",
            "EnforcementState",
            "InstalledState",
            "StatusType",
            "StartTime",
        }
    ),
)
DEPLOYMENT_UPDATE_RESULT = Entity(
    "wmi/SMS_SUMDeploymentAssetDetails",
    frozenset(
        {
            "AssignmentID",
            "ResourceID",
            "DeviceName",
            "IsCompliant",
            "StatusType",
            "StatusDescription",
            "StatusErrorCode",
            "StatusTime",
        }
    ),
)
# Always filter by MachineID: the unfiltered table is huge and the site times out.
UPDATE_COMPLIANCE = Entity(
    "wmi/SMS_UpdateComplianceStatus",
    frozenset(
        {
            "MachineID",
            "CI_ID",
            "Status",
            "ArticleID",
            "BulletinID",
            "LocalizedDisplayName",
            "LastStatusCheckTime",
        }
    ),
)

# Verified live on two sites. BootImageID, TsEnabled and Type are lazy properties (HTTP 400 when
# selected), so they are not offered.
TASK_SEQUENCE = Entity(
    "wmi/SMS_TaskSequencePackage",
    frozenset(
        {
            "PackageID",
            "Name",
            "Description",
            "Version",
            "LastRefreshTime",
            "SourceDate",
            "ReferencesCount",
        }
    ),
)
BASELINE = Entity(
    "wmi/SMS_ConfigurationBaselineInfo",
    frozenset(
        {
            "CI_ID",
            "LocalizedDisplayName",
            "CIVersion",
            "IsAssigned",
            "AssignedCount",
            "ComplianceCount",
            "NonComplianceCount",
            "FailureCount",
            "CompliantPercentage",
        }
    ),
)
BASELINE_ASSIGNMENT = Entity(
    "wmi/SMS_BaselineAssignment",
    frozenset(
        {
            "AssignmentID",
            "AssignmentName",
            "TargetCollectionID",
            "AssignedCI_UniqueID",
            "Enabled",
            "EnforcementEnabled",
        }
    ),
)

# Batch 2, all verified live on two sites (see docs/ROADMAP.md).
DEVICE_ACTIVITY = Entity(
    "wmi/SMS_CombinedDeviceResources",
    frozenset(
        {
            "ResourceID",
            "Name",
            "IsClient",
            "IsActive",
            "LastActiveTime",
            "BoundaryGroups",
            "LastLogonUser",
            "DeviceOS",
            "DeviceOSBuild",
            "ClientVersion",
            "ADLastLogonTime",
        }
    ),
)
SOFTWARE_UPDATE = Entity(
    "wmi/SMS_SoftwareUpdate",
    frozenset(
        {
            "CI_ID",
            "ArticleID",
            "BulletinID",
            "LocalizedDisplayName",
            "Severity",
            "DatePosted",
            "IsDeployed",
            "IsExpired",
            "IsSuperseded",
            "NumMissing",
            "NumPresent",
            "NumTotal",
            "NumUnknown",
        }
    ),
)
UPDATE_GROUP = Entity(
    "wmi/SMS_AuthorizationList",
    frozenset(
        {
            "CI_ID",
            "LocalizedDisplayName",
            "NumberOfUpdates",
            "IsDeployed",
            "NumCompliant",
            "NumNonCompliant",
            "NumUnknown",
            "PercentCompliant",
            "LastStatusTime",
            "DateCreated",
            "DateLastModified",
        }
    ),
)
SITE_SYSTEM_ROLE = Entity(
    "wmi/SMS_SystemResourceList",
    frozenset({"ServerName", "SiteCode", "RoleName", "SslState"}),
)
PACKAGE = Entity(
    "wmi/SMS_Package",
    frozenset(
        {
            "PackageID",
            "Name",
            "Version",
            "Manufacturer",
            "Description",
            "PackageSize",
            "LastRefreshTime",
            "SourceDate",
            "NumOfPrograms",
        }
    ),
)
SITE_SYSTEM_STATUS = Entity(
    "wmi/SMS_SiteSystemSummarizer",
    frozenset(
        {
            "SiteSystem",
            "Role",
            "Status",
            "AvailabilityState",
            "PercentFree",
            "BytesFree",
            "BytesTotal",
            "SiteCode",
            "DownSince",
        }
    ),
)
COMPONENT_STATUS = Entity(
    "wmi/SMS_ComponentSummarizer",
    frozenset(
        {
            "ComponentName",
            "MachineName",
            "State",
            "Status",
            "AvailabilityState",
            "Errors",
            "Warnings",
            "Infos",
            "LastContacted",
            "TallyInterval",
            "SiteCode",
        }
    ),
)
SUP_SYNC = Entity(
    "wmi/SMS_SUPSyncStatus",
    frozenset(
        {
            "SiteCode",
            "WSUSServerName",
            "WSUSSourceServer",
            "LastSuccessfulSyncTime",
            "LastSyncState",
            "LastSyncStateTime",
            "LastSyncErrorCode",
            "SyncCatalogVersion",
        }
    ),
)

# Administrative users. The account must hold Read on Administrative Users: otherwise the class
# answers with no rows (observed on both test sites), so this entity is unverified.
ADMIN = Entity(
    "wmi/SMS_Admin",
    frozenset(
        {
            "AdminID",
            "LogonName",
            "DisplayName",
            "IsGroup",
            "AccountType",
            "CreatedDate",
            "LastModifiedDate",
        }
    ),
    verified=False,
)

# Batch 3, verified live on the test sites (see docs/ROADMAP.md).
USER = Entity(
    "wmi/SMS_R_User",
    frozenset(
        {
            "ResourceId",
            "Name",
            "FullUserName",
            "UserName",
            "UniqueUserName",
            "Mail",
            "UserPrincipalName",
            "FullDomainName",
            "CreationDate",
        }
    ),
)
USER_DETAIL = Entity(
    USER.path,
    USER.fields | {"SID", "DistinguishedName", "UserOUName", "UserAccountControl"},
)
DEPLOYMENT_DETAIL = Entity(
    DEPLOYMENT.path,
    DEPLOYMENT.fields
    | {
        "DeploymentIntent",
        "EnforcementDeadline",
        "Enabled",
        "CreationTime",
        "ModificationTime",
        "SummarizationTime",
        "NumberUnknown",
        "NumberOther",
    },
)
SOFTWARE_UPDATE_DETAIL = Entity(
    SOFTWARE_UPDATE.path,
    SOFTWARE_UPDATE.fields
    | {
        "LocalizedDescription",
        "LocalizedInformativeURL",
        "CustomSeverity",
        "DateRevised",
        "PercentCompliant",
        "NumNotApplicable",
        "MaxExecutionTime",
        "IsContentProvisioned",
    },
)
APPLICATION_DETAIL = Entity(
    APPLICATION.path,
    APPLICATION.fields
    | {
        "Manufacturer",
        "IsSuperseding",
        "IsDeployed",
        "HasContent",
        "DateCreated",
        "CreatedBy",
        "LastModifiedBy",
        "NumberOfDeploymentTypes",
        "NumberOfDependentTS",
        "NumberOfDevicesWithFailure",
        "NumberOfUsersWithApp",
        "NumberOfUsersWithFailure",
    },
)
BASELINE_DETAIL = Entity(
    BASELINE.path,
    BASELINE.fields
    | {
        "LocalizedDescription",
        "IsEnabled",
        "InUse",
        "ActivatedCount",
        "DateCreated",
        "DateLastModified",
        "CreatedBy",
        "LastModifiedBy",
    },
)
OS_BUILD_DEVICE = Entity(
    COMBINED_DEVICE.path,
    frozenset(
        {
            "ResourceID",
            "Name",
            "DeviceOS",
            "DeviceOSBuild",
            "PrimaryUser",
            "LastActiveTime",
        }
    ),
)
MAINTENANCE_TASK = Entity(
    "wmi/SMS_SCI_SQLTask",
    frozenset(
        {
            "TaskName",
            "SiteCode",
            "Enabled",
            "DaysOfWeek",
            "DeleteOlderThan",
            "NumRefreshDays",
        }
    ),
)
CONTENT = Entity(
    "wmi/SMS_ObjectContentExtraInfo",
    frozenset(
        {
            "PackageID",
            "SoftwareName",
            "SourceSize",
            "SourceVersion",
            "Targeted",
            "NumberSuccess",
            "NumberErrors",
            "NumberInProgress",
            "NumberUnknown",
            "LastUpdateDate",
        }
    ),
)
CONTENT_DP = Entity(
    "wmi/SMS_PackageStatusDistPointsSummarizer",
    frozenset(
        {
            "PackageID",
            "ServerNALPath",
            "State",
            "SiteCode",
            "SourceVersion",
            "LastCopied",
            "SummaryDate",
        }
    ),
)
COMPLIANCE_STATE = Entity(
    "wmi/SMS_G_System_DCMDeploymentState",
    frozenset(
        {
            "ResourceID",
            "BaselineID",
            "CollectionID",
            "ComplianceState",
        }
    ),
)
BASELINE_NONCOMPLIANT = Entity(
    "wmi/SMS_DCMDeploymentNonCompliantAssetDetails",
    frozenset(
        {
            "AssetID",
            "AssetName",
            "AssignmentID",
            "BL_ID",
            "BLName",
            "CIName",
            "RuleName",
            "RuleSeverity",
        }
    ),
)
CONFIGURATION_ITEM = Entity(
    "wmi/SMS_ConfigurationItemLatest",
    frozenset(
        {
            "CI_ID",
            "CIType_ID",
            "CIVersion",
            "LocalizedDisplayName",
            "LocalizedDescription",
            "IsEnabled",
            "InUse",
            "DateLastModified",
        }
    ),
)
QUERY = Entity(
    "wmi/SMS_Query",
    frozenset(
        {
            "QueryID",
            "Name",
            "TargetClassName",
        }
    ),
)
QUERY_DETAIL = Entity(
    "wmi/SMS_Query",
    frozenset(
        {
            "QueryID",
            "Name",
            "TargetClassName",
            "Expression",
        }
    ),
)
BASELINE_NAME = Entity(
    "wmi/SMS_ConfigurationBaselineInfo",
    frozenset(
        {
            "CI_ID",
            "CI_UniqueID",
            "LocalizedDisplayName",
        }
    ),
)
CI_RELATION = Entity(
    "wmi/SMS_CIRelation",
    frozenset(
        {
            "RelationType",
            "FromCIID",
            "ToCIID",
        }
    ),
)
DEPLOYMENT_TYPE = Entity(
    "wmi/SMS_DeploymentType",
    frozenset(
        {
            "CI_ID",
            "LocalizedDisplayName",
            "Technology",
            "PriorityInLatestApp",
            "IsLatest",
            "IsEnabled",
            "IsExpired",
            "DateLastModified",
        }
    ),
)
SERVICE = Entity(
    "wmi/SMS_G_System_SERVICE",
    frozenset(
        {
            "ResourceID",
            "Name",
            "DisplayName",
            "StartMode",
            "Status",
            "StartName",
            "ServiceType",
        }
    ),
)
USER_PROFILE = Entity(
    "wmi/SMS_G_System_USER_PROFILE",
    frozenset(
        {
            "ResourceID",
            "SID",
            "LocalPath",
            "Special",
            "RoamingConfigured",
            "HealthStatus",
        }
    ),
)
DEFENDER = Entity(
    "wmi/SMS_G_System_AntimalwareHealthStatus",
    frozenset(
        {
            "ResourceID",
            "Enabled",
            "AntivirusEnabled",
            "AntispywareEnabled",
            "RtpEnabled",
            "BehaviorMonitorEnabled",
            "AntivirusSignatureVersion",
            "AntivirusSignatureAge",
            "AntivirusSignatureUpdateDateTime",
            "EngineVersion",
            "LastQuickScanAge",
            "LastFullScanAge",
        }
    ),
)
BITLOCKER = Entity(
    "wmi/SMS_G_System_ENCRYPTABLE_VOLUME",
    frozenset(
        {
            "ResourceID",
            "DeviceID",
            "ProtectionStatus",
        }
    ),
)
AUTO_DEPLOYMENT = Entity(
    "wmi/SMS_AutoDeployment",
    frozenset(
        {
            "AutoDeploymentID",
            "Name",
            "Description",
            "CollectionID",
            "AutoDeploymentEnabled",
            "LastRunTime",
            "LastErrorCode",
            "LastErrorTime",
        }
    ),
)
UPDATE_DEPLOYMENT = Entity(
    "wmi/SMS_UpdatesAssignment",
    frozenset(
        {
            "AssignmentID",
            "AssignmentName",
            "AssignmentUniqueID",
            "TargetCollectionID",
            "CreationTime",
            "StartTime",
            "EnforcementDeadline",
            "Enabled",
            "LastModificationTime",
            "LastModifiedBy",
        }
    ),
)
APP_DEPLOYMENT = Entity(
    "wmi/SMS_ApplicationAssignment",
    frozenset(
        {
            "AssignmentID",
            "AssignmentName",
            "ApplicationName",
            "AssignmentUniqueID",
            "TargetCollectionID",
            "CollectionName",
            "CreationTime",
            "StartTime",
            "EnforcementDeadline",
            "OfferTypeID",
            "Enabled",
        }
    ),
)
SECURITY_SCOPE = Entity(
    "wmi/SMS_SecuredCategory",
    frozenset(
        {
            "CategoryID",
            "CategoryName",
            "CategoryDescription",
            "NumberOfObjects",
            "NumberOfAdmins",
        }
    ),
)
ALERT = Entity(
    "wmi/SMS_Alert",
    frozenset(
        {
            "ID",
            "Name",
            "AlertState",
            "Severity",
            "DateCreated",
            "DateLastModified",
            "Enabled",
            "FeatureArea",
            "LastModifiedBy",
        }
    ),
)
FOLDER = Entity(
    "wmi/SMS_ObjectContainerNode",
    frozenset(
        {
            "ContainerNodeID",
            "Name",
            "ObjectType",
            "ObjectTypeName",
            "ParentContainerNodeID",
        }
    ),
)
CLIENT_OPERATION = Entity(
    "wmi/SMS_ClientOperationStatus",
    frozenset(
        {
            "ID",
            "CollectionID",
            "CreatedBy",
            "PrimaryActionType",
            "RequestedTime",
            "State",
            "TotalClients",
            "CompletedClients",
            "IsExpired",
            "TimeLastUpdated",
        }
    ),
)
INV_NETWORK = Entity(
    "wmi/SMS_G_System_NETWORK_ADAPTER_CONFIGURATION",
    frozenset(
        {
            "ResourceID",
            "DNSHostName",
            "IPAddress",
            "IPSubnet",
            "DefaultIPGateway",
            "MACAddress",
            "DHCPEnabled",
            "DNSDomain",
            "IPEnabled",
            "ServiceName",
        }
    ),
)
INV_CONSOLE_USAGE = Entity(
    "wmi/SMS_G_System_SYSTEM_CONSOLE_USAGE",
    frozenset(
        {
            "ResourceID",
            "TopConsoleUser",
            "TotalConsoleTime",
            "TotalConsoleUsers",
            "TimeStamp",
        }
    ),
)
INV_TPM = Entity(
    "wmi/SMS_G_System_TPM",
    frozenset(
        {
            "ResourceID",
            "IsActivated_InitialValue",
            "IsEnabled_InitialValue",
            "IsOwned_InitialValue",
            "ManufacturerVersion",
            "ManufacturerVersionInfo",
            "SpecVersion",
            "TimeStamp",
        }
    ),
)
INV_VOLUME = Entity(
    "wmi/SMS_G_System_ENCRYPTABLE_VOLUME",
    frozenset(
        {
            "ResourceID",
            "DeviceID",
            "TimeStamp",
        }
    ),
)
# Deployments of update groups. They stay readable when the group itself is hidden.
UPDATE_GROUP_ASSIGNMENT = Entity(
    "wmi/SMS_UpdateGroupAssignment",
    frozenset(
        {
            "AssignedUpdateGroup",
            "AssignmentName",
            "AssignmentUniqueID",
            "TargetCollectionID",
            "EnforcementDeadline",
            "Enabled",
        }
    ),
)
DP_CONTENT = Entity("wmi/SMS_DistributionPoint", frozenset({"PackageID", "ServerNALPath"}))
COLLECTION_SETTINGS = Entity("wmi/SMS_CollectionSettings", frozenset({"CollectionID"}))
