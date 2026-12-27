# Security Policy

## Reporting a vulnerability
Please use GitHub's **private vulnerability reporting** for this repository
(Security tab -> "Report a vulnerability"). Do not open public issues for vulnerabilities.
Include the version, configuration (without secrets) and reproduction steps. We aim to acknowledge
within 5 working days.

## Threat model

| Tier | Can | Cannot |
|---|---|---|
| `read` (default) | Issue GET requests to the AdminService and return bounded, shaped results. | Send any non-GET request: the `ReadClient` has no write methods and its httpx client rejects non-GET requests; no write client object exists unless the write tier is enabled. |
| `write` (`SCCM_MCP_ENABLE_WRITE`) | Reversible, low-blast-radius changes, only in two steps (plan, then the same call with a single-use token), within allow-lists and limits. | Delete objects, create/modify deployments, run scripts, touch built-in collections (unless explicitly allow-listed by ID). Removing devices from a collection is write-tier but annotated as destructive. |
| `destructive` (`..._DESTRUCTIVE`, needs write) | Irreversible deletions. Today: `delete_devices` (device records), same two-step gate, refuses active clients unless asked. Planned: collections, rules, deployments. | Run arbitrary PowerShell (out of scope), change site configuration. |

## Trust assumptions
- The operating system account / Kerberos identity running the server is trusted; the server can do
  whatever that ConfigMgr account's roles allow. Use **separate least-privilege service accounts per
  tier** (see README).
- The MCP client/host is trusted to show tool calls to the human. Tool annotations are hints only.
- stdio transport is local-only and opens no port. The streamable-http transport requires a shared
  bearer token (`SCCM_MCP_HTTP_TOKEN`) on every request. It is one secret for all clients, sent in
  clear text: it does not identify users, and it does not stop software that can read your files.
  The server binds to loopback by default and refuses other addresses unless
  `SCCM_MCP_ALLOW_REMOTE_HTTP=true`; if you expose it, put a reverse proxy with TLS in front.
  In that mode requests carrying an `Origin` not listed in `SCCM_MCP_HTTP_ALLOWED_ORIGINS` are
  refused; checking `Host` is the proxy's job. All tool calls are rate limited
  (`SCCM_MCP_CALL_RATE_PER_MINUTE`).
- The AdminService TLS certificate is verified by default. Disabling verification is explicit,
  logged loudly, and for labs only.

## Prompt injection
Everything returned by ConfigMgr (device/collection names, comments, descriptions, user names) is
**untrusted input to the LLM** and may contain instructions written by an attacker. Mitigations:
- Tool results are returned as plain data; they never alter server behaviour or configuration.
- Write targets are never taken from free text: they come only from IDs/names that the server
  resolves and shows in the plan, and a confirmation token binds the exact plan (hash of tool,
  parameters and resolved targets). If anything differs at apply time the call is refused.
- Write and destructive tools take device **names or IDs** that the server resolves and shows in the
  plan; the arguments are what the client shows in its approval dialog.
- Server instructions tell the model to treat tool output as data. This reduces but cannot
  eliminate risk; keep a human in the loop for write/destructive calls.

## Demo mode
Demo mode turns the write, destructive and unverified tiers on by default, since the site is
fictional and in memory; each can still be switched off explicitly.
`SCCM_MCP_DEMO=true` / `--demo`, and a start with no connection setting at all, replace the HTTP
transport with an in-memory fake: no network connection is opened and no credentials are used.
Tiers, limits, tokens and audit behave as usual. A server that is meant to be real but lost its
`SCCM_MCP_SERVER` would run the demo, so demo mode logs a warning and tells the model that the data
is fictional; set `SCCM_MCP_DEMO=false` to make a missing server a startup error instead. Partial
connection settings (credentials without a server) are always an error.

## Other controls
OData injection prevention (typed clauses, allow-listed fields, strict value charset, capped `$top`),
secrets never logged or returned (`SecretStr`, audit redaction), logs on stderr only (stdout is the
MCP channel), append-only JSONL audit log of every write/destructive call, rate and concurrency
limits, no redirects followed, retries only for idempotent GETs.
