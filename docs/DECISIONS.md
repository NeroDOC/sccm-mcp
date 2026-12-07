# Decisions

## D1 - Routes
`wmi/<SMS_Class>` for most classes (covers 700+ classes; documented), `v1.0/Device...` only where
Microsoft documents it (`ResourceCollectionMembership`, CMPivot). Source: Microsoft Learn
*AdminService overview/usage*.

## D2 - Verification status
| Item | Status |
|---|---|
| `wmi/SMS_Site`, `wmi/SMS_R_System(<id>)`, `wmi/SMS_Collection?$filter=startswith(...)`, `v1.0/Device(<id>)/ResourceCollectionMembership?$expand=Collection&$select=Collection` | route verified (Learn usage page) |
| Property names in `client/entities.py` | from SDK class docs; the ones of the promoted entities (below) were corrected against a live `$metadata` |
| `contains()` filter, `$top`, `$skip`, `@odata.nextLink` | standard OData; **unverified** on AdminService |
| `SMS_FullCollectionMembership`, `SMS_G_System_CH_ClientSummary` (not `SMS_CH_ClientSummary`), `SMS_ApplicationLatest`, `SMS_DeploymentSummary` | verified on a live site (metadata + real rows); exposed by default |
| `SMS_CombinedDeviceResources.PrimaryUser` | verified on two live sites; it is the console's "Primary User(s)" column (comma-separated). `SMS_UserMachineRelationship` is not used: it returns no rows via AdminService even where the console shows primary users |
| AddMembershipRule(s), SMS_ClientOperation.InitiateClientOperationEx, RunScript, maintenance mode, deployments, create collection, delete device, primary-user affinity writes | **unverified**, no tool shipped |
| CMPivot `POST .../AdminService.RunCMPivot` + `GET ...CMPivotResult(OperationId=...)` | verified, but POST => not in the read tier (deferred) |
| Entra bearer-token access via CMG | not documented; not implemented |
| Permission names/bits (Modify Resource 128, Delete Resource 512, Read Resource 4096; Notify Resource, Run CMPivot) | bits from `SMS_ARoleOperation`; the last two only from a third-party source: **unverified** |

## D3 - Tier assignment
Read: GET-only. Write (reversible, scoped): direct membership add/remove, create collection under
an allow-listed prefix, client actions, description/primary-user updates. Destructive: deletions,
deployments, pre-approved script invocation by ID, approve/block. "Run arbitrary PowerShell" is
out of scope. CMPivot executes code on clients via POST => write tier at the earliest.

## D4 - Structural enforcement
`ReadClient` exposes only `get`; its httpx client also rejects non-GET in a request hook.
`WriteClient` is built only if the write tier is on. Disabled tiers' register functions are never
called. Tests: `tests/test_tiers.py`.

## D5 - Plan/token
Token = `nonce.HMAC(key, nonce:plan_hash)`; the key is random per process, so tokens die on
restart. `plan_hash` = SHA-256 of canonical JSON of tool + params + resolved targets. Apply rebuilds
the plan and redeems against it: changed params *or* changed world => refusal. Single use, TTL 300 s,
at most 256 outstanding.

## D6 - Protected collections
Built-in IDs start with `SMS`; also matched by well-known names and `IsBuiltIn` (unverified
property). Prefix allow-lists never unlock a protected collection; only an explicit ID does.

## D7 - Authentication
Own ~40-line `httpx.Auth` on `pyspnego` (Negotiate). `httpx-ntlm` rejected (NTLM only, last release
2023). Kerberos recommended; NTLM is best-effort (connection-bound handshake).

## D8 - HTTP transport
Streamable HTTP has no built-in auth; non-loopback bind is refused unless explicitly allowed.

## D9 - Dependencies beyond the base stack
`pyspnego` (auth), `pydantic-settings` (env config), `pytest-cov` (coverage), `hatchling` (build).

## D12 - Unix support
Core install is pure Python and works everywhere. Ticket-based Kerberos on Unix is the optional
`kerberos` extra (`pyspnego[kerberos]` -> `gssapi`, `krb5`), which compiles against system krb5.
Building the extra was verified on macOS; Linux is covered by CI (`kerberos` job). A live KDC
handshake against a real SMS Provider remains unverified.

## D11 - Strict tool schemas
FastMCP silently drops unknown arguments by default. `server._forbid_unknown_arguments` sets
`extra="forbid"` and `additionalProperties: false` on every registered tool (uses the SDK's private
tool manager; covered by `test_tool_schemas_are_strict` so an SDK change fails loudly).

## D10 - MCP SDK
Pinned `mcp>=1.2,<2` (uses `mcp.server.fastmcp.FastMCP`; the 2.x docs rename it).

## D12 - Multiple sites
Sites are TOML profiles (`SCCM_MCP_CONFIG`); one `AppContext` per site, each with its own clients,
`PlanService` (so tokens are site-bound by construction), `Policy` and rate limits, sharing one
audit sink that tags entries with `site` and redacts every site's secrets. Credentials are never
inherited across sites and never read from the file (`SCCM_MCP_SITE_<NAME>_PASSWORD`). Tiers and
limits are global; per-site tier overrides are deliberately not offered until the write tier ships.
Tools take an optional `site`, required when more than one site is configured.
