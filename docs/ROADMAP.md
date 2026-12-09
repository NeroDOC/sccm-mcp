# Tool catalogue and roadmap

Status: **have** = shipped and verified on live sites, **unverified** = shipped but hidden behind
`SCCM_MCP_ENABLE_UNVERIFIED`, **candidate** = not built. Classes and routes of candidates come from
Microsoft documentation and general ConfigMgr knowledge; each one must be checked against a site's
`$metadata` and real rows before it ships. Anything that needs rights the test account lacks stays
unverified.

## Have (32 tools)

| Tier | Tools |
|---|---|
| read (27) | `list_sites`, `get_site_info`, `get_device`, `search_devices`, `get_device_collections`, `get_client_status`, `get_primary_users`, `get_device_hardware`, `get_device_software`, `get_device_update_compliance`, `list_collections`, `get_collection_members`, `get_collection_rules`, `list_applications`, `list_deployments`, `get_deployment_results`, `list_task_sequences`, `list_configuration_baselines`, `list_baseline_assignments`, `list_stale_devices`, `list_software_updates`, `list_update_groups`, `get_update_sync_status`, `list_distribution_points`, `list_packages`, `list_site_systems`, `list_component_status` |
| write (4) | `add_collection_members`, `remove_collection_members`, `refresh_collection`, `create_collection` (unverified: the test account has no Create right) |
| destructive (1) | `delete_devices` |

## Read candidates (safe, verifiable with read-only rights)

| Domain | Tools |
|---|---|
| Devices | search by MAC/IP; network adapters; logged-on users; device variables; boundary / site assignment |
| Users | `list_users`, `get_user`, user-device relationships |
| Collections | collection variables; maintenance windows; folder tree; evaluation schedule |
| Software | application details with deployment types; packages and programs; boot images, OS images; driver packages; task sequence steps (lazy property, needs a workaround) |
| Updates | automatic deployment rules; compliance per collection; update group contents |
| Content | distribution point groups; content distribution status |
| Compliance | baseline results per device |
| Infrastructure | status messages; boundary groups (`SMS_Boundary` is not exposed by AdminService, 404); client settings; administrators and roles; alerts |
| Fleet reports | distribution by OS/build and client version; devices low on disk; "who has product X" per collection; scripts and their execution results |
| POST, but read-only in effect | `run_cmpivot` (needs a narrow separate path: the read client is GET-only) |

## Write candidates (reversible, allow-lists and token)

| Domain | Tools |
|---|---|
| Collections | modify (name, comment, limiting collection, schedule); query / include / exclude rules; collection variables; move to folder; maintenance windows |
| Devices | device variables; set primary user; approve / block client; import computer; clear PXE flag |
| Client actions | policy, hardware / software inventory cycle, wake-up, restart. **Blocked:** the operation types are undocumented |
| Deployments | create / modify application, update and task sequence deployments (available / required, deadline) |
| Updates | create update group, add updates, start sync, download updates |
| Content | distribute / redistribute / validate |
| Scripts | approve / deny script; run an approved script (high impact, effectively destructive) |
| Other | approve application requests; create boundary; mark alert |

## Destructive candidates (irreversible, plan and token only)

| Domain | Tools |
|---|---|
| Devices | bulk delete of stale devices by criteria, with a preview |
| Collections | delete collection; delete query / include / exclude rules |
| Deployments | delete deployment |
| Objects | delete application, package, update group, boundary, script, maintenance window, variable; retire application; expire update |
| Relations | delete user-device affinity; remove a device from a distribution point |

## Suggested order

1. Broad read tools (updates, packages, distribution points, site health, fleet reports, stale devices): no risk, verifiable now.
2. Collection rules and collection deletion (needs Create / Delete rights to verify).
3. Bulk cleanup of stale devices with a preview (builds on `delete_devices` and `list_stale_devices`).
4. Deployments: largest impact and many details, so last, on a test collection.
5. Client actions: blocked until the operation types are known (Client Notification or the Notify Resource right).
