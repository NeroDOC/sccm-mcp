# Privacy Policy

`sccm-mcp` is open-source software that you run yourself. The maintainer operates no service for it
and receives no data from it.

## What the server does with data
- **Connects only to your ConfigMgr site.** The one outbound destination is the AdminService URL you
  configure (`SCCM_MCP_SERVER`, or the sites in `SCCM_MCP_CONFIG`). Nothing else is contacted.
- **No telemetry.** No analytics, crash reporting, update checks or phone-home of any kind. (The
  MCP SDK depends on the OpenTelemetry API, which does nothing unless you configure an exporter.)
- **No data storage.** Results from ConfigMgr are returned to the MCP client and are not cached or
  written to disk by the server. Plan tokens for write/destructive calls live in memory only and are
  lost on restart.
- **Credentials.** The server uses the Kerberos/NTLM identity of the account it runs under, or the
  username and password you put in its environment. They are sent only to your AdminService and are
  redacted from logs and the audit log.
- **Audit log.** Audit entries (timestamp, tool, parameters, targets, outcome) go to stderr or to the
  file in `SCCM_MCP_AUDIT_LOG_PATH`, on your machine. Secrets are redacted. You control retention. The
  `get_audit_log` tool returns entries from that file to the MCP client; disable it with
  `SCCM_MCP_DISABLED_TOOLS=get_audit_log` if the model must not see them.
- **Demo mode** uses fictional in-memory data and makes no network connections.

## What you should know
- Whatever a tool returns (device names, user names, inventory, and so on) is passed by your MCP
  client to the language model you use. It is then handled under that provider's privacy terms, not
  this one. Limit what the server's account can see (ConfigMgr security scopes) to what you are willing to
  share with that model.
- Data in ConfigMgr can identify people (user names, device ownership). As the operator, you are
  responsible for lawful use under your organisation's policies and applicable law (for example GDPR).

## Contact
Questions: open an issue at <https://github.com/NeroDOC/sccm-mcp/issues>. Security reports: see
[SECURITY.md](SECURITY.md).
