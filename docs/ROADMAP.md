# Tool catalogue and roadmap

How to read this file. **Have** = shipped and verified on two live sites (a read-only analyst-level
account). **Have, unverified** = shipped but hidden behind `SCCM_MCP_ENABLE_UNVERIFIED`.
**Not available to the maintainer** = could not be built or verified with the maintainer's rights or
the AdminService of the test sites; the reason is given so that someone with other rights or a
different site can contribute it. **Candidate** = not built yet, no known blocker.

A recurring pitfall: ConfigMgr hides objects outside the account's security scopes and answers with
an empty list instead of an error. An empty result can therefore mean "none" or "not visible to
this account" (see `get_my_permissions`).

## Have (49 tools: 44 read, 4 write, 1 destructive)

### Read
| Category | Tools |
|---|---|
| Sites and server | `list_sites`, `get_site_info`, `get_update_sync_status`, `list_site_systems`, `list_component_status`, `list_distribution_points`, `list_alerts` |
| Devices | `get_device`, `search_devices`, `get_device_collections`, `get_client_status`, `get_primary_users`, `get_device_hardware`, `get_device_software`, `get_device_network`, `get_device_console_usage`, `get_device_security`, `get_device_update_compliance` |
| Fleet | `get_fleet_summary`, `find_devices_with_software`, `find_devices_by_mac`, `list_devices_low_disk`, `list_stale_devices` |
| Users | `list_users` |
| Collections | `list_collections`, `get_collection_members`, `get_collection_rules`, `list_folders` |
| Applications and packages | `list_applications`, `list_application_deployments`, `list_packages`, `list_task_sequences` |
| Deployments | `list_deployments`, `get_deployment_results` |
| Software updates | `list_software_updates`, `list_update_groups`, `list_update_deployments`, `list_auto_deployment_rules` |
| Compliance | `list_configuration_baselines`, `list_baseline_assignments` |
| Administration | `list_security_scopes`, `list_client_operations` (history of console client operations with the raw `action_type` code) |
| Have, unverified | `get_my_permissions`, `list_administrators` |

### Write
`add_collection_members`, `remove_collection_members`, `refresh_collection`, and
`create_collection` (unverified: the test account has no Create right).

### Destructive
`delete_devices`.

## Not available to the maintainer (contributions welcome)

| Wanted tool | Blocker observed |
|---|---|
| Administrators, `get_my_permissions` / `list_administrators` (built, unverified) | `SMS_Admin` returns no rows on both sites: the account lacks Read on Administrative Users |
| Security roles | `SMS_Role` returns no rows (built-in roles always exist, so they are hidden from this account) |
| Client settings and their assignments | `SMS_ClientSettings`, `SMS_ClientSettingsAssignment` return no rows (the default client settings always exist, so they are hidden) |
| Scripts and script results | `SMS_Scripts`, `SMS_ScriptsExecutionStatus` return no rows (none, or not visible) |
| Boot images, OS images, driver packages, programs | `SMS_BootImagePackage`, `SMS_OperatingSystemInstallPackage`, `SMS_ImagePackage`, `SMS_DriverPackage`, `SMS_Program` return no rows |
| Distribution point groups, boundary groups | `SMS_DPGroupInfo`, `SMS_BoundaryGroup` return no rows |
| User-device affinity | `SMS_UserMachineRelationship` returns no rows (primary users are available through `get_primary_users`) |
| Status messages | `SMS_StatusMessage` is not exposed by AdminService (HTTP 404) |
| Application deployment types, update group contents, CI relations | `SMS_DeploymentType`, `SMS_CIRelation`, `SMS_CIAssignmentToCI` are not exposed (HTTP 404) |
| Boundaries, drivers, motherboard inventory | `SMS_Boundary`, `SMS_Driver`, `SMS_G_System_MOTHERBOARD` are not exposed (HTTP 404) |
| Maintenance windows, collection and device variables, collection schedules, BitLocker status, Endpoint Protection status, collection folder members | the classes are not in the sites' `$metadata` (`SMS_ServiceWindow`, `SMS_CollectionVariable`, `SMS_MachineVariable`, `SMS_Collection_Schedule`, `SMS_G_System_BITLOCKER`, `SMS_EndpointProtectionStatus`, `SMS_FolderMember`) |
| Task sequence steps | the `Sequence` property is lazy and cannot be selected on a list request; both test sites have no task sequences either |
| Installed services, user profiles per device | `SMS_G_System_SERVICE` and `SMS_G_System_USER_PROFILE` time out without a `ResourceID` filter; the filtered form is not verified |
| Run CMPivot | needs a POST (`RunCMPivot`) and the Run CMPivot right |
| Client actions (policy, scans, restart) | the operation type codes are undocumented; `list_client_operations` shows raw `action_type` codes of past operations (for example 22) that may help decode them; the account has no Client Notification right |
| All other write tools below | need rights the test account lacks (Create, Modify, Delete, Deploy) |

## Write candidates (not built; need a test account with the rights)

| Domain | Tools |
|---|---|
| Collections | modify (name, comment, limiting collection, schedule); query / include / exclude rules; variables; move to folder; maintenance windows |
| Devices | set device variables; set primary user; approve / block client; import computer; clear PXE flag |
| Deployments | create / modify application, update and task sequence deployments |
| Updates | create update group, add updates, start sync, download updates |
| Content | distribute / redistribute / validate |
| Scripts | approve / deny script; run an approved script (high impact) |
| Other | approve application requests; create boundary; mark alert |

## Destructive candidates (not built; need a disposable test object and the rights)

| Domain | Tools |
|---|---|
| Devices | bulk delete of stale devices by criteria with a preview (builds on `list_stale_devices` and `delete_devices`) |
| Collections | delete collection; delete query / include / exclude rules |
| Deployments | delete deployment |
| Objects | delete application, package, update group, boundary, script, maintenance window, variable; retire application; expire update |
| Relations | delete user-device affinity; remove a device from a distribution point |

## Suggested order for contributors
1. Read tools that are blocked only by rights (roles, client settings, scripts, images, groups): verify with an account that can see them.
2. Collection rules and collection deletion.
3. Bulk cleanup of stale devices with a preview.
4. Deployments, on a test collection.
5. Client actions, once the operation types are known.
