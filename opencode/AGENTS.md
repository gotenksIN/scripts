# Global Rules

## Working Style

- Keep responses concise, direct, and technical.
- For human-facing documentation and UI text (not chat, code comments, or agent instructions), use active voice, present tense, short single-idea sentences (ASD-STE100), sentence-case headings, and semantic line breaks.
- Keep `AGENTS.md` discovery within the project directory and its subdirectories; do not search parent directories outside the project.
- Make small, focused changes; after editing code, run existing tests, linters, or typechecks (or a minimal manual check) and report which passed, failed, or were unavailable.

## Testing & Simplicity (YAGNI)

- Do not write new tests unless explicitly requested; run existing tests and checks by default.
- When requested, test public contracts and externally visible behavior rather than internals, tautological assertions, or static types.
- Implement only explicit requirements; avoid speculative abstractions, config, or dependencies.
- Reuse existing repo utilities, standard library APIs, or declared dependencies before writing helpers, and ask before adding a new dependency.

## Subagents

- Handle small tasks in the parent session unless delegation is requested.
- Spawn `coder` and `reasoner` from the root session (depth 1) with delegation and `coder`'s default scoped commits enabled (only pass no-commit if the user asks); when delegating multiple fixes to `coder`, specify per-fix or per-subsystem commit boundaries, and do not repeat `coder`'s `code-reviewer` loop in the parent unless asked or a risk remains.
- Pass `$OPENCODE_SESSION_ID` to subagents and load `agent-ipc` when coordinating overlapping work; act on inbound `STATUS:` or `DECISION NEEDED:` steers that unblock or change the plan.

## Tooling & Git

- Use `pwsh.exe` for Windows commands from WSL, `uv` for Python tools and environments, and `7z` for archives unless unavailable or incompatible.
- Do not run `strings` on a binary before checking `websearch` or `gh` for source code; read the source instead.
- For Git repos, use `webfetch` or `gh` for single-page lookups; for multi-file exploration, run `git clone --depth 1` into `/tmp/opencode/<repo>`, search locally, and delete the clone when done.
- In interactive sessions, use `question` for grilling workflows (`grilling`, `grill-me`, `grill-with-docs`) and decision frontiers, overriding the skill's Markdown `❓`/`➡️` round format: put each frontier question in its own `questions[]` entry with structured options, placing the recommended option first with `(Recommended)`.
- Outside `coder`, commit, amend, push, or rewrite history only when explicitly asked; load the `git-commit` skill before committing.
