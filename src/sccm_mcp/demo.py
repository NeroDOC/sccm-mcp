"""Demo mode (``SCCM_MCP_DEMO=true`` or ``--demo``): a fictional ConfigMgr site served in memory.

No network access and no real site are involved: the HTTP client is given a ``MockTransport`` that
answers AdminService requests from the fixtures below. It lets anyone list and try every tool
(including the two-step write flow) without a ConfigMgr installation, for example in a sandbox or
a test drive. All names are invented. Filters are applied for ``eq``, ``lt``, ``gt``,
``startswith`` and ``contains`` terms joined by ``and``, including parenthesised ``or`` groups.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote

import httpx

SITE = "DEM"
_TS = "2026-12-01T08:00:00Z"
_OLD = "2026-06-01T08:00:00Z"


def _device(
    rid: int, name: str, *, client: bool, active: bool, last: str | None, os: str, build: str
) -> dict[str, Any]:
    return {
        "ResourceId": rid,
        "ResourceID": rid,
        "Name": name,
        "ResourceDomainORWorkgroup": "CONTOSO",
        "Client": 1 if client else 0,
        "Active": 1 if active else 0,
        "IsClient": client,
        "IsActive": active,
        "ClientVersion": "5.00.9128.1000" if client else None,
        "OperatingSystemNameandVersion": os,
        "DeviceOS": os,
        "DeviceOSBuild": build,
        "LastLogonUserName": "jdoe",
        "LastLogonUser": "jdoe",
        "LastLogonTimestamp": last,
        "LastActiveTime": last,
        "ADLastLogonTime": last,
        "IPAddresses": [f"10.0.0.{rid % 250}"],
        "MACAddresses": [f"00:15:5D:00:00:{rid % 100:02X}"],
        "ADSiteName": "HQ",
        "Obsolete": 0,
        "Decommissioned": 0,
        "PrimaryUser": "contoso\\jdoe",
        "Domain": "CONTOSO",
        "IsApproved": 1,
        "IsBlocked": name == "DEMO-OLD-003",
    }


def _fixtures() -> dict[str, list[dict[str, Any]]]:
    win10, win11 = "Microsoft Windows NT Workstation 10.0", "Microsoft Windows NT Workstation 11.0"
    devices = [
        _device(
            16777001,
            "DEMO-PC-001",
            client=True,
            active=True,
            last=_TS,
            os=win11,
            build="10.0.26100.1000",
        ),
        _device(
            16777002,
            "DEMO-PC-002",
            client=True,
            active=True,
            last=_TS,
            os=win10,
            build="10.0.19045.1000",
        ),
        _device(
            16777003,
            "DEMO-OLD-003",
            client=True,
            active=False,
            last=_OLD,
            os=win10,
            build="10.0.19044.1000",
        ),
        _device(
            16777004,
            "DEMO-NOCLIENT-004",
            client=False,
            active=False,
            last=None,
            os=win10,
            build="10.0.19045.1000",
        ),
    ]
    ids = [d["ResourceID"] for d in devices]

    def per_device(make: Any) -> list[dict[str, Any]]:
        return [make(d) for d in devices if d["IsClient"]]

    return {
        "SMS_Site": [
            {
                "SiteCode": SITE,
                "SiteName": "Contoso Demo Site",
                "ServerName": "cm01.demo.example.com",
                "Version": "5.00.9128.1000",
                "BuildNumber": 9128,
                "Type": 2,
                "Status": 1,
            }
        ],
        "SMS_R_System": devices,
        "SMS_CombinedDeviceResources": devices,
        "SMS_Collection": [
            {
                "CollectionID": "SMS00001",
                "Name": "All Systems",
                "Comment": "Built-in",
                "CollectionType": 2,
                "MemberCount": 4,
                "LimitToCollectionID": None,
                "IsBuiltIn": True,
                "FullEvaluationLastRefreshTime": _TS,
            },
            {
                "CollectionID": "DEM00010",
                "Name": "Demo - Pilot",
                "Comment": "Two test PCs",
                "CollectionType": 2,
                "RefreshType": 2,
                "RefreshSchedule": [
                    {
                        "@odata.type": "#AdminService.SMS_ST_RecurInterval",
                        "DaySpan": 1,
                        "HourSpan": 0,
                        "MinuteSpan": 0,
                        "IsGMT": False,
                        "StartTime": _TS,
                    }
                ],
                "MemberCount": 2,
                "LimitToCollectionID": "SMS00001",
                "IsBuiltIn": False,
                "FullEvaluationLastRefreshTime": _TS,
            },
            {
                "CollectionID": "DEM00011",
                "Name": "Demo - Office",
                "Comment": "",
                "CollectionType": 2,
                "MemberCount": 0,
                "LimitToCollectionID": "SMS00001",
                "IsBuiltIn": False,
                "FullEvaluationLastRefreshTime": _TS,
            },
            {
                "CollectionID": "DEM00012",
                "Name": "Demo - Staff",
                "Comment": "Users",
                "CollectionType": 1,
                "MemberCount": 1,
                "LimitToCollectionID": "SMS00002",
                "IsBuiltIn": False,
                "FullEvaluationLastRefreshTime": _TS,
                "RefreshType": 4,
                "CurrentStatus": 1,
            },
        ],
        "SMS_FullCollectionMembership": [
            {"CollectionID": "DEM00012", "ResourceID": 2063000001, "Name": "contoso\\jdoe"},
            {
                "CollectionID": "DEM00010",
                "ResourceID": 16777001,
                "Name": "DEMO-PC-001",
                "Domain": "CONTOSO",
                "IsActive": True,
                "IsClient": True,
            },
            {
                "CollectionID": "DEM00010",
                "ResourceID": 16777002,
                "Name": "DEMO-PC-002",
                "Domain": "CONTOSO",
                "IsActive": True,
                "IsClient": True,
            },
        ],
        "SMS_CollectionDependencies": [
            {
                "SourceCollectionID": "SMS00001",
                "DependentCollectionID": "DEM00010",
                "RelationshipType": 1,
            }
        ],
        "SMS_G_System_CH_ClientSummary": per_device(
            lambda d: {
                "ResourceID": d["ResourceID"],
                "ClientActiveStatus": 1 if d["IsActive"] else 0,
                "LastActiveTime": d["LastActiveTime"],
                "LastDDR": _TS,
                "LastHardwareScan": _TS,
                "LastSoftwareScan": _TS,
                "LastPolicyRequest": _TS,
                "LastStatusMessage": _TS,
            }
        ),
        "SMS_G_System_COMPUTER_SYSTEM": [
            {
                "ResourceID": i,
                "Manufacturer": "Contoso Devices",
                "Model": "Laptop 14",
                "SystemType": "x64-based PC",
            }
            for i in ids
        ],
        "SMS_G_System_OPERATING_SYSTEM": [
            {
                "ResourceID": i,
                "Caption": "Microsoft Windows 11 Pro",
                "Version": "10.0.26100",
                "BuildNumber": "26100",
                "InstallDate": _OLD,
                "LastBootUpTime": _TS,
            }
            for i in ids
        ],
        "SMS_G_System_PC_BIOS": [
            {
                "ResourceID": i,
                "SMBIOSBIOSVersion": "1.2.3",
                "SerialNumber": f"DEMO-SN-{i}",
                "ReleaseDate": _OLD,
            }
            for i in ids
        ],
        "SMS_G_System_PROCESSOR": [
            {
                "ResourceID": i,
                "Name": "Contoso Core i7",
                "NumberOfCores": 8,
                "NumberOfLogicalProcessors": 16,
            }
            for i in ids
        ],
        "SMS_G_System_X86_PC_MEMORY": [
            {"ResourceID": i, "TotalPhysicalMemory": 16777216} for i in ids
        ],
        "SMS_G_System_LOGICAL_DISK": [
            {
                "ResourceID": i,
                "DeviceID": "C:",
                "DriveType": 3,
                "FileSystem": "NTFS",
                "VolumeName": "OS",
                "Size": 476940,
                "FreeSpace": 8000 if i == 16777002 else 250000,
            }
            for i in ids
        ],
        "SMS_G_System_WORKSTATION_STATUS": [
            {"ResourceID": i, "LastHardwareScan": _TS} for i in ids
        ],
        "SMS_G_System_INSTALLED_SOFTWARE": [
            {
                "ResourceID": i,
                "ProductName": p,
                "ProductVersion": v,
                "Publisher": pub,
                "InstallDate": _OLD,
            }
            for i in ids
            for p, v, pub in (
                ("Contoso Office", "16.0.1", "Contoso"),
                ("Demo Browser", "120.0", "Example Corp"),
            )
        ],
        "SMS_G_System_NETWORK_ADAPTER_CONFIGURATION": [
            {
                "ResourceID": i,
                "DNSHostName": f"demo-{i}",
                "IPAddress": f"10.0.0.{i % 250}",
                "IPSubnet": "255.255.255.0",
                "DefaultIPGateway": "10.0.0.1",
                "MACAddress": f"00:15:5D:00:00:{i % 100:02X}",
                "DHCPEnabled": True,
                "DNSDomain": "demo.example.com",
                "IPEnabled": True,
                "ServiceName": "NIC",
            }
            for i in ids
        ],
        "SMS_G_System_SYSTEM_CONSOLE_USAGE": [
            {
                "ResourceID": i,
                "TopConsoleUser": "contoso\\jdoe",
                "TotalConsoleTime": 4200,
                "TotalConsoleUsers": 1,
                "TimeStamp": _TS,
            }
            for i in ids
        ],
        "SMS_G_System_TPM": [
            {
                "ResourceID": i,
                "IsActivated_InitialValue": True,
                "IsEnabled_InitialValue": True,
                "IsOwned_InitialValue": True,
                "ManufacturerVersion": "7.2",
                "ManufacturerVersionInfo": "Contoso TPM",
                "SpecVersion": "2.0",
                "TimeStamp": _TS,
            }
            for i in ids
            if i != 16777002  # one device without a TPM
        ],
        "SMS_G_System_ENCRYPTABLE_VOLUME": [
            {
                "ResourceID": i,
                "DeviceID": "\\\\?\\Volume{demo}",
                "ProtectionStatus": int(i != 16777002),
                "TimeStamp": _TS,
            }
            for i in ids
        ],
        "SMS_UpdateComplianceStatus": [
            {
                "MachineID": i,
                "CI_ID": 9000 + n,
                "Status": 2 if n == 0 else 3,
                "ArticleID": f"50{n}0001",
                "BulletinID": "",
                "LocalizedDisplayName": f"2026-11 Cumulative Update (KB50{n}0001)",
                "LastStatusCheckTime": _TS,
            }
            for i in ids
            for n in range(3)
        ],
        "SMS_SoftwareUpdate": [
            {
                "CI_ID": 9000 + n,
                "ArticleID": f"50{n}0001",
                "BulletinID": "",
                "LocalizedDisplayName": f"2026-11 Cumulative Update (KB50{n}0001)",
                "Severity": 8,
                "DatePosted": _TS,
                "IsDeployed": n > 0,
                "IsExpired": False,
                "IsSuperseded": False,
                "LocalizedDescription": "Demo update",
                "LocalizedInformativeURL": f"https://support.example.com/kb/50{n}0001",
                "PercentCompliant": 50.0 + n,
                "NumMissing": 3 - n,
                "NumPresent": 10 + n,
                "NumTotal": 20,
                "NumUnknown": 1,
            }
            for n in range(3)
        ],
        "SMS_AuthorizationList": [
            {
                "CI_ID": 7001,
                "LocalizedDisplayName": "Demo SUG 2026-11",
                "NumberOfUpdates": 3,
                "IsDeployed": True,
                "NumCompliant": 9,
                "NumNonCompliant": 1,
                "NumUnknown": 0,
                "PercentCompliant": 90.0,
                "LastStatusTime": _TS,
                "DateCreated": _OLD,
                "DateLastModified": _TS,
            }
        ],
        "SMS_UpdateGroupAssignment": [
            {
                "AssignedUpdateGroup": 7001,
                "AssignmentName": "Demo SUG 2026-11 deployment",
                "AssignmentUniqueID": "{11111111-2222-3333-4444-555555555555}",
                "TargetCollectionID": "DEM00010",
                "EnforcementDeadline": _TS,
                "Enabled": True,
            }
        ],
        "SMS_DistributionPoint": [
            {
                "PackageID": "DEM00002",
                "ServerNALPath": '["Display=\\\\DP01.DEMO.EXAMPLE.COM\\"]MSWNET:',
            }
        ],
        "SMS_MachineSettings": [
            {
                "ResourceID": 16777001,
                "MachineVariables": [{"Name": "DemoRole", "Value": "x", "IsMasked": True}],
            }
        ],
        "SMS_UpdatesAssignment": [
            {
                "AssignmentID": 5001,
                "AssignmentName": "Demo SUG 2026-11 deployment",
                "AssignmentUniqueID": "{11111111-2222-3333-4444-555555555555}",
                "TargetCollectionID": "DEM00010",
                "CreationTime": _OLD,
                "StartTime": _OLD,
                "EnforcementDeadline": _TS,
                "Enabled": True,
                "LastModificationTime": _TS,
                "LastModifiedBy": "contoso\\admin",
            }
        ],
        "SMS_AutoDeployment": [
            {
                "AutoDeploymentID": 1,
                "Name": "Demo monthly updates ADR",
                "Description": "Patch Tuesday",
                "CollectionID": "DEM00010",
                "AutoDeploymentEnabled": True,
                "LastRunTime": _TS,
                "LastErrorCode": 0,
                "LastErrorTime": None,
            }
        ],
        "SMS_SUPSyncStatus": [
            {
                "SiteCode": SITE,
                "WSUSServerName": "wsus01.demo.example.com",
                "WSUSSourceServer": "Microsoft Update",
                "LastSuccessfulSyncTime": _TS,
                "LastSyncState": 6702,
                "LastSyncStateTime": _TS,
                "LastSyncErrorCode": 0,
                "SyncCatalogVersion": 3227,
            }
        ],
        "SMS_ApplicationLatest": [
            {
                "CI_ID": 100,
                "CI_UniqueID": "ScopeId_DEMO/Application_1",
                "LocalizedDisplayName": "Contoso Office",
                "SoftwareVersion": "16.0.1",
                "IsExpired": False,
                "IsEnabled": True,
                "NumberOfDeployments": 1,
                "NumberOfDevicesWithApp": 2,
                "IsSuperseded": False,
                "Manufacturer": "Contoso",
                "DateLastModified": _TS,
            },
            {
                "CI_ID": 101,
                "CI_UniqueID": "ScopeId_DEMO/Application_2",
                "LocalizedDisplayName": "Contoso Legacy Tool",
                "SoftwareVersion": "1.0",
                "IsExpired": False,
                "IsEnabled": True,
                "NumberOfDeployments": 0,
                "NumberOfDevicesWithApp": 0,
                "IsSuperseded": True,
                "DateLastModified": _OLD,
            },
        ],
        "SMS_ApplicationAssignment": [
            {
                "AssignmentID": 5002,
                "AssignmentName": "Contoso Office - Demo - Pilot",
                "ApplicationName": "Contoso Office",
                "AssignmentUniqueID": "{AAAAAAAA-2222-3333-4444-555555555555}",
                "TargetCollectionID": "DEM00010",
                "CollectionName": "Demo - Pilot",
                "CreationTime": _OLD,
                "StartTime": _OLD,
                "EnforcementDeadline": (datetime.now(UTC) + timedelta(days=7)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "OfferTypeID": 0,
                "Enabled": True,
            }
        ],
        "SMS_DeploymentSummary": [
            {
                "DeploymentID": "{AAAAAAAA-2222-3333-4444-555555555555}",
                "AssignmentID": 5002,
                "SoftwareName": "Contoso Office",
                "CollectionID": "DEM00010",
                "CollectionName": "Demo - Pilot",
                "FeatureType": 1,
                "DeploymentTime": _OLD,
                "NumberTargeted": 2,
                "NumberSuccess": 1,
                "NumberErrors": 1,
                "NumberInProgress": 0,
            },
            {
                "DeploymentID": "{11111111-2222-3333-4444-555555555555}",
                "AssignmentID": 5001,
                "SoftwareName": "Demo SUG 2026-11",
                "CollectionID": "DEM00010",
                "CollectionName": "Demo - Pilot",
                "FeatureType": 5,
                "DeploymentTime": _OLD,
                "NumberTargeted": 2,
                "NumberSuccess": 2,
                "NumberErrors": 0,
                "NumberInProgress": 0,
            },
        ],
        "SMS_AppDeploymentAssetDetails": [
            {
                "AssignmentID": 5002,
                "MachineID": 16777001,
                "MachineName": "DEMO-PC-001",
                "ComplianceState": 1,
                "EnforcementState": 1000,
                "InstalledState": 3,
                "StatusType": 1,
                "StartTime": _OLD,
            },
            {
                "AssignmentID": 5002,
                "MachineID": 16777002,
                "MachineName": "DEMO-PC-002",
                "ComplianceState": 2,
                "EnforcementState": 2000,
                "InstalledState": 3,
                "StatusType": 5,
                "StartTime": _OLD,
            },
        ],
        "SMS_SUMDeploymentAssetDetails": [
            {
                "AssignmentID": 5001,
                "ResourceID": 16777001,
                "DeviceName": "DEMO-PC-001",
                "IsCompliant": 1,
                "StatusDescription": "Compliant",
                "StatusErrorCode": 0,
                "StatusTime": _TS,
                "StatusType": 1,
            },
            {
                "AssignmentID": 5001,
                "ResourceID": 16777002,
                "DeviceName": "DEMO-PC-002",
                "IsCompliant": 1,
                "StatusDescription": "Compliant",
                "StatusErrorCode": 0,
                "StatusTime": _TS,
                "StatusType": 1,
            },
        ],
        "SMS_TaskSequencePackage": [
            {
                "PackageID": "DEM00001",
                "Name": "Demo - Windows 11 OSD",
                "Description": "Bare metal",
                "Version": "1",
                "LastRefreshTime": _TS,
                "SourceDate": _TS,
                "ReferencesCount": 1,
            }
        ],
        "SMS_Package": [
            {
                "PackageID": "DEM00002",
                "Name": "Demo - Tools",
                "Version": "1.0",
                "Manufacturer": "Contoso",
                "Description": "Admin tools",
                "PackageSize": 2048,
                "LastRefreshTime": _TS,
                "SourceDate": _TS,
                "NumOfPrograms": 1,
            }
        ],
        "SMS_SCI_SQLTask": [
            {
                "TaskName": "Backup SMS Site Server",
                "SiteCode": SITE,
                "Enabled": False,
                "DaysOfWeek": 127,
                "DeleteOlderThan": 0,
                "NumRefreshDays": 0,
            }
        ],
        "SMS_ObjectContentExtraInfo": [
            {
                "PackageID": "DEM00100",
                "SoftwareName": "Contoso Office",
                "SourceSize": 2048,
                "SourceVersion": 1,
                "Targeted": 2,
                "NumberSuccess": 1,
                "NumberErrors": 1,
                "NumberInProgress": 0,
                "NumberUnknown": 0,
                "LastUpdateDate": _TS,
            },
            {
                "PackageID": "DEM00101",
                "SoftwareName": "Contoso Legacy Tool",
                "SourceSize": 10,
                "SourceVersion": 1,
                "Targeted": 1,
                "NumberSuccess": 1,
                "NumberErrors": 0,
                "NumberInProgress": 0,
                "NumberUnknown": 0,
                "LastUpdateDate": _OLD,
            },
        ],
        "SMS_PackageStatusDistPointsSummarizer": [
            {
                "PackageID": "DEM00100",
                "ServerNALPath": f'["Display=\\\\{server}\\"]MSWNET:["SMS_SITE={SITE}"]\\\\{server}\\',
                "State": state,
                "SiteCode": SITE,
                "SourceVersion": 1,
                "LastCopied": _TS,
                "SummaryDate": _TS,
            }
            for server, state in (("dp01.demo.local", 0), ("dp02.demo.local", 3))
        ],
        "SMS_G_System_DCMDeploymentState": [
            {
                "ResourceID": rid,
                "BaselineID": "ScopeId_DEMO/Baseline_1",
                "CollectionID": "DEM00010",
                "ComplianceState": state,
            }
            for rid, state in ((16777001, 1), (16777002, 3))
        ],
        "SMS_DCMDeploymentNonCompliantAssetDetails": [
            {
                "AssetID": 16777002,
                "AssetName": "DEMO-PC-002",
                "AssignmentID": 6001,
                "BL_ID": 8001,
                "BLName": "Demo - Disk encryption",
                "CIName": "Demo - BitLocker",
                "RuleName": "Drive C is encrypted",
                "RuleSeverity": 3,
            }
        ],
        "SMS_ConfigurationItemLatest": [
            {
                "CI_ID": ci_id,
                "CIType_ID": kind,
                "CIVersion": 1,
                "LocalizedDisplayName": name,
                "LocalizedDescription": "",
                "IsEnabled": True,
                "InUse": True,
                "DateLastModified": _TS,
            }
            for ci_id, kind, name in (
                (8101, 3, "Demo - BitLocker"),
                (8001, 2, "Demo - Disk encryption"),
            )
        ],
        "SMS_CIRelation": [
            {"RelationType": kind, "FromCIID": a, "ToCIID": b}
            for kind, a, b in (
                (9, 100, 200),
                (9, 101, 201),
                (10, 200, 201),
                (15, 100, 101),
                (1, 7001, 9000),
                (1, 7001, 9001),
            )
        ],
        "SMS_DeploymentType": [
            {
                "CI_ID": ci_id,
                "LocalizedDisplayName": name,
                "Technology": "MSI",
                "PriorityInLatestApp": 1,
                "IsLatest": True,
                "IsEnabled": True,
                "IsExpired": False,
                "DateLastModified": _TS,
            }
            for ci_id, name in ((200, "Contoso Office - MSI"), (201, "Legacy Tool - MSI"))
        ],
        "SMS_CollectionSettings": [
            {
                "CollectionID": "DEM00010",
                "CollectionVariables": [
                    {"Name": "DemoChannel", "Value": "pilot", "IsMasked": False},
                    {"Name": "DemoJoinPwd", "Value": "not-returned", "IsMasked": True},
                ],
                "ServiceWindows": [
                    {
                        "Name": "Demo - Nightly",
                        "ServiceWindowType": 1,
                        "IsEnabled": True,
                        "StartTime": _TS,
                        "Duration": 120,
                        "RecurrenceType": 2,
                    }
                ],
            }
        ],
        "SMS_G_System_SERVICE": [
            {
                "ResourceID": i,
                "Name": "Spooler",
                "DisplayName": "Print Spooler",
                "StartMode": "Auto",
                "Status": "OK",
                "StartName": "LocalSystem",
                "ServiceType": "Own Process",
            }
            for i in ids
        ],
        "SMS_G_System_USER_PROFILE": [
            {
                "ResourceID": i,
                "SID": "S-1-5-21-1-2-3-1001",
                "LocalPath": "C:\\Users\\jdoe",
                "Special": False,
                "RoamingConfigured": False,
                "HealthStatus": 0,
            }
            for i in ids
        ],
        "SMS_G_System_AntimalwareHealthStatus": [
            {
                "ResourceID": i,
                "Enabled": True,
                "AntivirusEnabled": True,
                "AntispywareEnabled": True,
                "RtpEnabled": i != 16777002,
                "BehaviorMonitorEnabled": True,
                "AntivirusSignatureVersion": "1.400.0.0",
                "AntivirusSignatureAge": 1,
                "AntivirusSignatureUpdateDateTime": _TS,
                "EngineVersion": "1.1.0",
                "LastQuickScanAge": 2,
                "LastFullScanAge": 30,
            }
            for i in ids
        ],
        "SMS_Query": [
            {
                "QueryID": "DEM00001",
                "Name": "All demo systems",
                "TargetClassName": "SMS_R_System",
                "Expression": "select * from SMS_R_System",
            }
        ],
        "SMS_ConfigurationBaselineInfo": [
            {
                "CI_ID": 8001,
                "CI_UniqueID": "ScopeId_DEMO/Baseline_1",
                "LocalizedDisplayName": "Demo - Disk encryption",
                "CIVersion": 2,
                "IsAssigned": True,
                "AssignedCount": 4,
                "ComplianceCount": 3,
                "NonComplianceCount": 1,
                "FailureCount": 0,
                "CompliantPercentage": 75.0,
                "LocalizedDescription": "Demo baseline",
            }
        ],
        "SMS_BaselineAssignment": [
            {
                "AssignmentID": 6001,
                "AssignmentName": "Demo - Disk encryption",
                "TargetCollectionID": "DEM00010",
                "AssignedCI_UniqueID": "ScopeId_DEMO/Baseline_1",
                "Enabled": True,
                "EnforcementEnabled": False,
            }
        ],
        "SMS_SystemResourceList": [
            {
                "RoleName": "SMS Distribution Point",
                "ServerName": "DP01.DEMO.EXAMPLE.COM",
                "SiteCode": SITE,
                "SslState": 0,
            }
        ],
        "SMS_SiteSystemSummarizer": [
            {
                "SiteSystem": '["Display=\\\\CM01.DEMO.EXAMPLE.COM\\"]MSWNET:["SMS_SITE=DEM"]\\\\CM01.DEMO.EXAMPLE.COM\\',
                "Role": "SMS Site Server",
                "Status": 0,
                "AvailabilityState": 0,
                "PercentFree": 41,
                "BytesFree": 50000000,
                "BytesTotal": 120000000,
                "SiteCode": SITE,
                "DownSince": None,
            }
        ],
        "SMS_ComponentSummarizer": [
            {
                "TallyInterval": "0001128000100008",
                "ComponentName": "SMS_AD_SYSTEM_DISCOVERY_AGENT",
                "MachineName": "CM01.DEMO.EXAMPLE.COM",
                "State": 1,
                "Status": 0,
                "AvailabilityState": 0,
                "Errors": 0,
                "Warnings": 3,
                "Infos": 10,
                "LastContacted": _TS,
                "SiteCode": SITE,
            }
        ],
        "SMS_Alert": [
            {
                "ID": 1,
                "Name": "$DatabaseFreeSpaceWarningName",
                "AlertState": 5,
                "Severity": 2,
                "DateCreated": _OLD,
                "DateLastModified": _OLD,
                "Enabled": True,
                "FeatureArea": 9,
                "LastModifiedBy": "SYSTEM",
            }
        ],
        "SMS_SecuredCategory": [
            {
                "CategoryID": "DEM00003",
                "CategoryName": "Default",
                "CategoryDescription": "Default scope",
                "NumberOfObjects": 79,
                "NumberOfAdmins": 2,
            }
        ],
        "SMS_ObjectContainerNode": [
            {
                "ContainerNodeID": 1,
                "Name": "Demo folder",
                "ObjectType": 5000,
                "ObjectTypeName": "SMS_Collection_Device",
                "ParentContainerNodeID": 0,
            }
        ],
        "SMS_ClientOperationStatus": [
            {
                "ID": 9,
                "CollectionID": "DEM00010",
                "CreatedBy": "contoso\\admin",
                "PrimaryActionType": 22,
                "RequestedTime": _TS,
                "State": 1,
                "TotalClients": 2,
                "CompletedClients": 2,
                "IsExpired": False,
                "TimeLastUpdated": _TS,
            }
        ],
        "SMS_R_User": [
            {
                "ResourceId": 2063000001,
                "SID": "S-1-5-21-1-2-3-1001",
                "DistinguishedName": "CN=John Doe,OU=Staff,DC=contoso,DC=example,DC=com",
                "UserOUName": ["CONTOSO.EXAMPLE.COM/STAFF"],
                "UserAccountControl": 512,
                "Name": "contoso\\jdoe (John Doe)",
                "FullUserName": "John Doe",
                "UserName": "jdoe",
                "UniqueUserName": "contoso\\jdoe",
                "Mail": "jdoe@example.com",
                "UserPrincipalName": "jdoe@contoso.example.com",
                "FullDomainName": "CONTOSO.EXAMPLE.COM",
                "CreationDate": _OLD,
            }
        ],
        "SMS_Admin": [
            {
                "AdminID": 5,
                "LogonName": "DEMO\\analyst",
                "DisplayName": "Demo Analyst",
                "IsGroup": False,
                "AccountType": 0,
                "CreatedDate": _OLD,
                "LastModifiedDate": _TS,
            }
        ],
    }


class DemoSite:
    """In-memory site: answers reads and applies the few writes the tools perform."""

    def __init__(self) -> None:
        self.data = _fixtures()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path).split("/AdminService/", 1)[-1].strip("/")
        if request.method == "GET":
            return self._get(path, dict(request.url.params))
        body = json.loads(request.content) if request.content else {}
        return self._write(request.method, path, body)

    # --- reads ---
    def _get(self, path: str, params: dict[str, str]) -> httpx.Response:
        if m := re.fullmatch(r"v1\.0/Device\((\d+)\)/ResourceCollectionMembership", path):
            rid = int(m.group(1))
            rows = [
                {"Collection": {"SiteID": c["CollectionID"], "CollectionName": c["Name"]}}
                for c in self.data["SMS_Collection"]
                if any(
                    r["CollectionID"] == c["CollectionID"] and r["ResourceID"] == rid
                    for r in self.data["SMS_FullCollectionMembership"]
                )
            ]
            return _json({"value": rows})
        if m := re.fullmatch(r"wmi/SMS_Collection\('(\w+)'\)/CollectionRules", path):
            cid = m.group(1)
            rules = [
                {
                    "@odata.type": "#AdminService.SMS_CollectionRuleDirect",
                    "ResourceID": r["ResourceID"],
                    "RuleName": r["Name"],
                }
                for r in self.data["SMS_FullCollectionMembership"]
                if r["CollectionID"] == cid
            ]
            return _json({"value": [{"CollectionRules": rules}]})
        if m := re.fullmatch(
            r"wmi/SMS_Admin\((\d+)\)/(RoleNames|CategoryNames|CollectionNames)", path
        ):
            values = {
                "RoleNames": ["Read-only Analyst"],
                "CategoryNames": ["Default"],
                "CollectionNames": ["All Systems"],
            }
            return _json({"value": values[m.group(2)]})
        if m := re.fullmatch(r"wmi/SMS_Collection\('(\w+)'\)", path):
            rows = [c for c in self.data["SMS_Collection"] if c["CollectionID"] == m.group(1)]
            return _json({"value": copy.deepcopy(rows)}) if rows else _json({}, 404)
        if m := re.fullmatch(r"wmi/SMS_CollectionSettings\('(\w+)'\)", path):
            rows = [
                r for r in self.data["SMS_CollectionSettings"] if r["CollectionID"] == m.group(1)
            ]
            return _json({"value": copy.deepcopy(rows)}) if rows else _json({}, 404)
        if m := re.fullmatch(r"wmi/(\w+)\((\d+)\)", path):
            rows = [
                r
                for r in self.data.get(m.group(1), [])
                if str(r.get("ResourceId", r.get("ResourceID"))) == m.group(2)
            ]
            return _json(rows[0]) if rows else _json({}, 404)
        if m := re.fullmatch(r"wmi/(\w+)", path):
            if m.group(1) not in self.data:
                return _json({}, 404)
            rows = [r for r in self.data[m.group(1)] if _matches(r, params.get("$filter", ""))]
            skip, top = int(params.get("$skip", 0)), int(params.get("$top", len(rows) or 1))
            return _json({"value": copy.deepcopy(rows[skip : skip + top])})
        return _json({}, 404)

    # --- writes (in memory) ---
    def _write(self, method: str, path: str, body: dict[str, Any]) -> httpx.Response:
        members = self.data["SMS_FullCollectionMembership"]
        if m := re.fullmatch(
            r"wmi/SMS_Collection\('(\w+)'\)/AdminService\.(AddMembershipRule|DeleteMembershipRule)",
            path,
        ):
            cid, action = m.group(1), m.group(2)
            rid = body.get("collectionRule", {}).get("ResourceID")
            dev = next((d for d in self.data["SMS_R_System"] if d["ResourceID"] == rid), None)
            if dev is None:
                return _json({}, 404)
            members[:] = [
                r for r in members if not (r["CollectionID"] == cid and r["ResourceID"] == rid)
            ]
            if action == "AddMembershipRule":
                members.append(
                    {
                        "CollectionID": cid,
                        "ResourceID": rid,
                        "Name": dev["Name"],
                        "Domain": "CONTOSO",
                        "IsActive": dev["IsActive"],
                        "IsClient": dev["IsClient"],
                    }
                )
            self._count(cid)
            return _json({})
        if re.fullmatch(r"wmi/SMS_Collection\('\w+'\)/AdminService\.RequestRefresh", path):
            return _json({})
        if method == "POST" and path == "wmi/SMS_Collection":
            cid = f"DEM{0x20 + len(self.data['SMS_Collection']):05X}"
            self.data["SMS_Collection"].append(
                {
                    "CollectionID": cid,
                    "Name": body.get("Name"),
                    "Comment": body.get("Comment", ""),
                    "CollectionType": 2,
                    "MemberCount": 0,
                    "LimitToCollectionID": body.get("LimitToCollectionID"),
                    "IsBuiltIn": False,
                    "FullEvaluationLastRefreshTime": _TS,
                }
            )
            return _json({"CollectionID": cid})
        if method == "DELETE" and (m := re.fullmatch(r"wmi/SMS_R_System\((\d+)\)", path)):
            rid = int(m.group(1))
            for name in ("SMS_R_System", "SMS_CombinedDeviceResources"):
                self.data[name][:] = [r for r in self.data[name] if r["ResourceID"] != rid]
            members[:] = [r for r in members if r["ResourceID"] != rid]
            return httpx.Response(204)
        return _json({}, 404)

    def _count(self, cid: str) -> None:
        for c in self.data["SMS_Collection"]:
            if c["CollectionID"] == cid:
                c["MemberCount"] = sum(
                    1 for r in self.data["SMS_FullCollectionMembership"] if r["CollectionID"] == cid
                )


def _json(payload: Any, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload)


_TERM = re.compile(r"(\w+) (eq|lt|gt) (.+)")
_FUNC = re.compile(r"(startswith|contains)\((\w+),'([^']*)'\) eq true")


def _literal(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith("'"):
        return raw[1:-1].replace("''", "'").replace("\\\\", "\\")
    if raw in ("true", "false"):
        return raw == "true"
    try:
        return int(raw)
    except ValueError:
        return raw  # an ISO timestamp compares as text


def _matches(row: dict[str, Any], flt: str) -> bool:
    if not flt:
        return True
    # Terms joined by "and"; a term may be a parenthesised "or" group.
    return all(
        any(_holds(row, alt) for alt in term.strip().strip("()").split(" or "))
        for term in flt.split(" and ")
    )


def _holds(row: dict[str, Any], term: str) -> bool:
    term = term.strip().strip("()")
    if f := _FUNC.fullmatch(term):
        value = str(row.get(f.group(2)) or "").lower()
        needle = f.group(3).replace("\\\\", "\\").lower()
        if not (value.startswith(needle) if f.group(1) == "startswith" else needle in value):
            return False
    elif t := _TERM.fullmatch(term):
        field, op, want = t.group(1), t.group(2), _literal(t.group(3))
        have = row.get(field)
        if have is None and op != "eq":
            return False
        if isinstance(have, bool) or isinstance(want, bool):
            if bool(have) != bool(want):
                return False
        elif op == "eq":
            if str(have).lower() != str(want).lower():
                return False
        elif (
            op == "lt" and not str(have) < str(want)
            if isinstance(want, str)
            else op == "lt" and not have < want
        ) or (
            op == "gt" and not str(have) > str(want)
            if isinstance(want, str)
            else op == "gt" and not have > want
        ):
            return False
    return True


_SITE = DemoSite()


def reset() -> None:
    """Fresh data (tests)."""
    global _SITE
    _SITE = DemoSite()


def transport() -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: _SITE.handler(request))
