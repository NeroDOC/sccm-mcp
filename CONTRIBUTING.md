# Contributing

Thanks for helping! This server can change production infrastructure, so the bar for the write
and destructive tiers is deliberately high.

## Setup
```bash
uv sync
uv run pre-commit install
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

## Rules
- **No invented endpoints.** Every AdminService route/entity/property must cite Microsoft Learn
  or an `$metadata` dump. If it cannot be verified, mark it `unverified`, gate it behind
  `SCCM_MCP_ENABLE_UNVERIFIED`, and document it in `docs/DECISIONS.md`.
- **Tiers are structural.** Read tools only hold a `Reader` (GET-only). Write/destructive tools
  live in `tools/write.py` / `tools/destructive.py` and must go through `OperationRunner`
  as one two-step tool (no token: plan; with the token: apply -> read-back -> audit), declared with a literal name, title, annotations and docstring. Never add a tool that both reads
  and writes.
- **OData:** build queries only via `client/odata.py`; never concatenate raw input.
- **Tests:** mocked HTTP (`respx`) with anonymised fixtures. Use `example.com` / `contoso`; never
  real hostnames, domains, users or secrets.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:` ...);
  breaking changes use `!` and a `BREAKING CHANGE:` footer. Update `CHANGELOG.md` for
  user-visible changes and bump the version (SemVer; `0.x` breaking => minor).
- Integration tests against a real site must be skipped unless `SCCM_MCP_INTEGRATION=1` and may
  only touch a dedicated test collection.
