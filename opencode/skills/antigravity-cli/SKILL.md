---
name: antigravity-cli
description: "Antigravity CLI (agy): headless -p and stream-json runs, permissions and settings, MCP and plugins, and saved conversations."
---

# Antigravity CLI (`agy`)

Invoke `agy` from the target workspace directory; saved conversations scope to the working directory and any `--add-dir <path>` flags (resuming by `--conversation <id>` requires the same workspace directories).

- Discover live options before guessing flags or slugs: run `agy --help`, `agy <subcommand> --help`, `agy models`, `agy agents`, and `agy usage --json`.
- **Flags before positional arguments**: `agy` subcommands (such as `mcp add` and `conversations clean|compact`) stop flag parsing at the first positional argument; place flags (`--yes`, `--type`, `--env`, `--header`) **before** `<name>` or `<id...>`.
- **Session cleanup**: after an agent-driven `agy` run completes, interactive sessions with `question` ask whether to delete the session (`agy conversations clean --yes <conversation_id>`); subagents without `question` keep the session and return `<conversation_id>` in their report to the parent session.

## Headless runs (`agy -p`)

Use headless print mode (`-p`, `--print`, `--prompt`) for non-interactive runs and automation.

- **Modes and permissions**:
  - Set execution mode with `--mode <accept-edits|auto|plan>` (`agentMode` in `settings.json`; `""` selects `default`), and enable OS containment separately with `--sandbox` (`enableTerminalSandbox`).
  - Omitting `--mode` uses `agentMode` from `settings.json` and defaults to `auto` when unset and supported (requires an OS terminal sandbox / Linux user namespaces and a personal account); otherwise `agy` falls back to `default` (with a `stderr` warning).
  - `auto` approves workspace writes, outside-workspace reads, outside-workspace edits inside Git repos, sandboxed commands, and safe reversible commands, while soft-denying MCP/web tools, risky unsandboxed commands, and overwriting outside-workspace files outside a repo.
  - `default` approves in-workspace `read_file` but soft-denies commands, writes, MCP/web tools, and outside-workspace reads. `toolPermission: "strict"` soft-denies every tool in `-p` mode across all execution modes.
  - Any soft-denied tool prints a `stderr` notice, populates `denied_actions` in JSON output, may return an empty response, and still exits `0`.
  - Pass `--dangerously-skip-permissions` for trusted headless runs that need reliable file access, commands, or MCP/web tools (especially when `auto` is unavailable). For scoped automation, configure `permissions.allow` in `~/.gemini/antigravity-cli/settings.json` or `--settings` (e.g. `read_file(*)`, `command(git)`, `command(regex:npm run (test|lint))`, `write_file(/tmp/out)`, `mcp(server/*)`).
- **I/O and errors**:
  - `stdout` receives only the response or JSON; diagnostics, progress, and soft-deny notices go to `stderr`.
  - Close `stdin` (`</dev/null`) when not piping input, because `-p` reads `stdin`.
  - Headless runs reuse cached credentials from an interactive `agy` login; unauthenticated non-TTY runs fail with `authentication required`.
  - Pin `--model <slug>` (from `agy models`): unlike the TUI, headless mode exits `1` (`status: "ERROR"`) on an unknown model instead of falling back.
  - Set a deadline with `--print-timeout <duration>` (`0s` waits indefinitely), and pass `--disable-slash-commands` to send prompts beginning with `/` literally.

### Output formats and structured output

- `--output-format json`: single-line JSON envelope with `conversation_id`, `status` (`SUCCESS`, `ERROR`, etc.), `response`, `error`, `denied_actions`, `duration_seconds`, `num_turns`, `structured_output`, `json_schema`, and `usage` (`input_tokens`, `output_tokens`, `thinking_tokens`, `cache_read_tokens`, `total_tokens`).
- `--output-format stream-json`: NDJSON stream (`init` once → `step_update` per step/delta → `result` once per turn):
  - `init`: `conversation_id`, `init` (`cwd`, `tools`, `permission_mode`, optional `model`, `agent`, `json_schema`).
  - `step_update`: `step_update` (`conversation_id`, `step_index`, `state` `ACTIVE|DONE`, `step_type` `user_input|agent_response|tool|checkpoint`, `text_delta`, `tool_name`, `tool_info`, `subagent_info`, `usage`).
  - `result`: `result` (same envelope fields as `--output-format json`).
- `--json-schema`: pass an inline JSON Schema string, a `.json` file path, or a primitive (`string`, `number`, `integer`, `boolean`) alongside `--output-format json` or `stream-json`; read the parsed value from `.structured_output` (or `.result.structured_output` in `stream-json`).

### Multi-turn streaming (`--input-format stream-json`)

- Always pair `--input-format stream-json` with `--output-format stream-json` and send prompts via `stdin` (CLI prompt flags are ignored).
- Send one JSON object per line: `{"event":"user","message":{"content":"<prompt>"}}` (`content` also accepts `[{"type":"text","text":"<prompt>"}]`; non-`text` blocks abort with exit `1`).
- Wait for the turn's `"event":"result"` line before writing the next prompt, and close `stdin` when done so the process exits `0`.
- `result.response` is per-turn, while `result.num_turns`, `result.usage`, and `result.duration_seconds` are **cumulative across the session**.
- Run CLI-handled slash commands (such as `/model` or `/usage`) as separate `agy -p /model` commands; sending them into `stream-json` stdin returns an `ERROR` result and aborts with exit `2`.

## Configuration, rules, and subcommand gotchas

- **User settings**: `~/.gemini/antigravity-cli/settings.json` (`keybindings.json` in the same directory); pass `--settings '<json-or-path>'` for one-session overrides without editing disk.
- **MCP config**: `~/.gemini/config/mcp_config.json` (global), `<workspace>/.agents/mcp_config.json` (workspace), and `plugins/<name>/mcp_config.json` (plugin-scoped).
  Legacy HTTP+SSE (`/sse`) transport is unsupported; use Streamable HTTP (typically `/mcp`) or a `stdio` bridge such as `mcp-remote`.
  In `agy mcp add`, use `--` before commands or arguments starting with `-`; `http`/`https` URLs auto-detect `http`.
- **Workspace rules**: `GEMINI.md`, `AGENTS.md`, and `.agents/rules/*.md` are discovered hierarchically from the working directory up to the repository root.
- **Plugins**: manage via `agy plugin` (`list --json`, `install`, `uninstall`, `enable`, `disable`, `validate --strict`, `import`) and leave `~/.gemini/config/config.json` untouched; plugin directories live under `~/.gemini/config/plugins/<name>/` and `<workspace>/.agents/plugins/<name>/` (with `hooks.json` at the plugin root).
- **Conversations (`agy conversations`)**:
  - Both `clean` and `compact` (including `--undo` and `--delete-backups`) require `--yes` (`-y`) before positional IDs in non-interactive shells unless `--dry-run` is passed.
  - `clean`: rule filters (`--older-than`, `--keep-recent`, `--min-size`) and explicit IDs are mutually exclusive.
  - `compact`: shrinks idle DBs (`>= 10 MB`, untouched `>= 10m`; explicit `<id...>` arguments bypass the `10 MB` threshold) and stores restorable backups under `~/.gemini/antigravity-cli/conversations_precompact/`.
