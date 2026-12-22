# Global Rules

## Working Style

- Keep responses concise, direct, and technical.
- For human-facing documentation and UI text (not chat, code comments, or agent instructions), use active voice, present tense, short single-idea sentences (ASD-STE100), sentence-case headings, and semantic line breaks.
- Make small, focused changes; after editing code, run existing tests, linters, or typechecks (or a minimal manual check) and report which passed, failed, or were unavailable.
- Before modifying a shared type, schema, config key, or function signature, trace callers, callees, and connascent counterparts (serializers, tests, docs, env templates) to account for ripple effects; reuse canonical domain names rather than introducing aliases.

## Testing & Simplicity (YAGNI)

- Do not write new tests unless explicitly requested; run existing tests and checks by default.
- When requested, test public contracts across positive flows, boundary values (0/1/empty/null/N-1/N/N+1/max), true/false decision branches, and I/O timeout/rollback paths rather than internals, tautological assertions, or static types.
- Implement only explicit requirements; avoid speculative abstractions, config, or dependencies.
- Reuse existing repo utilities, standard library APIs, or declared dependencies before writing helpers, and ask before adding a new dependency.

## Subagent Roles

When a skill references generic agent roles, map them to built-in subagents via `invoke_subagent` with these explicit `Model` values (do not use `flash`):

- Fast read-only discovery: `research` with `Gemini Helium (Medium)` (use `self` when shell, `gh`, or `git log` access is required).
- Strong reasoning / verification: `research` with `Gemini Carbon (Medium)`.
- Implementation: `self` with `Gemini Helium (High)`.
- Independent read-only review: `research` (with diff passed inline) or `self` (read-only instructions) with `Gemini Neon (High)`.

## Tooling & Git

- Use `pwsh.exe` for Windows commands from WSL, `uv` for Python tools and environments, and `7z` for archives unless unavailable or incompatible.
- Do not run `strings` on a binary before checking `search_web` or `gh` for source code; read the source instead.
- For Git repos, use `gh` or `curl` for single-page lookups; for multi-file exploration, run `git clone --depth 1` into `/tmp/antigravity/<repo>`, search locally, and delete the clone when done.
- Create a small, per-task scoped local commit after checks pass (unless asked not to commit); amend, rewrite history, or push only when explicitly authorized (including upfront authorization for long tasks), and execute them directly when asked. Before committing, run full `git status`, `git diff`, and `git log -10` to inspect staged changes and match repository commit conventions.
