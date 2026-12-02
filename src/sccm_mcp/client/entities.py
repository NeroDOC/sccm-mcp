"""Entity catalogue: which AdminService routes and properties the read tier may touch.

VERIFICATION STATUS (see docs/DECISIONS.md): the *routes* marked ``verified=True`` appear in the
Microsoft Learn AdminService "usage" page. Property names come from the ConfigMgr SDK class
documentation and have NOT been checked against a live ``$metadata`` document; if a site rejects
a ``$select`` with HTTP 400, fix the name here (single source of truth). Entities with
``verified=False`` are only exposed with ``SCCM_MCP_ENABLE_UNVERIFIED=true``.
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
        }
    ),
)

# v1.0 route; documented: Device(<id>)/ResourceCollectionMembership?$expand=Collection&$select=Collection
V1_DEVICE = Entity(
    "v1.0/Device",
    frozenset({"Collection"}),
    expandable=frozenset({"Collection"}),
)

# --- UNVERIFIED (class names/properties from SDK knowledge; gated) -------------------------
COLLECTION_MEMBER = Entity(
    "wmi/SMS_FullCollectionMembership",
    frozenset(
        {"CollectionID", "ResourceID", "Name", "Domain", "IsClient", "IsActive", "ClientVersion"}
    ),
    verified=False,
)
CLIENT_SUMMARY = Entity(
    "wmi/SMS_CH_ClientSummary",
    frozenset(
        {
            "ResourceID",
            "ClientActiveStatus",
            "LastActiveTime",
            "LastPolicyRequest",
            "LastDDR",
            "LastHW",
            "LastSW",
            "LastStatusMessage",
        }
    ),
    verified=False,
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
    verified=False,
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
    verified=False,
)
USER_MACHINE_RELATION = Entity(
    "wmi/SMS_UserMachineRelationship",
    frozenset({"ResourceID", "UniqueUserName", "IsActive", "Types", "CreationTime"}),
    verified=False,
)
