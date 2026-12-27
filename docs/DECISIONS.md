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
| Every class behind the read tools in the README tool reference (e.g. `SMS_FullCollectionMembership`, `SMS_G_System_CH_ClientSummary` (not `SMS_CH_ClientSummary`), `SMS_ApplicationLatest`, `SMS_DeploymentSummary`, `SMS_SoftwareUpdate`, `SMS_CombinedDeviceResources`) | verified on two live sites (metadata + real rows); exposed by default. Exceptions: `SMS_Admin` (`get_my_permissions`, `list_administrators`) returns no rows for the test account and is unverified |
| `SMS_CombinedDeviceResources.PrimaryUser` | verified on two live sites; it is the console's "Primary User(s)" column (comma-separated). `SMS_UserMachineRelationship` is not used: it returns no rows via AdminService even where the console shows primary users |
| `AddMembershipRule` / `DeleteMembershipRule` (singular: the plural actions answer HTTP 404), `RequestRefresh`, `DELETE wmi/SMS_R_System(<id>)` | verified live; shipped as `add_collection_members`, `remove_collection_members`, `refresh_collection`, `delete_devices` |
| `POST wmi/SMS_Collection` (create collection) | the request is accepted but the test account lacks the Create right: **unverified**, shipped hidden behind `SCCM_MCP_ENABLE_UNVERIFIED` |
| SMS_ClientOperation.InitiateClientOperationEx, RunScript, maintenance mode, deployments, primary-user affinity writes | **unverified**, no tool shipped (see `docs/ROADMAP.md`) |
| CMPivot `POST .../AdminService.RunCMPivot` + `GET ...CMPivotResult(OperationId=...)` | verified, but POST => not in the read tier (deferred) |
| Entra bearer-token access via CMG | not documented; not implemented |
| Permission names/bits (Modify Resource 128, Delete Resource 512, Read Resource 4096; Notify Resource, Run CMPivot) | bits from `SMS_ARoleOperation`; the last two only from a third-party source: **unverified** |

## D3 - Tier assignment
Read: GET-only. Write (reversible, scoped): direct membership add/remove, refresh, create collection
under an allow-listed prefix, and later client actions and description/primary-user updates.
Destructive: deletions (today `delete_devices`), later deployments, pre-approved script invocation
by ID, approve/block. `remove_collection_members` sits in the write tier but is annotated
`destructiveHint=true`. "Run arbitrary PowerShell" is out of scope. CMPivot executes code on
clients via POST => write tier at the earliest.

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
Streamable HTTP requires one shared bearer token (`SCCM_MCP_HTTP_TOKEN`), also on loopback, where
any local process could otherwise call the tools. Not OAuth: that needs an issuer, too much for a
local tool. Non-loopback bind is still refused unless explicitly allowed (no TLS of its own).

## D9 - Dependencies beyond the base stack
`pyspnego` (auth), `pydantic-settings` (env config), `pytest-cov` (coverage), `hatchling` (build).

## D12 - Unix support
Core install is pure Python and works everywhere. Ticket-based Kerberos on Unix is the optional
`kerberos` extra (`pyspnego[kerberos]` -> `gssapi`, `krb5`), which compiles against system krb5.
Building the extra was verified on macOS; Linux is covered by CI (`kerberos` job). A live KDC
handshake against a real SMS Provider remains unverified.

## D11 - Strict tool schemas
The SDK's server silently drops unknown arguments by default. `server._forbid_unknown_arguments` sets
`extra="forbid"` and `additionalProperties: false` on every registered tool (uses the SDK's private
tool manager; covered by `test_tool_schemas_are_strict` so an SDK change fails loudly).

## D10 - MCP SDK
Pinned `mcp>=2.4,<3` (`MCPServer`). 2.x serves both specification 2026-07-28 and the initialize
handshake of older clients. An unknown tool is turned into a JSON-RPC error by `SccmServer`.
The call rate limit is one budget per server; remote HTTP validates `Origin` only, because `Host`
belongs to the required reverse proxy.

## D13 - Multiple sites
Sites are TOML profiles (`SCCM_MCP_CONFIG`); one `AppContext` per site, each with its own clients,
`PlanService` (so tokens are site-bound by construction), `Policy` and rate limits, sharing one
audit sink that tags entries with `site` and redacts every site's secrets. Credentials are never
inherited across sites and never read from the file (`SCCM_MCP_SITE_<NAME>_PASSWORD`). Tiers and
limits default to the global values and can be overridden per site (`enable_write`,
`enable_destructive`, `max_targets`, `allowed_collection_*`); a tier's tools are registered if any
site enables it and every site enforces its own tier at call time. Tools take an optional `site`,
required when more than one site is configured.

## D18 - Demo mode
`SCCM_MCP_DEMO` / `--demo`, or a start with no connection settings at all, gives `httpx` a `MockTransport` backed by invented fixtures (`demo.py`),
so the server starts without a site and every tool can be run, for sandboxes and trials. It is a
transport swap: readers, tools, tiers and safety code are the ones used in production. The fixtures
are not evidence that a route works on a real site. Starting the demo when nothing is configured
(instead of failing) was chosen so that analysers and first-time users can run the server; the
risk (a real deployment that lost its server setting would answer with fictional data) is covered
by a loud log warning, an instruction to the model, the obvious fictional names, and
`SCCM_MCP_DEMO=false`.

## D14 - One two-step tool per action
Write and destructive actions are single tools (`add_collection_members`, `refresh_collection`,
`delete_devices`, ...). Without `confirmation_token` the tool plans and changes nothing; with the
token and the same parameters it applies (`server`-side `two_step`). The earlier `plan_*` / `apply_*`
pairs (0.3-0.11) were merged in 0.12.0: half the tools, same token binding. Cost: the plan call is
no longer `readOnlyHint=true`, so clients ask for approval on it too.

## D15 - Literal tool declarations
Every tool is declared with a literal name, title, annotations and docstring (no names built in
loops, no docstrings assigned at runtime) so static analysers can read the tool list.

## D16 - Device names in write tools
Membership and delete tools accept `device_names` (exact, unambiguous) as an alternative to
`resource_ids`, because the tool arguments are what the client shows in its approval dialog. Names
are counted against `SCCM_MCP_MAX_TARGETS` before any lookup.

## D17 - Empty results can mean "not visible"
ConfigMgr filters objects by security scope and answers with an empty list, not an error. Tools
return empty lists as they are; `get_my_permissions` (unverified here) and `docs/ROADMAP.md`
document how to tell "none" from "hidden". Classes that stay empty for the maintainer's account are
listed in the roadmap as open for contributions.
