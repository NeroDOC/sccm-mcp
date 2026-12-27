# sccm-mcp

[![M8ven Score](https://m8ven.ai/badge/mcp/nerodoc/sccm-mcp)](https://m8ven.ai/mcp/nerodoc/sccm-mcp?s=readme)
[![CI](https://github.com/NeroDOC/sccm-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/NeroDOC/sccm-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/sccm-mcp)](https://pypi.org/project/sccm-mcp/)
[![Python](https://img.shields.io/pypi/pyversions/sccm-mcp)](https://pypi.org/project/sccm-mcp/)
[![License](https://img.shields.io/pypi/l/sccm-mcp)](https://github.com/NeroDOC/sccm-mcp/blob/main/LICENSE)
[![Downloads](https://img.shields.io/pypi/dm/sccm-mcp)](https://pypi.org/project/sccm-mcp/)

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant **inspect** and
carefully **manage** (collection membership, refresh, collection creation, device deletion) a Microsoft Configuration Manager (SCCM / ConfigMgr / MECM)
site through the ConfigMgr **AdminService** (REST/OData). Safety is a first-class design goal.

> **Warning - production infrastructure.** The write and destructive tiers act on a production
> ConfigMgr site (membership changes, collection creation, deletion of device records). Validate every write operation first in a test environment,
> on a dedicated test collection with a couple of test devices. The default is **read-only**.

## Capability tiers

| Tier | Enabled by | Status |
|---|---|---|
| `read` | default | 100 tools (93 verified, 7 unverified): devices and inventory, fleet reports, collections and their rules, applications, deployments and results, software updates and compliance, baselines, site health, users, administration. See the [tool reference](#tool-reference) |
| `write` | `SCCM_MCP_ENABLE_WRITE=true` | `add_collection_members`, `remove_collection_members`, `refresh_collection`, `create_collection` (unverified) |
| `destructive` | `SCCM_MCP_ENABLE_DESTRUCTIVE=true` (requires write) | `delete_devices`, `cleanup_stale_devices` (unverified) |

Tools of a disabled tier are **not registered at all** - the model never sees them. Active tiers
are printed to stderr at startup. Every write/destructive tool has two steps: called without `confirmation_token` it returns a
*plan* (resolved targets, counts, warnings and a short-lived single-use token bound to that exact
plan) and changes nothing; called again with the same parameters and the token it *applies*. Blast-radius limits, built-in-collection protection,
allow-lists, rate limits, read-back verification and an append-only audit log apply. See
[SECURITY.md](https://github.com/NeroDOC/sccm-mcp/blob/main/SECURITY.md).

## Features
- Every tool carries explicit `readOnlyHint`/`destructiveHint`/`idempotentHint`/`openWorldHint` annotations; bounded paging with truncation notices.
- GET-only read client (structurally; proven by tests). TLS verification on, custom CA supported.
- Strict OData builder (no injection), Kerberos/NTLM (Negotiate) auth, typed errors with actionable messages.

## Try it without ConfigMgr (demo mode)
**With no configuration at all** (no `SCCM_MCP_SERVER`, no `SCCM_MCP_CONFIG`, no credentials), and
with `sccm-mcp --demo` or `SCCM_MCP_DEMO=true`, the server serves a **fictional site in memory**: no
ConfigMgr, no credentials, no network. It logs a `DEMO MODE` warning and tells the model that the
data is fictional. Every tool answers from invented data (devices `DEMO-PC-001`..., collections
`DEM00010`...), and the two-step write and delete flows change only that in-memory data. Use it to
look at the tools, in a sandbox, or to see what the model gets back.

```bash
uvx sccm-mcp            # demo, because nothing is configured
uvx sccm-mcp --demo     # explicit
```
Giving only part of a connection (for example a username without `SCCM_MCP_SERVER`) is still an
error, and `SCCM_MCP_DEMO=false` makes a missing server an error again.
All tiers are on in demo mode (read, write, destructive and the unverified tools: all 106 tools),
because nothing real can change. Set `SCCM_MCP_ENABLE_WRITE=false` (and the other two) to switch a
tier off again. Demo data is not realistic ConfigMgr
output and nothing proves a tool works on a real site; see the tool reference for what was verified.

## Prerequisites
- ConfigMgr site with the AdminService reachable over HTTPS (port 443) on the SMS Provider. Since
  version 2010 IIS is not required. See Microsoft Learn: *How to set up the administration service*.
- A service account that is an **administrative user** in ConfigMgr (see permissions below).
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).
- Authentication: on **Windows** the logon session is used (SSPI).

### Linux / macOS (Kerberos, recommended)
The server runs on Linux and macOS (tested in CI on both). To authenticate with a Kerberos ticket
install the `kerberos` extra, which builds against the system Kerberos libraries:

| OS | System packages | 
|---|---|
| Debian/Ubuntu | `sudo apt install gcc python3-dev libkrb5-dev krb5-user` |
| RHEL/Fedora | `sudo dnf install gcc python3-devel krb5-devel krb5-workstation` |
| macOS | none (uses the built-in Kerberos; `brew install krb5` only if the build cannot find it) |

```bash
kinit svc-sccm-mcp-ro@EXAMPLE.COM          # obtain a ticket; the server uses it automatically
uvx --from "sccm-mcp[kerberos]" sccm-mcp
```
`SCCM_MCP_SERVER` must be the SMS Provider **FQDN** (the SPN is `HTTP/<fqdn>`), and `/etc/krb5.conf`
must know your realm. Without the extra, set `SCCM_MCP_USERNAME`/`SCCM_MCP_PASSWORD` instead
(NTLM, best effort, unverified). For unattended use, a keytab with `k5start`/`kinit -kt` keeps the
ticket fresh.

> **macOS: use one Kerberos library.** The `krb5` binding builds against Apple's Heimdal by
> default. If `gssapi` is built against a different library (for example Homebrew MIT krb5 via
> `no-binary-package`/`extra-build-variables` in `~/.config/uv/uv.toml`), password-based Kerberos
> fails with `No credentials cache found` and Negotiate silently falls back to NTLM (HTTP 401).
> Build `gssapi` and `krb5` against the same library.

### Recommended roles / service accounts (one account per tier)
| Tier | Account | ConfigMgr role | Notes |
|---|---|---|---|
| read | `svc-sccm-mcp-ro` | built-in **Read-only Analyst** | scope: only the security scopes/collections you want exposed |
| write | `svc-sccm-mcp-op` | custom role copied from Read-only Analyst + only the Collection permissions the enabled write tools need (*Modify Resource* and *Read Resource* for membership, *Create* for `create_collection`) | membership and refresh verified; `create_collection` unverified (a **Create** right on the collection and the limiting collection is needed). Scope to a test collection first |
| destructive | `svc-sccm-mcp-adm` | narrow custom role (e.g. *Delete Resource*, *Deploy*, *Run Script* on specific collections) | write tier verified; `delete_devices` needs *Delete Resource* |

Microsoft documents *Run Script* (Collection) and *Approve* (SMS Scripts) permissions for scripts;
the exact minimum permission names per write tool will be documented per release as they are verified.

## Installation
```bash
uvx sccm-mcp --version          # from PyPI
# or the development version / a checkout:
uvx --from git+https://github.com/NeroDOC/sccm-mcp sccm-mcp --version
uv sync && uv run sccm-mcp --version
```

## Configuration
All via environment variables (`.env` is for local development only; see `.env.example`).

| Variable | Default | Description |
|---|---|---|
| `SCCM_MCP_SERVER` | *(one of server/config; none = demo)* | SMS Provider FQDN (optionally `:port`), no scheme |
| `SCCM_MCP_DEMO` / `--demo` | auto | `true` forces the fictional in-memory site; by default it is used only when nothing is configured; `false` turns that off (see [demo mode](#try-it-without-configmgr-demo-mode)) |
| `SCCM_MCP_CONFIG` | - | TOML file with several site profiles ([multi-site](#multiple-sites-domains)); exclusive with `SCCM_MCP_SERVER` |
| `SCCM_MCP_BASE_PATH` | `/AdminService` | Override for CMG-style paths |
| `SCCM_MCP_AUTH` | `negotiate` | `negotiate` (Kerberos/NTLM) or `none` (tests) |
| `SCCM_MCP_USERNAME` / `_PASSWORD` | - | Explicit credentials; omit to use the ambient identity (recommended) |
| `SCCM_MCP_CA_BUNDLE` | - | PEM with the CA that signed the SMS Provider certificate |
| `SCCM_MCP_INSECURE_SKIP_TLS_VERIFY` | `false` | Lab only; logs a loud warning |
| `SCCM_MCP_ENABLE_WRITE` / `_DESTRUCTIVE` | `false` | Enable tiers (destructive requires write); per-site override in `sites.toml` |
| `SCCM_MCP_ENABLED_TOOLS` / `_DISABLED_TOOLS` | empty | Comma-separated tool names. Enabled list empty = all tools of the active tiers; disabled always wins; an unknown name stops the server |
| `SCCM_MCP_ENABLE_UNVERIFIED` | `false` | Also expose tools that are implemented but not yet verified on a live site (`create_collection`, `get_my_permissions`, `list_administrators`, `get_package`, `get_task_sequence`, `get_maintenance_windows`, `get_device_maintenance_windows`, `get_device_variables`, `cleanup_stale_devices`) |
| `SCCM_MCP_MAX_TARGETS` | `25` | Max objects per write or destructive operation |
| `SCCM_MCP_PLAN_TTL_SECONDS` | `300` | Confirmation token lifetime |
| `SCCM_MCP_ALLOWED_COLLECTION_IDS` / `_PREFIXES` | - | Comma-separated allow-lists for modifiable collections |
| `SCCM_MCP_CALL_RATE_PER_MINUTE` | `120` | Limit on all tool calls, reads included; one budget for the whole server |
| `SCCM_MCP_WRITE_RATE_PER_MINUTE`, `_MAX_CONCURRENT_WRITES` | `30`, `2` | Write throttling |
| `SCCM_MCP_AUDIT_LOG_PATH` | stderr | JSONL audit file |
| `SCCM_MCP_DEFAULT_PAGE_SIZE` / `_MAX_PAGE_SIZE` | `50` / `200` | Output bounds |
| `SCCM_MCP_TRANSPORT` | `stdio` | or `streamable-http` (loopback only unless `SCCM_MCP_ALLOW_REMOTE_HTTP=true`; needs `SCCM_MCP_HTTP_TOKEN`) |
| `SCCM_MCP_HTTP_TOKEN` | - | Required for `streamable-http`, ignored by `stdio`: at least 32 characters. Clients send it as `Authorization: Bearer <token>`; anything else gets 401. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `SCCM_MCP_HTTP_ALLOWED_ORIGINS` | empty | Remote HTTP only: browser origins to accept, comma-separated (`https://mcp.example.com`). Requests with any other `Origin` get 403; clients that send none are unaffected |

### Claude Desktop (read-only setup)
```json
{
  "mcpServers": {
    "sccm": {
      "command": "uvx",
      "args": ["sccm-mcp"],
      "env": {
        "SCCM_MCP_SERVER": "sccm.example.com",
        "SCCM_MCP_CA_BUNDLE": "/path/to/sms-provider-ca.pem"
      }
    }
  }
}
```
### Claude Code
```bash
claude mcp add sccm -e SCCM_MCP_SERVER=sccm.example.com -e SCCM_MCP_CA_BUNDLE=/path/ca.pem \
  -- uvx sccm-mcp
```
### Restrictions are the operator's choice
The server ships no opinion about which collections or tools you expose; you set the limits when you
connect it:
- **Per site** (`sites.toml`): `enable_write`, `enable_destructive`, `max_targets`,
  `allowed_collection_ids`, `allowed_collection_prefixes`. A tier's tools are registered if any site
  enables it, and every site enforces its own tier and limits at call time (a call against a
  read-only site is refused).
- **Per tool**: `SCCM_MCP_DISABLED_TOOLS=remove_collection_members` hides a tool even when its
  tier is on; `SCCM_MCP_ENABLED_TOOLS` is an allow-list.
- **Account rights** in ConfigMgr remain the real boundary; these settings only narrow what the
  server offers.

### Enabling the write and destructive tiers safely
Use a **separate** server entry and a different service account, scope it, and audit it:
add `SCCM_MCP_ENABLE_WRITE=true`, `SCCM_MCP_ALLOWED_COLLECTION_PREFIXES=Test - `,
`SCCM_MCP_MAX_TARGETS=5`, `SCCM_MCP_AUDIT_LOG_PATH=/var/log/sccm-mcp/audit.jsonl`. Validate on a
test collection before widening the scope. For deletions also set `SCCM_MCP_ENABLE_DESTRUCTIVE=true`;
with an allow-list configured only devices that belong to an allowed collection can be deleted.

## Getting the CA certificate (PEM)
`ca_bundle` / `SCCM_MCP_CA_BUNDLE` must contain the **root** CA that signed the SMS Provider
certificate. The server usually sends only its own certificate and the issuing CA, not the root, and
Python's TLS stack will not accept an intermediate as a trust anchor, so fetch the root:

```bash
HOST=sccm.corp.example.com
cd "$(mktemp -d)"   # work outside the repository

# 1. Save what the server sends (chain-1.pem = server cert, chain-2.pem = issuing CA, ...)
openssl s_client -showcerts -servername "$HOST" -connect "$HOST:443" </dev/null 2>/dev/null \
  | awk '/BEGIN CERT/{n++} n{print > ("chain-" n ".pem")}'

# 2. Find where the issuer of the LAST file publishes its parent (the root)
openssl x509 -in chain-2.pem -noout -subject -issuer
openssl x509 -in chain-2.pem -noout -text | grep -A1 "CA Issuers"

# 3. Download it and convert DER to PEM (skip the conversion if the file is already PEM)
curl -fsSo root.crt http://pki.corp.example.com/pki/root-ca.crt
openssl x509 -inform DER -in root.crt -out root-ca.pem

# 4. Compare the fingerprint with your PKI team's value (the download above is plain HTTP)
openssl x509 -in root-ca.pem -noout -subject -issuer -fingerprint -sha256

# 5. Check that it verifies the server ("Verify return code: 0 (ok)")
openssl s_client -CAfile root-ca.pem -verify_return_error -servername "$HOST" \
  -connect "$HOST:443" </dev/null 2>&1 | grep "Verify return code"
```

If the server sends only its own certificate (no `chain-2.pem`) or `CA Issuers` is an `ldap://` URL
(Active Directory Certificate Services), `curl` cannot fetch it. Download the CA certificate from the
CA's web enrollment page (`http://<ca-host>/certsrv/` -> "Download a CA certificate", Base64), run
`certutil -ca.cert root-ca.cer` on a domain-joined Windows host, or export it from the Windows
certificate store (below). Then continue with steps 4 and 5; the result is already PEM when Base64.

If `chain-1.pem` is already self-signed (subject equals issuer), it is the certificate to trust; use
it as `root-ca.pem`. Several PEM blocks may be concatenated in one file. A Windows admin can also
export the root from `certlm.msc` (Trusted Root Certification Authorities -> All Tasks -> Export,
"Base64 encoded X.509 (.CER)"); that file is PEM already. Only the root belongs in the bundle:
never trust a certificate you have not verified through a channel other than the server itself.

## Multiple sites (domains)
One server can talk to several ConfigMgr sites, each with its own host, domain credentials and CA.
Point `SCCM_MCP_CONFIG` at a TOML file instead of setting `SCCM_MCP_SERVER`. Copy
[config/sites.example.toml](config/sites.example.toml) to `config/sites.toml` (everything in `config/`
except the sample is git-ignored):

```toml
[sites.prod]
server = "sccm.corp.example.com"
username = "svc-ro@CORP.EXAMPLE.COM"
ca_bundle = "/etc/ssl/corp-root-ca.pem"

[sites.lab]
server = "sccm.lab.example.org"
auth = "none"
```

- Allowed keys per site: `server`, `base_path`, `auth`, `username`, `ca_bundle`,
  `insecure_skip_tls_verify`, `timeout_seconds`, `max_retries`, and the restrictions `enable_write`,
  `enable_destructive`, `max_targets`, `allowed_collection_ids`, `allowed_collection_prefixes`.
  Anything else is rejected.
- **Passwords never live in the file.** Set `SCCM_MCP_SITE_<NAME>_PASSWORD` (name upper-cased, `-`
  becomes `_`), e.g. `SCCM_MCP_SITE_PROD_PASSWORD`. A site never inherits the global
  `SCCM_MCP_USERNAME`/`_PASSWORD`/`_CA_BUNDLE`, so one domain's credentials cannot reach another
  domain's server. Without credentials a site uses the ambient Kerberos ticket (`kinit` for the
  matching realm).
- Tiers and limits default to the global values and can be overridden per site (see above);
  logging stays global. Each site has its own plan/token service, so a
  confirmation token issued for one site cannot be redeemed for another. Audit entries carry the
  `site` name.
- Every tool takes `site` (a profile name). It may be omitted only when exactly one site is
  configured; `list_sites` shows the names.

## Tool reference
All read tools are `readOnlyHint=true`. Values returned by ConfigMgr are untrusted data.

| Tool | Verified route | Example prompt |
|---|---|---|
| `list_sites` | - (local) | "Which sites can you query?" |
| `get_site_info` | `wmi/SMS_Site` | "Which ConfigMgr site and version am I connected to?" |
| `get_device` | `wmi/SMS_R_System(<id>)` | "Show device PC-0001." |
| `search_devices` | `wmi/SMS_R_System?$filter=startswith(Name,...)` | "Find devices starting with PC-01 that have a client." |
| `get_device_collections` | `v1.0/Device(<id>)/ResourceCollectionMembership` | "Which collections is device 16777219 in?" |
| `list_collections` | `wmi/SMS_Collection?$filter=...` | "List device collections whose name starts with Test." |
| `get_collection` | `wmi/SMS_Collection` | "When was ABC00012 last refreshed, and on what schedule?" |
| `get_collection_members` | `wmi/SMS_FullCollectionMembership` | "Which devices are in collection ABC00012?" |
| `get_client_status` | `wmi/SMS_G_System_CH_ClientSummary` | "Is the client on device 16777219 healthy, and in which boundary groups?" |
| `list_applications` | `wmi/SMS_ApplicationLatest` | "List applications whose name contains Office." |
| `list_deployments` | `wmi/SMS_DeploymentSummary` | "What is deployed to collection ABC00012?" |
| `get_collection_rules` | `wmi/SMS_Collection('<id>')/CollectionRules`, `wmi/SMS_CollectionDependencies` | "Why is PC-0001 in collection ABC00012, and what else depends on it?" |
| `get_device_hardware` | `wmi/SMS_G_System_COMPUTER_SYSTEM`, `_OPERATING_SYSTEM`, `_PC_BIOS`, `_PROCESSOR`, `_X86_PC_MEMORY`, `_LOGICAL_DISK`, `_WORKSTATION_STATUS` | "What hardware and how much free disk does PC-0001 have?" |
| `get_device_software` | `wmi/SMS_G_System_INSTALLED_SOFTWARE` | "Is Office installed on PC-0001, and which version?" |
| `get_deployment_results` | `wmi/SMS_DeploymentSummary` + `wmi/SMS_AppDeploymentAssetDetails` or `wmi/SMS_SUMDeploymentAssetDetails` | "Which devices failed deployment {GUID}?" (applications and software updates; `resource_id` for one device) |
| `get_deployment` | `wmi/SMS_DeploymentSummary` | "Is deployment ABC20001 required, and what is its deadline?" |
| `get_software_update` | `wmi/SMS_SoftwareUpdate` | "What is KB5031539, and is it superseded?" |
| `get_application` | `wmi/SMS_ApplicationLatest` | "Who created this application, and how many installs failed?" |
| `list_superseded_applications` | `wmi/SMS_ApplicationLatest` | "Which replaced applications are still deployed?" |
| `get_baseline` | `wmi/SMS_ConfigurationBaselineInfo` | "What does this baseline check, and how compliant is it?" |
| `find_devices_by_os_build` | `wmi/SMS_CombinedDeviceResources` | "Which devices are still on build 10.0.19045?" |
| `get_site_maintenance_tasks` | `wmi/SMS_SCI_SQLTask` | "Is the site backup task enabled?" |
| `list_content_status` | `wmi/SMS_ObjectContentExtraInfo` | "Which content failed to distribute?" |
| `get_content_status` | `wmi/SMS_PackageStatusDistPointsSummarizer` | "Which distribution points have package ABC00012?" |
| `get_device_compliance` | `wmi/SMS_G_System_DCMDeploymentState` | "Is this device compliant with its baselines?" |
| `list_noncompliant_baseline_devices` | `wmi/SMS_DCMDeploymentNonCompliantAssetDetails` | "Who fails this baseline, and on which rule?" |
| `list_configuration_items` | `wmi/SMS_ConfigurationItemLatest` | "Which configuration items exist?" |
| `list_queries`, `get_query` | `wmi/SMS_Query` | "What does this saved query select?" |
| `find_devices_by_serial`, `find_devices_by_ip`, `find_devices_by_model` | hardware inventory classes | "Which device has serial X / IP 10.0.0.5 / is a Latitude?" |
| `hardware_model_report`, `software_version_report` | `SMS_G_System_COMPUTER_SYSTEM`, `SMS_G_System_INSTALLED_SOFTWARE` | "How many of each model? Which Chrome versions are in use?" |
| `find_devices_without_software`, `find_devices_without_tpm` | inventory compared with `SMS_CombinedDeviceResources` | "Which PCs lack the antivirus / a TPM?" |
| `list_deployment_types`, `get_application_dependencies` | `wmi/SMS_DeploymentType`, `wmi/SMS_CIRelation` | "What does this application depend on, and what did it replace?" |
| `get_collection_variables` | `wmi/SMS_CollectionSettings` | "Which variables does this collection set?" (names only) |
| `get_device_services`, `get_device_profiles` | `SMS_G_System_SERVICE`, `SMS_G_System_USER_PROFILE` | "Is the spooler running? Whose profiles are on it?" |
| `get_device_defender`, `get_device_bitlocker` | `SMS_G_System_AntimalwareHealthStatus`, `SMS_G_System_ENCRYPTABLE_VOLUME` | "Are signatures current? Is the disk protected?" |
| `get_update_group` | `wmi/SMS_UpdateGroupAssignment`, `wmi/SMS_CIRelation` | "Which updates are in this deployed update group?" |
| `get_distribution_point` | `wmi/SMS_SystemResourceList`, `wmi/SMS_DistributionPoint` | "How much content is on this distribution point?" |
| `get_package`, `get_task_sequence` | `wmi/SMS_Package`, `wmi/SMS_TaskSequencePackage` | **Unverified**. "Show package ABC00012." |
| `get_maintenance_windows`, `get_device_maintenance_windows` | `wmi/SMS_CollectionSettings` | **Unverified**. "When can this device be changed?" |
| `get_device_variables` | `wmi/SMS_MachineSettings` | **Unverified**. "Which variables does this device set?" (names only) |
| `get_user_devices` | `wmi/SMS_CombinedDeviceResources` | "Which devices does CONTOSO\jdoe use?" |
| `list_noncompliant_devices` | `wmi/SMS_UpdateComplianceStatus` (filtered by update) | "Which devices are missing this update?" |
| `get_device_update_compliance` | `wmi/SMS_UpdateComplianceStatus` (always filtered by device) | "Which updates is PC-0001 missing?" |
| `list_task_sequences` | `wmi/SMS_TaskSequencePackage` | "Which task sequences exist?" (no rows seen on the test sites yet) |
| `list_configuration_baselines` | `wmi/SMS_ConfigurationBaselineInfo` | "Which baselines have non-compliant devices?" |
| `list_baseline_assignments` | `wmi/SMS_BaselineAssignment` | "Which baselines are deployed to collection ABC00012?" |
| `list_stale_devices` | `wmi/SMS_CombinedDeviceResources` | "Which clients were not seen for 60 days?" |
| `list_software_updates` | `wmi/SMS_SoftwareUpdate` | "Which updates are missing on the most devices? Is KB5031539 deployed?" |
| `list_update_groups` | `wmi/SMS_AuthorizationList` | "How compliant are our update groups?" |
| `get_update_sync_status` | `wmi/SMS_SUPSyncStatus` | "When did the software update point last sync?" |
| `list_distribution_points` | `wmi/SMS_SystemResourceList` | "Which distribution points exist?" |
| `list_packages` | `wmi/SMS_Package` | "List packages whose name contains Tool." |
| `list_site_systems` | `wmi/SMS_SiteSystemSummarizer` | "Which site systems are unhealthy or low on disk?" |
| `list_component_status` | `wmi/SMS_ComponentSummarizer` | "Which site components report errors or warnings?" |
| `get_fleet_summary` | `wmi/SMS_CombinedDeviceResources` | "How many devices per OS build and client version?" |
| `find_devices_with_software` | `wmi/SMS_G_System_INSTALLED_SOFTWARE` | "Which devices have Chrome installed?" |
| `find_devices_by_mac` | `wmi/SMS_G_System_NETWORK_ADAPTER_CONFIGURATION` | "Which device has MAC 00:15:5D:00:00:01?" |
| `list_devices_low_disk` | `wmi/SMS_G_System_LOGICAL_DISK` | "Which disks have under 10 GB free?" |
| `get_device_network` | `wmi/SMS_G_System_NETWORK_ADAPTER_CONFIGURATION` | "What IP and MAC does PC-0001 have?" |
| `get_device_console_usage` | `wmi/SMS_G_System_SYSTEM_CONSOLE_USAGE` | "Who mostly uses PC-0001?" |
| `get_device_security` | `wmi/SMS_G_System_TPM`, `_ENCRYPTABLE_VOLUME` | "Is the TPM enabled on PC-0001?" |
| `list_users` | `wmi/SMS_R_User` | "Find users named Ivan." |
| `get_user` | `wmi/SMS_R_User` | "Show the account CONTOSO\\jdoe. Is it disabled?" |
| `get_user_collections` | `wmi/SMS_FullCollectionMembership`, `wmi/SMS_Collection` | "Which collections is this user in?" |
| `get_user_deployments` | user collections and `wmi/SMS_DeploymentSummary` | "What is deployed to this user?" |
| `list_unapproved_or_blocked_devices` | `wmi/SMS_CombinedDeviceResources` | "Which clients are blocked or not approved?" |
| `list_auto_deployment_rules` | `wmi/SMS_AutoDeployment` | "Which ADRs failed last run?" |
| `list_update_deployments` | `wmi/SMS_UpdatesAssignment` | "What update deployments target collection ABC00012?" |
| `list_application_deployments` | `wmi/SMS_ApplicationAssignment` | "Which apps are required on collection ABC00012?" |
| `list_security_scopes` | `wmi/SMS_SecuredCategory` | "Which security scopes exist?" |
| `list_alerts` | `wmi/SMS_Alert` | "Any active site alerts?" |
| `list_folders` | `wmi/SMS_ObjectContainerNode` | "Show device collection folders." |
| `list_client_operations` | `wmi/SMS_ClientOperationStatus` | "Which client operations ran on collection ABC00012?" |
| `get_devices` | `wmi/SMS_R_System` | "Show PC-0001, PC-0002 and PC-0003." (up to 50 names) |
| `compare_devices` | device, collections and `wmi/SMS_G_System_INSTALLED_SOFTWARE` | "How do PC-0001 and PC-0002 differ?" |
| `find_duplicate_devices` | `wmi/SMS_CombinedDeviceResources` | "Are there several records with the same name?" |
| `compare_collections` | `wmi/SMS_FullCollectionMembership` | "Who is in ABC00012 but not in ABC00013?" |
| `list_empty_collections` | `wmi/SMS_Collection` | "Which device collections have no members?" |
| `list_unused_applications` | `wmi/SMS_ApplicationLatest` | "Which applications are not deployed?" |
| `list_failed_deployments` | `wmi/SMS_DeploymentSummary` | "Which deployments report errors?" |
| `list_upcoming_deadlines` | `wmi/SMS_ApplicationAssignment`, `wmi/SMS_UpdatesAssignment` | "What is enforced in the next 14 days?" |
| `get_audit_log` | the server's own log file (`SCCM_MCP_AUDIT_LOG_PATH`) | "What was changed through this server today?" |
| `get_device_deployments` | device collections and `wmi/SMS_DeploymentSummary` | "What is deployed to PC-0001?" |
| `get_device_timeline` | device record, client health and inventory | "What happened on PC-0001 recently?" |
| `list_unused_collections` | `wmi/SMS_Collection`, deployments, dependencies, baselines, ADRs | "Which collections does nothing refer to?" |
| `get_site_health` | component, site system, alert and sync status | "Is the site healthy?" |
| `compare_sites` | `wmi/SMS_Site` and fleet counts of every site | "How do the sites differ?" |
| `get_my_permissions`, `list_administrators` | `wmi/SMS_Admin` | **Unverified** (needs Read on Administrative Users). Explains empty results caused by security scopes |
| `get_primary_users` | `wmi/SMS_CombinedDeviceResources` (`PrimaryUser`) | "Who is the primary user of PC-0001?" |

Tools not marked **Unverified** were checked against live sites (`$metadata` and real rows); the
unverified ones are hidden unless `SCCM_MCP_ENABLE_UNVERIFIED=true`.
`get_primary_users` reads the same value as the console's "Primary User(s)" column (it can hold
several users).

ConfigMgr hides objects outside the account's security scopes and answers with an empty list
instead of an error, so an empty result can mean "none" or "not visible to this account".
`get_my_permissions` (needs Read on Administrative Users) helps to tell the two apart.

### Destructive tools (`SCCM_MCP_ENABLE_DESTRUCTIVE=true`, needs write)
| Tools | Route | Notes |
|---|---|---|
| `delete_devices` | `DELETE wmi/SMS_R_System(<id>)` | Verified live. Irreversible. Active clients are refused unless `include_active=true`; with an allow-list only members of allowed collections |
| `cleanup_stale_devices` | the same, for clients unseen for `days` (at least 30) | **Unverified**. Previews one batch of at most `SCCM_MCP_MAX_TARGETS`; skips active clients, recent Active Directory logons and devices outside the allow-list; never touches devices without a client |

Device tools take `device_names` (exact host names) or `resource_ids`. Prefer names: the tool
arguments are what the client shows in its approval dialog.

### Write tools (`SCCM_MCP_ENABLE_WRITE=true`)
Each tool has two steps: call it without `confirmation_token` to get a plan (targets, warnings and a
single-use token; nothing changes), then call it again with the same parameters and the token to
apply. Verified on live sites except where marked.

| Tools | Route | Notes |
|---|---|---|
| `add_collection_members` | `SMS_Collection('<id>')/AdminService.AddMembershipRule` | Direct rules, one call per device |
| `remove_collection_members` | `.../DeleteMembershipRule` | Direct rules only; the plan refuses rule-based members; `destructiveHint=true` |
| `refresh_collection` | `.../RequestRefresh` | Asynchronous membership re-evaluation |
| `create_collection` | `POST wmi/SMS_Collection` | **Unverified**, needs `SCCM_MCP_ENABLE_UNVERIFIED=true`. Empty device collection; needs the Create right on Collection and on the limiting collection |

## Testing against a real site
Full checklist: [docs/VERIFICATION.md](https://github.com/NeroDOC/sccm-mcp/blob/main/docs/VERIFICATION.md).

`SCCM_MCP_INTEGRATION=1 uv run pytest tests/integration` runs read-only checks (set
`SCCM_MCP_TEST_DEVICE_NAME`, `SCCM_MCP_TEST_COLLECTION_ID`). They are skipped by default and in CI.

## Troubleshooting
| Symptom | Fix |
|---|---|
| HTTP 401 | No valid Kerberos ticket / wrong credentials; account must be a ConfigMgr administrative user |
| HTTP 403 | Role/scope/collection scope of the service account is too narrow |
| HTTP 404 | Wrong class name (case-sensitive), object missing, or site version lacks it |
| HTTP 400 on a query | A property name in `client/entities.py` differs on your site - report it with your `$metadata` entity list |
| TLS error | Provide `SCCM_MCP_CA_BUNDLE` (the SMS Provider uses a self-signed cert by default) |
| NTLM fails intermittently | NTLM needs a connection-bound handshake (best effort, unverified); use Kerberos |

## Limitations
- CMG/Entra ID bearer-token auth is not implemented (the Microsoft docs do not describe a
  bearer-token flow; unverified).
- Several tools are not available because of AdminService or rights limits on the test sites; see
  [docs/ROADMAP.md](https://github.com/NeroDOC/sccm-mcp/blob/main/docs/ROADMAP.md).
- Client actions (install/scan triggers) are not implemented: the operation types are undocumented.
- Server-driven paging (`@odata.nextLink`) is not followed; results are bounded with `$top`/`$skip`.

## Roadmap
Full catalogue of read/write/destructive candidates: [docs/ROADMAP.md](https://github.com/NeroDOC/sccm-mcp/blob/main/docs/ROADMAP.md).

Next: collection rules and collection deletion, deployments, bulk cleanup of stale devices, client
actions (once the operation types are known), CMPivot (a POST), an MCPB bundle. Items that need
rights the maintainer's test account lacks are listed there as open for contributions.

## Privacy
No telemetry, no data storage, only your own ConfigMgr site is contacted: see
[PRIVACY.md](https://github.com/NeroDOC/sccm-mcp/blob/main/PRIVACY.md).

## License
MIT - see [LICENSE](LICENSE). Contributions: [CONTRIBUTING.md](https://github.com/NeroDOC/sccm-mcp/blob/main/CONTRIBUTING.md). Accessibility:
[ACCESSIBILITY.md](https://github.com/NeroDOC/sccm-mcp/blob/main/ACCESSIBILITY.md).
