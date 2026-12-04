# Manual verification checklist (real ConfigMgr site)

Work top to bottom and stop at the first failure. Everything here is **read-only**; v0.1 has no
write tools. Never paste hostnames, users or tokens into public issues.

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

## C. Connectivity and auth
- [ ] `curl --negotiate -u : --cacert ca.pem https://<fqdn>/AdminService/wmi/SMS_Site` returns JSON (proves Kerberos + TLS outside the MCP).
- [ ] `get_site_info` returns site code, name, version.
- [ ] Wrong CA / no ticket produce the friendly TLS / 401 messages (no stack trace).

## D. Read tools (verified routes)
- [ ] `get_device` by exact name **and** by `resource_id` return the same device.
- [ ] `search_devices` with a prefix returns results; `limit=2` shows `truncated=true` and `next_offset`; the next page continues without duplicates.
- [ ] `get_device_collections` lists the collections of a test device.
- [ ] `list_collections` with `name_prefix` and `collection_type=2` works.
- [ ] HTTP 400 on `$select`? -> a property name in `src/sccm_mcp/client/entities.py` differs on your site; note the entity and field.
- [ ] `search_devices` with `match=contains` works (unverified OData function).

## E. Further read tools
Use a dedicated test collection and 1-2 test devices.
- [ ] `get_collection_members` (test collection) - `SMS_FullCollectionMembership`
- [ ] `get_client_status` - `SMS_G_System_CH_ClientSummary`
- [ ] `list_applications` - `SMS_ApplicationLatest`
- [ ] `list_deployments` - `SMS_DeploymentSummary`
- [ ] `get_primary_users` - `SMS_UserMachineRelationship`
- [ ] `get_primary_users` (only with `SCCM_MCP_ENABLE_UNVERIFIED=true`; needs a device that has a primary user) - `SMS_UserMachineRelationship`
Record per tool: works / 404 (class name) / 400 (property name).

## E2. Multiple sites (only with `SCCM_MCP_CONFIG`)
- [ ] `list_sites` shows every profile; `get_site_info` with each `site` returns that site's code.
- [ ] Without `site` the call is refused and names the configured sites.
- [ ] A site without its `SCCM_MCP_SITE_<NAME>_PASSWORD` does not fall back to another site's credentials.

## F. Safety properties (no site needed, quick sanity)
- [ ] MCP Inspector lists exactly the 10 default tools (`list_sites` included, no `get_primary_users`), all `readOnlyHint=true`.
- [ ] Unknown argument (e.g. `{"evil":1}`) is rejected.
- [ ] A name containing a quote (`x' or 1 eq 1`) is rejected before any request is sent.
- [ ] With `SCCM_MCP_ENABLE_WRITE=true` the server logs a warning (v0.1 still registers no write tools).
- [ ] `SCCM_MCP_ENABLE_DESTRUCTIVE=true` alone fails to start (requires write).

## G. Evidence to send back (to unlock v0.3)
- [ ] Names-only `$metadata` dumps (`wmi` and `v1.0`), see README "Testing against a real site".
- [ ] Pass/fail list from sections D-E with any HTTP status and entity/field names.
- [ ] ConfigMgr version and OS of the machine running the server.
