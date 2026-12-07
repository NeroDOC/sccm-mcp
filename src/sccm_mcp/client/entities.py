"""Entity catalogue: which AdminService routes and properties the read tier may touch.

VERIFICATION STATUS (see docs/DECISIONS.md): the *routes* marked ``verified=True`` appear in the
Microsoft Learn AdminService "usage" page. Property names come from the ConfigMgr SDK class
documentation; the entities not marked ``verified=False`` were additionally checked against a live
site's ``$metadata`` and real rows. If a site rejects a ``$select`` (AdminService answers with
HTTP 400 or 404), fix the name here (single source of truth). Entities with ``verified=False`` are
only exposed with ``SCCM_MCP_ENABLE_UNVERIFIED=true``.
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
        }
    ),
)
DEPLOYMENT = Entity(
    "wmi/SMS_DeploymentSummary",
    frozenset(
        {
            "DeploymentID",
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
# Verified on two live sites: the console's "Primary User(s)" column is PrimaryUser here
# (comma-separated DOMAIN\user). SMS_UserMachineRelationship returns no rows via AdminService.
COMBINED_DEVICE = Entity(
    "wmi/SMS_CombinedDeviceResources", frozenset({"ResourceID", "PrimaryUser"})
)
# Verified live: SourceCollectionID is the referenced collection, DependentCollectionID the one whose
# rule/limit refers to it; RelationshipType 1 = limited to, 2 = include, 3 = exclude.
COLLECTION_DEPENDENCY = Entity(
    "wmi/SMS_CollectionDependencies",
    frozenset({"SourceCollectionID", "DependentCollectionID", "RelationshipType"}),
)
