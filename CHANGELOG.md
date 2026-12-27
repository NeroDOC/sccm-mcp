# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/).

## [0.30.0] - 2026-12-27

### Changed
- **Breaking:** `streamable-http` requires `SCCM_MCP_HTTP_TOKEN` (at least 32 characters). Clients
  must send `Authorization: Bearer <token>`, other requests get 401. `stdio` is unaffected.

### Fixed
- `--transport streamable-http` with an invalid configuration prints the error instead of a
  traceback.

## [0.29.2] - 2026-12-24

### Added
- Python 3.14 and 3.15 are tested in CI and listed in the package metadata.

## [0.29.1] - 2026-12-24

### Fixed
- `add_collection_members` and `remove_collection_members`: when the membership has not changed
  yet, the result now says to run `refresh_collection`.

## [0.29.0] - 2026-12-24

### Added
- `cleanup_stale_devices` (destructive, unverified): deletes one previewed batch of clients not
  seen for N days (at least 30), skipping active clients, computers with a recent Active Directory
  logon and devices outside the allow-list.
- `list_stale_devices` returns `active`.

## [0.28.1] - 2026-12-24

### Fixed
- The package metadata links to the repository, issues and changelog, so PyPI shows them.

## [0.28.0] - 2026-12-24

### Added
- `get_update_group` (updates and deployments of a deployed update group, even when the group
  object is hidden) and `get_distribution_point`.
- `get_client_status` returns `boundary_groups`.
- Unverified, behind `SCCM_MCP_ENABLE_UNVERIFIED`: `get_package`, `get_task_sequence`,
  `get_maintenance_windows`, `get_device_maintenance_windows` and `get_device_variables` (names
  only). No such objects are visible on the test sites.

## [0.27.0] - 2026-12-24

### Added
- `get_collection` returns `refresh_schedule` for scheduled collections (verified live for interval
  schedules; weekly, monthly and one-time schedules follow the documented fields).

## [0.26.0] - 2026-12-23

### Added
- Eight read tools: `list_deployment_types`, `get_application_dependencies`,
  `get_collection_variables` (names only, never values), `get_device_services`,
  `get_device_profiles`, `get_device_defender`, `get_device_bitlocker` and `get_user_devices`.

## [0.25.0] - 2026-12-23

### Added
- Seven inventory read tools: `find_devices_by_serial`, `find_devices_by_ip`,
  `find_devices_by_model`, `find_devices_without_software`, `find_devices_without_tpm`,
  `hardware_model_report` and `software_version_report`.

## [0.24.0] - 2026-12-23

### Added
- Eight read tools: `get_site_maintenance_tasks`, `list_content_status`, `get_content_status`,
  `get_device_compliance`, `list_noncompliant_baseline_devices`, `list_configuration_items`,
  `list_queries` and `get_query`.

## [0.23.0] - 2026-12-23

### Added
- Four read tools: `get_application`, `list_superseded_applications`, `get_baseline` and
  `find_devices_by_os_build`.

## [0.22.0] - 2026-12-23

### Added
- Three read tools: `get_deployment` (intent, deadline, counts), `get_software_update` (by CI_ID or
  KB article) and `list_noncompliant_devices` (devices missing an update).
- `get_deployment_results` takes `resource_id` to show one device.

## [0.21.0] - 2026-12-23

### Added
- Five read tools: `get_collection` (with refresh type, status and times), `get_user`,
  `get_user_collections`, `get_user_deployments` and `list_unapproved_or_blocked_devices`.
- `list_users` returns `resource_id`.

### Fixed
- A backslash in a filter value (`DOMAIN\user`) was sent unescaped, which the AdminService answers
  with HTTP 404; `get_my_permissions` failed for this reason.
- The 0.20.1 fix for `(`, `)` and `+` did not reach the name parameters of most tools; they accept
  them now.

## [0.20.1] - 2026-12-23

### Fixed
- Names with `(`, `)` or `+` (for example "Microsoft Visual C++ 2015 (x64)") were refused as
  unsupported characters in name searches.

## [0.20.0] - 2026-12-23

### Added
- MCP specification 2026-07-28 (`server/discover`), next to the initialize handshake of older
  clients.
- A rate limit on all tool calls, 120 per minute by default (`SCCM_MCP_CALL_RATE_PER_MINUTE`).
- `SCCM_MCP_HTTP_ALLOWED_ORIGINS` for remote streamable HTTP.

### Changed
- Requires the MCP Python SDK 2.4 or newer (`mcp>=2.4,<3`).
- An unknown tool is now a JSON-RPC error (-32602) instead of a tool result with `isError`.

### Fixed
- Remote streamable HTTP accepted any `Origin`; it now answers 403 to origins that are not listed.
- The server reported the SDK's version as its own.
- A few text fields and audit entries were not truncated like the rest of the results.

## [0.19.0] - 2026-12-23

### Added
- Five read tools: `get_device_deployments`, `get_device_timeline`, `list_unused_collections`,
  `get_site_health` and `compare_sites`.

### Fixed
- `list_component_status` returned one row per component for every tally interval; it now returns
  the "since 12:00 AM" interval only.

## [0.18.0] - 2026-12-23

### Added
- Nine read tools: `get_devices`, `compare_devices`, `find_duplicate_devices`,
  `compare_collections`, `list_empty_collections`, `list_unused_applications`,
  `list_failed_deployments`, `list_upcoming_deadlines` and `get_audit_log`.

## [0.17.0] - 2026-12-18

### Changed
- Demo mode now enables the write, destructive and unverified tiers by default (all 49 tools), as
  nothing real can change. An explicit `SCCM_MCP_ENABLE_WRITE=false` (and the other two) still
  switches a tier off. Outside demo mode nothing changes.

## [0.16.0] - 2026-12-14

### Added
- Demo mode: `sccm-mcp --demo` or `SCCM_MCP_DEMO=true` serves a fictional in-memory site, so the
  server starts without ConfigMgr, credentials or network and every tool can be tried (the write
  and delete flows change only the in-memory data). Useful for sandboxes and trials.

### Changed
- A start with **no connection setting at all** (no `SCCM_MCP_SERVER`, `SCCM_MCP_CONFIG`,
  credentials, CA bundle or base path) now runs the demo instead of failing with "set exactly one of
  SCCM_MCP_SERVER or SCCM_MCP_CONFIG". It logs a `DEMO MODE` warning and tells the model the data is
  fictional. Part of a connection without a server (for example a username) is still an error;
  `SCCM_MCP_DEMO=false` restores the old error. If a real deployment loses its server setting it
  will answer with fictional data, so check the startup log.

## [0.15.1] - 2026-12-09

### Changed
- Server instructions (shown to the model) now describe the two-step write flow, prefer
  `device_names`, and warn that an empty list can mean objects outside the account's scope.
- Documentation brought in line with the implementation: README (tiers, unverified tools,
  per-site restrictions, write and destructive tools, limitations, roadmap), SECURITY.md,
  CONTRIBUTING.md, `docs/DECISIONS.md` (verification table, tier assignment, new decisions
  D13-D17), `docs/VERIFICATION.md` (rewritten for all current tools), `.env.example`.

## [0.15.0] - 2026-12-09

### Added
Fifteen read tools verified on two live sites:
- Fleet: `get_fleet_summary` (by OS, build, client version), `find_devices_with_software`,
  `find_devices_by_mac`, `list_devices_low_disk`.
- Device inventory: `get_device_network`, `get_device_console_usage`, `get_device_security` (TPM,
  encryptable volumes).
- `list_users`; `list_auto_deployment_rules`, `list_update_deployments`,
  `list_application_deployments`; `list_security_scopes`, `list_alerts`, `list_folders`;
  `list_client_operations` (history with the raw action type code).
- `get_my_permissions` and `list_administrators`: unverified (hidden unless
  `SCCM_MCP_ENABLE_UNVERIFIED=true`); `SMS_Admin` returns no rows for the test account.
- `docs/ROADMAP.md` is now a full catalogue; what could not be built with the maintainer's rights
  is listed with the observed reason.

### Changed
- OData values may contain `:` and `\` (MAC addresses, DOMAIN\user); `lt` also compares numbers.
- `IPEnabled` cannot be used in a `$filter` on this class (the site answers 404), so
  `get_device_network` filters it in the server.

## [0.14.0] - 2026-12-09

### Added
Eight read tools, all verified on two live sites:
- `list_stale_devices`: clients not seen for N days, or devices without a client (`no_client`).
- `list_software_updates`: fleet-wide missing / installed / unknown counts per update; by default
  only non-expired, non-superseded updates missing somewhere; filter by title or KB number.
- `list_update_groups`, `get_update_sync_status` (SUP/WSUS synchronisation).
- `list_distribution_points`, `list_packages` (no packages on the test sites, route and fields
  verified).
- `list_site_systems` (status and free disk per site system) and `list_component_status`
  (components with errors or warnings by default).
- The OData builder gained `gt`, `lt` (timestamps) and `or` clauses; values are still validated.

## [0.13.1] - 2026-12-09

### Changed
- `delete_devices` is verified (a live deletion was confirmed by the operator): it no longer
  needs `SCCM_MCP_ENABLE_UNVERIFIED=true`, only `SCCM_MCP_ENABLE_DESTRUCTIVE=true`.

## [0.13.0] - 2026-12-09

### Added
- `add_collection_members`, `remove_collection_members` and `delete_devices` accept
  `device_names` (exact host names) instead of `resource_ids`. The tool arguments are what a client
  shows in its approval dialog, so the dialog now reads "PC-0001" instead of "16777219". Give
  exactly one of the two; a name must match exactly one device. Plan summaries now list the
  device names too.

## [0.12.0] - 2026-12-08

### Changed
- **BREAKING:** the `plan_*` / `apply_*` tool pairs are now one tool each:
  `add_collection_members`, `remove_collection_members`, `refresh_collection`,
  `create_collection` (unverified) and `delete_devices` (unverified). Call a tool without
  `confirmation_token` to get a plan (nothing changes) and a single-use token; call it again with the
  same parameters and the token to apply. The `confirm` and `dry_run` parameters are gone (the plan
  is the dry run). Safety is unchanged: the token is bound to the exact plan and is refused if
  parameters or the world changed. The old plan tools were annotated read-only; the single tools
  are annotated as writes (destructive for removal and deletion), so clients will ask for approval
  on the plan call too. Update `SCCM_MCP_DISABLED_TOOLS` / `SCCM_MCP_ENABLED_TOOLS` entries to the
  new names.
- Write and destructive tools are declared with literal names, titles, annotations and docstrings
  so static analysers can read them.

## [0.11.0] - 2026-12-08

### Added
- First destructive-tier tools: `plan_delete_devices` / `apply_delete_devices` (**unverified**:
  hidden unless `SCCM_MCP_ENABLE_DESTRUCTIVE=true` and `SCCM_MCP_ENABLE_UNVERIFIED=true`).
  Deletes device records (`DELETE wmi/SMS_R_System(<id>)`) after a plan and a single-use token.
  The plan shows name, client state and last logon of every target, refuses devices with an
  active client unless `include_active=true`, honours `SCCM_MCP_MAX_TARGETS`, and, when a
  collection allow-list is configured, only accepts devices that are members of an allowed
  collection. After the call each device is read back. No live deletion has been observed yet:
  the route is the WMI instance delete and needs a disposable test device to confirm.

## [0.10.0] - 2026-12-08

### Added
- `list_task_sequences` (`SMS_TaskSequencePackage`): PackageID, name, version, last refresh,
  references; filter by name. Both test sites answer but have no task sequences, so no rows have
  been seen yet. `BootImageID`, `TsEnabled` and `Type` are lazy properties and are not offered.
- `list_configuration_baselines` (`SMS_ConfigurationBaselineInfo`): compliant / non-compliant /
  failed counts per baseline.
- `list_baseline_assignments` (`SMS_BaselineAssignment`): which baseline targets which collection
  and whether remediation is on; filter by collection.
  Baselines and assignments verified on two live sites.

## [0.9.0] - 2026-12-08

### Added
- `plan_create_collection` / `apply_create_collection` (write tier, **unverified**: hidden unless
  `SCCM_MCP_ENABLE_UNVERIFIED=true`). Creates an empty device collection limited to an existing
  device collection (manual or continuous refresh). The plan refuses duplicate names, non-device
  limiting collections and names outside the allow-list. A live site accepted the request but the
  test account lacked the Create right, so a successful creation has not been observed yet.

### Changed
- A WMI "does not have ... rights" answer (HTTP 500) is now reported as a permission error instead
  of a transient server error.

## [0.8.0] - 2026-12-08

### Added
- `get_deployment_results`: per-device results of an application (`SMS_AppDeploymentAssetDetails`)
  or software update (`SMS_SUMDeploymentAssetDetails`) deployment, found by `DeploymentID`;
  optional status-code filter, paginated. Other deployment types are refused with a clear message.
- `get_device_update_compliance`: update status of one device from `SMS_UpdateComplianceStatus`
  (counts per status plus the updates of one status, default `required` = missing).
  Both verified on two live sites. Status codes are raw ConfigMgr values (observed: 2 = required,
  3 = installed).
- `list_deployments` now returns `assignment_id`.

### Changed
- OData string values may contain `{` and `}` (deployment GUIDs); quotes are still escaped.

## [0.7.0] - 2026-12-08

### Added
- `get_device_hardware`: model, serial, BIOS, OS, CPU, memory and local disks (sizes in MB) of a
  device, from hardware inventory (as of its last scan; `last_hardware_scan` is included).
- `get_device_software`: installed software of a device from `SMS_G_System_INSTALLED_SOFTWARE`,
  optionally filtered by product name; paginated.
  Both verified on two live sites. Values come from clients and are untrusted data.

## [0.6.0] - 2026-12-07

### Added
- `get_collection_rules`: a collection's membership rules (direct, query, include, exclude; paginated)
  and the collections whose limit or rules refer to it (`used_by`). Verified on two live sites.
  Query expressions and names are untrusted data from ConfigMgr.

## [0.5.0] - 2026-12-07

### Added
- `plan_refresh_collection` / `apply_refresh_collection`: request an immediate membership
  re-evaluation of a collection (`SMS_Collection.RequestRefresh`), optionally including collections
  limited to it. Same plan -> token -> apply flow, allow-list and built-in protection as the
  membership tools. Verified live (the collection's last full evaluation time moved).
- Collections now report `last_refresh_time` (full evaluation time).

## [0.4.0] - 2026-12-07

### Added
- Operator controls. In `sites.toml` each site may override `enable_write`, `enable_destructive`,
  `max_targets`, `allowed_collection_ids` and `allowed_collection_prefixes` (default: the global
  value). A tier's tools are registered if any site enables it; each site enforces its own tier and
  limits when a tool is called.
- `SCCM_MCP_ENABLED_TOOLS` (allow-list) and `SCCM_MCP_DISABLED_TOOLS` (deny-list, wins) filter
  individual tools. An unknown tool name stops the server at start-up, so a typo cannot leave a
  tool exposed.

### Changed
- Start-up logging reports the active tiers per site instead of only the global ones.

## [0.3.2] - 2026-12-07

### Fixed
- `plan_remove_collection_members` now reads the collection's membership rules and refuses, at plan
  time, devices that have no direct rule (not members, or members through a query/include rule).
  Before, this only failed at apply with HTTP 500 "Collection Rule Not Found".
  `plan_add_collection_members` warns when a direct rule already exists or the device is already a
  member through another rule. Verified read-only on a live site.

### Added
- Membership plans now warn about side effects through other collections, using
  `SMS_CollectionDependencies` and the collection's own Exclude rules: collections that are limited
  to, include or exclude the target collection (and which devices would leave or may return to an
  excluding collection), and devices that stay excluded despite a new direct rule. Verified
  read-only on a live site, where adding a device to one collection removes it from another.

## [0.3.1] - 2026-12-07

### Fixed
- Adding/removing collection members failed with HTTP 404: AdminService rejects the plural
  `AddMembershipRules`/`DeleteMembershipRules` actions (collection-typed parameter). The tools now
  send one `AddMembershipRule`/`DeleteMembershipRule` call per device; if a later device fails, the
  error lists the devices already done.

### Changed
- The four membership tools are now verified on a live site (remove, then add, one device) and no
  longer need `SCCM_MCP_ENABLE_UNVERIFIED`; `SCCM_MCP_ENABLE_WRITE` is enough. The site applies
  membership changes with a delay of up to about a minute.

## [0.3.0] - 2026-12-07

### Added
- First write-tier tools: `plan_add_collection_members` / `apply_add_collection_members` and
  `plan_remove_collection_members` / `apply_remove_collection_members` (direct membership rules on
  device collections, via `SMS_Collection.AddMembershipRules` / `DeleteMembershipRules`, confirmed
  in `$metadata` of two sites). Every change is plan -> single-use confirmation token -> apply, with
  `dry_run`, the collection allow-list / built-in protection, the `MAX_TARGETS` limit (checked before
  any lookup), audit records and a read-back of the resulting membership.
- These tools are registered only with `SCCM_MCP_ENABLE_WRITE=true` **and**
  `SCCM_MCP_ENABLE_UNVERIFIED=true`: the request body is not yet confirmed on a live site. Validate
  on a test collection first.
- `Reader.get_collection` and `Reader.members_among`.

## [0.2.3] - 2026-12-07

### Fixed
- `get_primary_users` always returned an empty list: `SMS_UserMachineRelationship` returns no
  rows through AdminService. It now reads `PrimaryUser` from `SMS_CombinedDeviceResources` (the
  console's "Primary User(s)" column, comma-separated) and returns one entry per user. A device
  with no primary user gives an empty list; an unknown ResourceID reports "No device". The tool is
  verified on two live sites and is now registered by default (11 default tools); the output no
  longer has `is_active`/`created`. `SCCM_MCP_ENABLE_UNVERIFIED` currently gates no tool.

## [0.2.2] - 2026-12-06

### Changed
- Removed the `pyspnego<0.13` pin added in 0.2.1; the lock file now uses pyspnego 0.13.0. The 0.2.1
  diagnosis was wrong: 0.13.0 authenticates fine against both sites. The failure seen during that
  investigation came from a temporary environment whose `gssapi` was built against a different
  Kerberos library (Homebrew MIT krb5) than the `krb5` binding used, which breaks password-based
  Kerberos on macOS regardless of the pyspnego version. Use one Kerberos library consistently.

## [0.2.1] - 2026-12-06

### Fixed
- (Superseded in 0.2.2 - the diagnosis was incorrect.) Pinned `pyspnego<0.13`: 0.13.0 destroys the in-memory Kerberos credential cache created from a
  username/password before it is used, so Negotiate silently falls back to NTLM and the SMS
  Provider answers HTTP 401 (seen on macOS). A fresh install no longer resolves to 0.13.
- The Negotiate debug log no longer prints the raw `WWW-Authenticate` value (it could contain the
  server's authentication token); it now logs only the scheme.

## [0.2.0] - 2026-12-04

### Added
- Multi-site (multi-domain) support: `SCCM_MCP_CONFIG` points at a TOML file of site profiles
  (`server`, `username`, `ca_bundle`, ...). Passwords come only from
  `SCCM_MCP_SITE_<NAME>_PASSWORD` and are never inherited between sites. All tools accept `site`;
  new `list_sites` tool; audit entries carry the site name. Single-site setups are unchanged.
- Negotiate authentication now sends TLS channel bindings (`tls-server-end-point`, RFC 5929), so
  SMS Providers that enforce Extended Protection for Authentication accept Kerberos/NTLM; an
  unauthenticated probe request is sent first to read the server certificate. `cryptography`
  (already a dependency of `pyspnego`) is now imported directly.

### Changed
- `get_collection_members`, `get_client_status`, `list_applications` and `list_deployments` are
  now regular read tools (verified against a live site: metadata, real rows, filters, paging).
  Only `get_primary_users` stays behind `SCCM_MCP_ENABLE_UNVERIFIED` (no affinity data to check).

### Fixed
- TLS and CA bundle error messages name the site-level `ca_bundle` key as well as the env variable.
- Unverified tools corrected against a live site's `$metadata`: client health uses
  `SMS_G_System_CH_ClientSummary` (`LastHardwareScan`/`LastSoftwareScan`), collection members no
  longer select the non-existent `ClientVersion`, and `get_primary_users` filters `IsActive eq true`
  (a Boolean; AdminService answers type errors with HTTP 404).
- Device and collection results failed MCP output-schema validation (`'ResourceId' is a required
  property`) because the schema advertised the ConfigMgr property names instead of the returned
  snake_case field names.
- `get_device_collections` now reads the real collection ID from `SiteID` of the v1.0 `Collection`
  entity (`CollectionID` is an internal integer there), verified against a live site.
- `SCCM_MCP_LOG_LEVEL=DEBUG` no longer enables DEBUG output of `pyspnego`, `httpcore` and
  `asyncio`, which could write authentication tokens to the log.

## [0.1.0] - 2026-12-02

### Added
- Read tier: `get_site_info`, `get_device`, `search_devices`, `get_device_collections`,
  `list_collections`; plus `get_collection_members`, `get_client_status`, `list_applications`,
  `list_deployments`, `get_primary_users` behind `SCCM_MCP_ENABLE_UNVERIFIED`.
- Safety framework: capability tiers (disabled tiers register no tools), GET-only `ReadClient`,
  `WriteClient` constructed only when the write tier is on, plan/confirmation-token lifecycle,
  collection allow-lists, protected built-in collections, blast-radius, rate and concurrency
  limits, JSON-lines audit log with redaction.
- Strict OData query builder (allow-listed fields, validated values, capped `$top`).
- Negotiate (Kerberos/NTLM) authentication via `pyspnego`; TLS verification on by default.
- Optional `kerberos` extra (`pip install "sccm-mcp[kerberos]"`) for ticket-based Kerberos on
  Linux/macOS; CI runs on Ubuntu and macOS with the extra.
- stdio transport; optional streamable-http bound to loopback by default.
