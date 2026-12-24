# Accessibility

`sccm-mcp` is a server with no user interface of its own. You use it through an MCP client, so
keyboard navigation, screen reader support, contrast and text size depend on that client.

## What the project controls

- Tool results are structured text (JSON). No information is conveyed only by colour or images.
- Changes are previewed as text (the plan) before they are applied.
- Errors are returned as text messages.
- The documentation is Markdown.

## Known limitations

- The project has not been tested with screen readers and claims no conformance to WCAG or any
  other accessibility standard.
- Large results can be long to listen to; ask your client for fewer rows or a summary.
- Documentation and messages are in English only.

## Reporting a barrier

[Open an issue](https://github.com/NeroDOC/sccm-mcp/issues) and say which MCP client and assistive
technology you use, what you tried to do and what got in the way. Do not include data from your
ConfigMgr site.
