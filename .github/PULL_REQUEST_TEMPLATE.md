## What and why

## Checklist
- [ ] Conventional Commit title (`feat:`, `fix:`, ...)
- [ ] `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest` pass
- [ ] Tests added/updated (mocked HTTP; no real hostnames or credentials in fixtures)
- [ ] Any new AdminService endpoint is cited (Microsoft Learn URL) or marked **unverified** and gated
- [ ] New write/destructive behaviour goes through `OperationRunner` (plan -> token -> apply)
- [ ] `CHANGELOG.md` and docs updated
