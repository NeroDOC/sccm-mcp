# Tool catalogue and roadmap

Every tool idea has one status:

| Status | Meaning |
|---|---|
| [Done](#done) | Shipped. |
| [Planned](#planned) | Not built; no known blocker, but not proven feasible either. |
| [Not done](#not-done) | Blocked: by rights, by the AdminService, or for another reason. Contributions welcome. |
| [Out of scope](#out-of-scope) | Will not be built. |

The tests behind these statuses ran on two live sites with a read-only analyst-level account that can
also change collection membership and delete device records. Tool names under Planned and Not done
are proposals.

A recurring pitfall: ConfigMgr hides objects outside the account's security scopes and answers with
an empty list instead of an error. An empty result can therefore mean "none" or "not visible to
this account" (see `get_my_permissions`).

A group variant of a write or destructive action is usually not a separate tool: the same tool takes
a list (`device_names`).

## Done

83 tools: 78 read, 4 write, 1 destructive. 80 are verified on the live sites (the 33 newest
site queries on one of them only, the other was answering HTTP 503; `get_audit_log` reads a local
file and is covered by tests); 3 are shipped but unverified and hidden behind `SCCM_MCP_ENABLE_UNVERIFIED`.

### Read
| Domain | Tools |
|---|---|
| Sites and server | `list_sites`, `compare_sites`, `get_site_info`, `get_site_health`, `get_update_sync_status`, `list_site_systems`, `get_site_maintenance_tasks`, `list_component_status`, `list_alerts` |
| Devices | `get_device`, `get_devices`, `search_devices`, `find_devices_by_os_build`, `compare_devices`, `find_duplicate_devices`, `get_device_collections`, `get_device_deployments`, `get_device_timeline`, `get_client_status`, `get_primary_users`, `list_unapproved_or_blocked_devices` |
| Inventory | `get_device_hardware`, `get_device_software`, `get_device_network`, `get_device_console_usage`, `get_device_security` |
| Fleet | `get_fleet_summary`, `find_devices_with_software`, `find_devices_by_mac`, `list_devices_low_disk`, `list_stale_devices` |
| Users | `list_users`, `get_user`, `get_user_collections`, `get_user_deployments` |
| Collections | `list_collections`, `get_collection` (with the refresh status), `get_collection_members`, `get_collection_rules`, `list_empty_collections`, `list_unused_collections`, `compare_collections`, `list_folders` |
| Applications and packages | `list_applications`, `get_application`, `list_superseded_applications`, `list_unused_applications`, `list_application_deployments`, `list_packages`, `list_task_sequences` |
| Deployments | `list_deployments`, `list_failed_deployments`, `list_upcoming_deadlines`, `get_deployment`, `get_deployment_results` (`resource_id` for one device) |
| Software updates | `get_device_update_compliance`, `list_software_updates`, `get_software_update`, `list_noncompliant_devices`, `list_update_groups`, `list_update_deployments`, `list_auto_deployment_rules` |
| Content | `list_distribution_points`, `list_content_status` (also failed content and application content), `get_content_status` |
| Compliance | `list_configuration_baselines`, `get_baseline`, `list_baseline_assignments`, `get_device_compliance`, `list_noncompliant_baseline_devices`, `list_configuration_items` |
| Administration | `list_security_scopes`, `list_queries`, `get_query`, `list_client_operations` (history with the raw `action_type` code), `get_audit_log` |

### Write
`add_collection_members`, `remove_collection_members`, `refresh_collection`.

### Destructive
`delete_devices`.

### Shipped, unverified
| Tool | Why unverified |
|---|---|
| `create_collection` | the test account has no Create right |
| `get_my_permissions`, `list_administrators` | `SMS_Admin` returns no rows: the account lacks Read on Administrative Users |

## Planned

Each tool is sorted by how well the official documentation (Microsoft Learn, ConfigMgr WMI class and
method reference) covers it. Documentation is not a guarantee: it describes the WMI classes, not
what the AdminService of a given site exposes (`SMS_StatusMessage` and `SMS_Boundary` are documented
and still HTTP 404). Only a query on a live site proves a tool feasible. Class pages were checked for
the properties the tools need, not for filter behaviour.

### Read

`list_collection_dependencies` was dropped (`get_collection_rules` already returns them), and so
was `get_collection_refresh_status` (`get_collection` returns it) and
`get_device_deployment_error` (`get_deployment_results` takes `resource_id`).

**1. Documented, needs a new filter or new fields** (highest confidence)

| Domain | Tools |
|---|---|
| Applications and packages | `get_package`, `get_task_sequence` (the test site shows no packages or task sequences) |
| Software updates | `get_update_group` (the test site has no update groups), `get_compliance_report` (per collection) |

**2. No class reference page** (`SMS_G_System_*` inventory classes follow the site's inventory
settings; fleet-wide queries on them have timed out before)

| Domain | Tools |
|---|---|
| Inventory | `get_device_processes`, `find_devices_by_serial`, `find_devices_by_ip`, `find_devices_by_model`, `find_devices_without_software`, `find_devices_without_tpm`, `software_version_report`, `hardware_model_report` |

### Write
| Domain | Tools | Documentation |
|---|---|---|
| Collections | `refresh_collections` | method already used by `refresh_collection` |
| Collections | `add_query_rule`, `add_include_rule`, `add_exclude_rule` | `AddMembershipRule` and the rule classes are documented; only direct rules are verified |

### Destructive
| Domain | Tools | Documentation |
|---|---|---|
| Devices | `cleanup_stale_devices` (by criteria, with a preview), `delete_duplicate_devices` | built on verified queries and `delete_devices` |
| Collections | `delete_membership_rule` | `DeleteMembershipRule` is documented; only direct rules are verified |

Bulk destructive tools must show a preview first and respect `SCCM_MCP_MAX_TARGETS`.

## Not done

### Read tools
| Tools | Reason | Observed |
|---|---|---|
| `list_security_roles` | rights | `SMS_Role` returns no rows, although built-in roles always exist |
| `get_client_settings`, `list_client_settings` | rights | `SMS_ClientSettings` returns no rows, although the default settings always exist |
| `get_script`, `list_scripts`, script results | rights or no data | `SMS_Scripts`, `SMS_ScriptsExecutionStatus` return no rows |
| `list_boot_images`, `list_os_images`, `list_driver_packages`, `list_programs` | rights or no data | the image, driver package and program classes return no rows |
| `list_dp_groups`, `list_boundary_groups` | rights or no data | `SMS_DPGroupInfo`, `SMS_BoundaryGroup` return no rows |
| `get_user_devices` | rights or no data | `SMS_UserMachineRelationship` returns no rows (`get_primary_users` covers one device) |
| `get_distribution_point` | rights or no data | `SMS_DistributionPointInfo` returns no rows, although content is on three distribution points |
| `list_update_packages` | rights or no data | `SMS_SoftwareUpdatesPackage` returns no rows |
| `find_orphaned_content` | other | no clear definition of "orphaned"; `SMS_PackageBaseclass` is HTTP 404 |
| `list_status_messages` | AdminService | `SMS_StatusMessage` is HTTP 404 |
| `get_deployment_type`, `get_application_dependencies`, `get_update_group_contents` | AdminService | `SMS_DeploymentType`, `SMS_CIRelation`, `SMS_CIAssignmentToCI` are HTTP 404 |
| `list_boundaries`, `get_device_boundary`, `list_drivers`, `get_device_drivers` | AdminService | `SMS_Boundary`, `SMS_Driver` are HTTP 404 |
| `get_maintenance_windows`, `get_device_maintenance_windows`, `get_collection_variables`, `get_device_variables`, collection schedules | AdminService | the classes are not in the sites' `$metadata` |
| `get_device_bitlocker`, `get_device_defender` | AdminService | the classes are not in the sites' `$metadata` |
| `get_task_sequence_steps` | other | `Sequence` is a lazy property; the test sites have no task sequences |
| `get_device_services`, `get_device_profiles` | other | the inventory tables time out without a `ResourceID` filter; the filtered form is not verified |
| `run_cmpivot` (device or collection) | rights | needs a POST (`RunCMPivot`) and the Run CMPivot right |

### Write tools
Unless noted, these need rights the test account lacks (Create, Modify, Deploy and others). They were
not probed one by one, so an account with the rights may find further blockers.

| Domain | Tools | Extra blocker |
|---|---|---|
| Collections | `update_collection`, `set_collection_schedule`, `set_limiting_collection`, `move_to_folder`, `copy_collection`, `bulk_create_collections` | - |
| Devices | `import_computer(s)`, `set_primary_user`, `approve_client(s)`, `block_client(s)`, `unblock_client`, `clear_pxe_flag`, `update_device_description` | - |
| Client actions | `run_client_action` (policy, inventory, discovery, evaluation), `restart_device`, `wake_device` | operation type codes are undocumented; `list_client_operations` shows raw codes of past operations that may help decode them |
| Scripts | `run_script`, `create_script`, `approve_script`, `deny_script` | runs code on clients; high impact |
| Maintenance windows and variables | `create_maintenance_window`, `update_maintenance_window`, `set_maintenance_window_bulk`, `set_device_variable`, `set_collection_variable`, `set_variable_bulk` | classes not in `$metadata` |
| Deployments | `create_application_deployment`, `create_update_deployment`, `create_task_sequence_deployment`, `create_package_deployment`, `create_phased_deployment`, `deploy_to_collections`, `update_deployment`, `enable_deployment`, `disable_deployment`, `extend_deadlines` | - |
| Applications and packages | `create_application`, `update_application`, `create_package`, `set_application_supersedence`, `retire_application(s)`, `restore_application` | - |
| Software updates | `create_update_group`, `update_update_group`, `add_updates_to_group`, `remove_updates_from_group`, `download_updates`, `create_adr`, `update_adr`, `run_adr`, `sync_software_updates` | - |
| Content | `distribute_content`, `redistribute_content`, `validate_content`, `update_content`, `distribute_to_dp_group` | - |
| Infrastructure | `create_boundary`, `create_boundary_group`, `add_to_boundary_group`, `add_to_dp_group`, `create_folder`, `set_client_settings`, `deploy_client_settings`, `install_client(s)`, `run_discovery` | `SMS_Boundary` is HTTP 404 |
| Administration | `approve_app_request`, `deny_app_request`, `acknowledge_alert(s)`, `create_query` | - |

### Destructive tools
Same note on rights. Testing them also needs disposable objects.

| Domain | Tools | Extra blocker |
|---|---|---|
| Devices | `uninstall_clients`, `delete_user_device_affinity` | - |
| Collections | `delete_collection`, `cleanup_empty_collections` | - |
| Deployments | `delete_deployment`, `delete_expired_deployments` | - |
| Applications and packages | `delete_application`, `delete_package`, `delete_task_sequence`, `cleanup_retired_applications` | - |
| Software updates | `delete_update_group`, `delete_adr`, `expire_update`, `cleanup_expired_updates` | - |
| Content | `remove_content_from_dp`, `remove_content_from_dp_group`, `cleanup_orphaned_content`, `delete_distribution_point` | - |
| Maintenance windows and variables | `delete_maintenance_window`, `delete_collection_variable`, `delete_device_variable` | classes not in `$metadata` |
| Other | `delete_script`, `delete_boundary`, `delete_boundary_group`, `delete_baseline`, `delete_configuration_item`, `delete_query`, `delete_folder`, `delete_client_settings`, `delete_alert`, `delete_user` (discovery record) | `SMS_Boundary` is HTTP 404 |

## Out of scope
- Arbitrary PowerShell execution.
- Deleting a site or a site system.
- Changing RBAC (roles, administrative users).

## Suggested order for contributors
1. `cleanup_stale_devices` with a preview (builds on `list_stale_devices` and `delete_devices`).
2. Query, include and exclude collection rules, and their removal.
3. Read tools blocked by rights: verify with an account that can see the objects.
4. Deployments, on a test collection.
5. Client actions, once the operation types are known.
