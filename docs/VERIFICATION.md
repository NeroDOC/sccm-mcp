# Manual verification checklist (real ConfigMgr site)

Work top to bottom and stop at the first failure. Sections A-F are **read-only**; the write and
destructive sections need a dedicated test collection and disposable test devices. Never paste
hostnames, users or tokens into public issues.

## A. Prerequisites
- [ ] `uv` installed; checkout of the branch/tag under test; `uv sync` (add `--extra kerberos` on Unix).
- [ ] SMS Provider **FQDN** known (not a short name); port 443 reachable (`curl -vk https://<fqdn>/AdminService/wmi/SMS_Site` returns 401, not a timeout).
- [ ] CA certificate of the SMS Provider exported as PEM (self-signed by default).
- [ ] Service account `svc-...-ro` is an administrative user with the built-in **Read-only Analyst** role.
- [ ] Kerberos ticket (`kinit`, then `klist` shows `HTTP/<fqdn>` after the first call) - or username/password for NTLM.

## B. Offline (no site needed)
- [ ] `uv run pytest -q` -> all pass (integration tests skipped).
- [ ] `uv run sccm-mcp --version` prints the version.
- [ ] `SCCM_MCP_SERVER=x.example.com uv run sccm-mcp` starts and logs `active tiers: read` on stderr.
- [ ] `uv run sccm-mcp --demo` (or just `uv run sccm-mcp` with no `SCCM_MCP_*` variables) starts without any site, logs `DEMO MODE`, and every tool answers from the fictional data.

## C. Connectivity and auth
- [ ] `curl --negotiate -u : --cacert ca.pem https://<fqdn>/AdminService/wmi/SMS_Site` returns JSON (proves Kerberos + TLS outside the MCP).
- [ ] `get_site_info` returns site code, name, version.
- [ ] Wrong CA / no ticket produce the friendly TLS / 401 messages (no stack trace).

## D. Read tools
Every read tool in the README tool reference. For each: it returns rows (or an explainable empty
list), paging works where offered (`limit=2` shows `truncated=true` and `next_offset`), and a name
containing a quote (`x' or 1 eq 1`) is rejected before any request is sent.
- [ ] Devices: `get_device` (by name and by `resource_id`), `search_devices`, `get_device_collections`, `get_client_status`, `get_primary_users`, `get_device_hardware`, `get_device_software`, `get_device_network`, `get_device_console_usage`, `get_device_security`, `get_device_update_compliance`.
- [ ] Fleet: `get_fleet_summary`, `find_devices_with_software`, `find_devices_by_mac`, `list_devices_low_disk`, `list_stale_devices`.
- [ ] Collections and software: `list_collections`, `get_collection_members`, `get_collection_rules`, `list_folders`, `list_applications`, `list_application_deployments`, `list_packages`, `list_task_sequences`, `list_deployments`, `get_deployment_results`.
- [ ] Updates and compliance: `list_software_updates`, `list_update_groups`, `list_update_deployments`, `list_auto_deployment_rules`, `get_update_sync_status`, `list_configuration_baselines`, `list_baseline_assignments`.
- [ ] Site: `list_site_systems`, `list_component_status`, `list_distribution_points`, `list_alerts`, `list_security_scopes`, `list_client_operations`, `list_users`.
- [ ] HTTP 400/404 on a `$select`? -> a property or class name in `src/sccm_mcp/client/entities.py` differs on your site; note the entity and field.
- [ ] Empty list where you expect rows: run `get_my_permissions` (needs Read on Administrative Users); objects outside your security scopes are hidden, not refused.
- [ ] Unverified (`SCCM_MCP_ENABLE_UNVERIFIED=true`): `get_my_permissions`, `list_administrators`.

## E. Multiple sites (only with `SCCM_MCP_CONFIG`)
- [ ] `list_sites` shows every profile; `get_site_info` with each `site` returns that site's code.
- [ ] Without `site` the call is refused and names the configured sites.
- [ ] A site without its `SCCM_MCP_SITE_<NAME>_PASSWORD` does not fall back to another site's credentials.
- [ ] A per-site `enable_write = false` refuses write calls for that site even when another site allows them.

## F. Safety properties (quick sanity)
- [ ] MCP Inspector with default settings lists only read tools, all `readOnlyHint=true`.
- [ ] Unknown argument (e.g. `{"evil":1}`) is rejected.
- [ ] `SCCM_MCP_ENABLE_DESTRUCTIVE=true` alone fails to start (requires write).
- [ ] `SCCM_MCP_ENABLE_WRITE=true` logs a warning and adds `add_collection_members`, `remove_collection_members`, `refresh_collection`; with `_DESTRUCTIVE` also `delete_devices`.
- [ ] `SCCM_MCP_DISABLED_TOOLS=remove_collection_members` hides it; an unknown name stops the server.

## G. Write and destructive tools (test collection and disposable devices only)
Each tool works in two steps: call without `confirmation_token` (plan, nothing changes), then with
the same parameters and the token.
- [ ] `add_collection_members`: the plan lists the device names and warns about Include/Exclude side effects; apply adds a direct rule; membership appears after the site evaluates (20-40 s).
- [ ] `remove_collection_members`: refused for devices without a direct rule; apply removes it.
- [ ] `refresh_collection`: apply returns; `last_refresh_time` moves.
- [ ] A forged, reused, expired or parameter-changed token is refused; a call without a token never changes anything.
- [ ] `SCCM_MCP_MAX_TARGETS` and the collection allow-list refuse out-of-scope plans; built-in collections (`SMS...`) are refused.
- [ ] `delete_devices` on a disposable record: active clients are refused unless `include_active=true`; the record is gone afterwards (`deleted` in the result).
- [ ] Unverified: `create_collection` needs the Create right on the collection class and the limiting collection.
- [ ] Every apply is in the audit log (`SCCM_MCP_AUDIT_LOG_PATH`).

## H. Evidence to send back
- [ ] Names-only `$metadata` dumps (`wmi` and `v1.0`).
- [ ] Pass/fail list from sections D and G with any HTTP status and entity/field names.
- [ ] ConfigMgr version and OS of the machine running the server.
