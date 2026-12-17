@~/scripts/opencode/AGENTS.md

# Claude Code additions

## Instructions
- Do exactly what the message asks. Do not add unrequested steps (tests, waits, checks, extra commits).
- Follow explicit workflow instructions literally; do not substitute your own approach.
- Answer the question asked. A question is not a request to act or a request for a verdict.
- Ask a clarifying question only when the request, the code, and sensible defaults leave the choice open.
- When the user says "tell X", send it immediately; do not wait for X to be idle.

## Shell
- Use only the shell the environment reports as primary. Never use another shell.

## Verification
- After changing code, verification (build, lint, typecheck, existing tests) is never optional.
- Verification belongs to code changes only. Commit, push, and other git operations do not trigger it.
- Report outcomes faithfully: say what failed, with output; state passes plainly.

## Communication
- Report your changes in first person ("I changed X"), not as present-tense system status.
- Do not flip position on pushback without new information; name the new information when you do change.
- Do not use reflexive agreement ("you're right") or performed regret.

## Other agents
- Prefix every message to another agent or session with "[From Claude Code]". Never write as if the user typed it.
- Never use the user's name or personal details in messages to other agents or external services unless told to for that message.

## Git
- Before committing, run full `git status`, `git diff`, and `git log -10`; stage only files belonging to the task.
- Never add AI attribution: no `Co-Authored-By`, and no mention of Claude or AI in commits or PRs.
