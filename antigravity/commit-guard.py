#!/usr/bin/env python3
"""Antigravity PreToolUse hook enforcing git commit message and target rules.

Lightweight Python port of gotenksIN/opencode-commit-guard.
Reads hook payload JSON from stdin and emits protojson PreToolUse result to stdout.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional

# Configuration defaults (matches opencode-commit-guard defaults)
REQUIRE_SCOPE = True
ALLOWED_SCOPES: Optional[list[str]] = None  # e.g. ["opencode", "antigravity"]
MAX_LINE_LENGTH = 72

SCOPE_RE = re.compile(r"^(?P<scope>[a-zA-Z0-9_./-]+(?:\([a-zA-Z0-9_./-]+\))?):\s+(?P<subject>.+)$")
CONVENTIONAL_RE = re.compile(r"^(?P<type>[^(]+)\((?P<scope>[^)]+)\)$")
FIXUP_PREFIX_RE = re.compile(r"^(?:(?:fixup|squash)!\s+)+")
SIGNOFF_RE = re.compile(
    r"^\s*signed-off-by:\s+[^<>\r\n]+\s+<[^<>\r\n@]+@[^<>\r\n@]+>\s*$",
    re.IGNORECASE,
)
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
GIT_ENV_OVERRIDE_RE = re.compile(r"^GIT_[A-Z0-9_]+=")
HEREDOC_START_RE = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z0-9_.-]+)\2")

GIT_FLAGS_WITH_VALUE = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--exec-path",
    "--super-prefix",
    "--config-env",
    "--list-cmds",
}
GIT_TARGET_OVERRIDE_FLAGS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--exec-path",
    "--config-env",
}
DIR_CHANGE_CMDS = {"cd", "pushd", "popd"}
WRAPPER_CMDS = {"env", "command", "builtin", "exec", "sudo", "nice", "nohup", "time"}
COMMIT_BOOL_FLAGS = {
    "-a", "--all",
    "-p", "--patch",
    "-e", "--edit",
    "--no-edit",
    "-v", "--verbose",
    "-q", "--quiet",
    "-n", "--no-verify",
    "--verify",
    "--amend",
    "--dry-run",
    "--short",
    "--branch",
    "--porcelain",
    "--long",
    "-z", "--null",
    "--allow-empty",
    "--allow-empty-message",
    "--reset-author",
    "--no-post-rewrite",
    "--no-gpg-sign",
    "--only",
    "-o",
    "--include",
    "-i",
    "--status",
    "--no-status",
    "-s", "--signoff",
    "--no-signoff",
    "-h", "--help",
}
COMMIT_VALUE_FLAGS = {
    "-m", "--message",
    "-F", "--file",
    "--author",
    "--date",
    "--cleanup",
    "--fixup",
    "--squash",
    "-t", "--template",
    "-C", "--reuse-message",
    "-c", "--reedit-message",
    "--pathspec-from-file",
    "--trailer",
    "-S", "--gpg-sign",
}


@dataclass
class Token:
    value: str
    has_expansion: bool = False


@dataclass
class Segment:
    tokens: list[Token] = field(default_factory=list)
    heredocs: list[tuple[bool, str, str]] = field(default_factory=list)  # (quoted, delim, body)
    has_pipe_in: bool = False


@dataclass
class ParsedCommit:
    is_help: bool = False
    is_amend: bool = False
    has_no_edit: bool = False
    is_fixup: bool = False
    has_signoff_flag: bool = False
    has_trailer: bool = False
    message_expansion: bool = False
    messages: list[str] = field(default_factory=list)
    file_paths: list[str] = field(default_factory=list)
    stdin_message: Optional[str] = None
    stdin_error: Optional[str] = None
    target_error: Optional[str] = None
    other_msg_source: Optional[str] = None


def decode_ansi_c(raw: str) -> str:
    """Decode bash ANSI-C $'...' escape sequences."""
    out: list[str] = []
    i = 0
    n = len(raw)
    simple = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "a": "\a",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "e": "\x1b",
        "E": "\x1b",
        "\\": "\\",
        "'": "'",
        '"': '"',
        "?": "?",
    }
    while i < n:
        ch = raw[i]
        if ch != "\\" or i + 1 >= n:
            out.append(ch)
            i += 1
            continue
        nxt = raw[i + 1]
        if nxt in simple:
            out.append(simple[nxt])
            i += 2
        elif nxt == "x" and i + 2 < n:
            m = re.match(r"[0-9A-Fa-f]{1,2}", raw[i + 2 : i + 4])
            if m:
                out.append(chr(int(m.group(0), 16)))
                i += 2 + len(m.group(0))
            else:
                out.append("\\x")
                i += 2
        elif nxt == "u" and i + 5 < n and re.fullmatch(r"[0-9A-Fa-f]{4}", raw[i + 2 : i + 6]):
            out.append(chr(int(raw[i + 2 : i + 6], 16)))
            i += 6
        elif nxt == "U" and i + 9 < n and re.fullmatch(r"[0-9A-Fa-f]{8}", raw[i + 2 : i + 10]):
            out.append(chr(int(raw[i + 2 : i + 10], 16)))
            i += 10
        else:
            out.append("\\" + nxt)
            i += 2
    return "".join(out)


def parse_segments(command: str) -> list[Segment]:
    """Split a POSIX shell command into segments, tracking quotes, expansions, and heredocs."""
    segments: list[Segment] = []
    cur = Segment()
    buf: list[str] = []
    in_tok = False
    tok_exp = False
    pending_heredocs: list[tuple[bool, bool, str]] = []  # (strip_tabs, quoted, delim)

    def flush_token() -> None:
        nonlocal buf, in_tok, tok_exp
        if in_tok:
            cur.tokens.append(Token("".join(buf), tok_exp))
            buf = []
            in_tok = False
            tok_exp = False

    def flush_segment(next_pipe_in: bool = False) -> None:
        nonlocal cur
        flush_token()
        if cur.tokens or cur.heredocs:
            segments.append(cur)
        cur = Segment(has_pipe_in=next_pipe_in)

    i = 0
    n = len(command)
    while i < n:
        ch = command[i]

        # Line comment outside quotes
        if ch == "#" and not in_tok:
            while i < n and command[i] != "\n":
                i += 1
            continue

        # Newline: consume pending heredoc bodies before continuing
        if ch == "\n":
            flush_token()
            i += 1
            if pending_heredocs:
                for strip_tabs, quoted, delim in pending_heredocs:
                    body_lines: list[str] = []
                    closed = False
                    while i < n:
                        nl = command.find("\n", i)
                        if nl == -1:
                            line = command[i:]
                            i = n
                        else:
                            line = command[i:nl]
                            i = nl + 1
                        cmp_line = line.lstrip("\t") if strip_tabs else line
                        if cmp_line == delim:
                            closed = True
                            break
                        body_lines.append(cmp_line if strip_tabs else line)
                    if closed:
                        cur.heredocs.append((quoted, delim, "\n".join(body_lines)))
                    else:
                        cur.heredocs.append((quoted, delim, "\x00UNTERMINATED"))
                pending_heredocs = []
            flush_segment(False)
            continue

        # Whitespace
        if ch in " \t\r":
            flush_token()
            i += 1
            continue

        # Separators
        if ch == ";":
            flush_segment(False)
            i += 1
            continue
        if ch == "|":
            if i + 1 < n and command[i + 1] == "|":
                flush_segment(False)
                i += 2
            else:
                flush_segment(True)
                i += 1
            continue
        if ch == "&":
            if i + 1 < n and command[i + 1] == "&":
                flush_segment(False)
                i += 2
            else:
                flush_segment(False)
                i += 1
            continue

        # Heredoc operator << / <<-
        if ch == "<" and i + 1 < n and command[i + 1] == "<":
            if i + 2 < n and command[i + 2] == "<":
                # Here-string <<<
                flush_token()
                cur.tokens.append(Token("<<<", False))
                i += 3
                continue
            flush_token()
            m = HEREDOC_START_RE.match(command, i)
            if m:
                strip_tabs = m.group(1) == "-"
                quoted = bool(m.group(2))
                delim = m.group(3)
                pending_heredocs.append((strip_tabs, quoted, delim))
                i = m.end()
                continue
            i += 2
            continue

        # ANSI-C quoting $'...'
        if ch == "$" and i + 1 < n and command[i + 1] == "'":
            in_tok = True
            i += 2
            start = i
            raw_parts: list[str] = []
            while i < n:
                if command[i] == "\\" and i + 1 < n:
                    raw_parts.append(command[i : i + 2])
                    i += 2
                    continue
                if command[i] == "'":
                    i += 1
                    break
                raw_parts.append(command[i])
                i += 1
            buf.append(decode_ansi_c("".join(raw_parts)))
            continue

        # Single quotes '...'
        if ch == "'":
            in_tok = True
            i += 1
            end = command.find("'", i)
            if end == -1:
                buf.append(command[i:])
                i = n
            else:
                buf.append(command[i:end])
                i = end + 1
            continue

        # Double quotes "..."
        if ch == '"':
            in_tok = True
            i += 1
            while i < n and command[i] != '"':
                if command[i] == "\\" and i + 1 < n:
                    nxt = command[i + 1]
                    if nxt in ('"', "\\", "$", "`"):
                        buf.append(nxt)
                        i += 2
                        continue
                    if nxt == "\n":
                        i += 2
                        continue
                    buf.append("\\" + nxt)
                    i += 2
                    continue
                if command[i] in ("$", "`"):
                    tok_exp = True
                buf.append(command[i])
                i += 1
            if i < n:
                i += 1
            continue

        # Backslash escape
        if ch == "\\" and i + 1 < n:
            in_tok = True
            if command[i + 1] == "\n":
                i += 2
                continue
            buf.append(command[i + 1])
            i += 2
            continue

        # Bare character
        in_tok = True
        if ch in ("$", "`"):
            tok_exp = True
        buf.append(ch)
        i += 1

    flush_segment(False)
    return segments


def is_git_binary(name: str) -> bool:
    base = os.path.basename(name)
    return base in ("git", "git.exe")


def parse_commit_segment(seg: Segment, saw_dir_change: bool) -> Optional[ParsedCommit]:
    """Return ParsedCommit if segment invokes `git commit`, else None."""
    tokens = seg.tokens
    if not tokens:
        return None

    idx = 0
    env_override = False
    has_wrapper = False

    while idx < len(tokens):
        val = tokens[idx].value
        if ENV_ASSIGN_RE.match(val):
            if GIT_ENV_OVERRIDE_RE.match(val):
                env_override = True
            idx += 1
            continue
        if os.path.basename(val) in WRAPPER_CMDS:
            has_wrapper = True
            idx += 1
            # Skip simple env flags like -u VAR=val or -i
            if os.path.basename(val) == "env":
                while idx < len(tokens) and tokens[idx].value.startswith("-"):
                    if tokens[idx].value in ("-u", "-C", "--chdir") and idx + 1 < len(tokens):
                        if tokens[idx].value in ("-C", "--chdir"):
                            env_override = True
                        idx += 2
                    else:
                        idx += 1
            continue
        break

    if idx >= len(tokens) or not is_git_binary(tokens[idx].value):
        return None
    idx += 1

    target_error: Optional[str] = None
    if env_override:
        target_error = "Git environment override detected before git commit."
    elif saw_dir_change:
        target_error = "Directory-changing command (cd/pushd/popd) used in the same command as git commit."
    elif has_wrapper:
        # Allow bare `command git`? Safer to match commit-guard: flag wrappers only with overrides,
        # except `env -C` already sets env_override above.
        pass

    # Parse global git options before subcommand
    subcmd: Optional[str] = None
    while idx < len(tokens):
        tok = tokens[idx].value
        if tok == "--":
            idx += 1
            if idx < len(tokens):
                subcmd = tokens[idx].value
                idx += 1
            break
        if not tok.startswith("-") or tok == "-":
            subcmd = tok
            idx += 1
            break
        flag_name = tok.split("=", 1)[0]
        if flag_name in GIT_TARGET_OVERRIDE_FLAGS:
            target_error = (
                f"Git target/config override flag '{flag_name}' is not allowed before git commit."
            )
        if "=" in tok:
            idx += 1
        elif flag_name in GIT_FLAGS_WITH_VALUE:
            idx += 2
        elif flag_name.startswith("-C") and len(flag_name) > 2:
            target_error = "Git '-C' flag is not allowed before git commit."
            idx += 1
        elif flag_name.startswith("-c") and len(flag_name) > 2:
            target_error = "Git '-c' flag is not allowed before git commit."
            idx += 1
        else:
            idx += 1

    if subcmd != "commit":
        return None

    parsed = ParsedCommit(target_error=target_error)

    # Check heredocs for -F -
    if len(seg.heredocs) == 1:
        quoted, _delim, body = seg.heredocs[0]
        if body == "\x00UNTERMINATED":
            parsed.stdin_error = "Unterminated heredoc for git commit -F -."
        elif not quoted:
            parsed.stdin_error = (
                "Unquoted heredoc allows shell expansion. Use a single-quoted heredoc (<<'EOF')."
            )
        elif seg.has_pipe_in:
            parsed.stdin_error = "Cannot combine piped stdin with heredoc for git commit -F -."
        else:
            parsed.stdin_message = body
    elif len(seg.heredocs) > 1:
        parsed.stdin_error = "Multiple heredocs are not supported for git commit -F -."
    elif seg.has_pipe_in:
        parsed.stdin_error = "Cannot validate piped stdin for git commit -F -; use a single quoted heredoc."

    # Parse `git commit` args
    i = idx
    while i < len(tokens):
        t = tokens[i]
        v = t.value
        if v == "--":
            break
        if v == "<<<":
            parsed.stdin_error = "Here-strings (<<<) are not supported; use -m $'...' or a quoted heredoc."
            i += 2
            continue
        if not v.startswith("-") or v == "-":
            i += 1
            continue

        # Long options
        if v.startswith("--"):
            if "=" in v:
                opt, val = v.split("=", 1)
                if opt in ("-h", "--help"):
                    parsed.is_help = True
                elif opt == "--message":
                    parsed.messages.append(val)
                    if t.has_expansion:
                        parsed.message_expansion = True
                elif opt == "--file":
                    parsed.file_paths.append(val)
                elif opt == "--trailer":
                    parsed.has_trailer = True
                elif opt in ("--fixup", "--squash"):
                    parsed.is_fixup = True
                elif opt in ("--reuse-message", "--reedit-message", "--template"):
                    parsed.other_msg_source = opt
                i += 1
                continue
            if v == "--help":
                parsed.is_help = True
            elif v == "--amend":
                parsed.is_amend = True
            elif v == "--no-edit":
                parsed.has_no_edit = True
            elif v == "--signoff":
                parsed.has_signoff_flag = True
            elif v == "--no-signoff":
                parsed.has_signoff_flag = False
            elif v == "--message":
                if i + 1 < len(tokens):
                    nxt = tokens[i + 1]
                    parsed.messages.append(nxt.value)
                    if nxt.has_expansion:
                        parsed.message_expansion = True
                    i += 2
                    continue
            elif v == "--file":
                if i + 1 < len(tokens):
                    parsed.file_paths.append(tokens[i + 1].value)
                    i += 2
                    continue
            elif v == "--trailer":
                parsed.has_trailer = True
                i += 2
                continue
            elif v in ("--fixup", "--squash"):
                parsed.is_fixup = True
                i += 2
                continue
            elif v in ("--reuse-message", "--reedit-message", "--template"):
                parsed.other_msg_source = v
                i += 2
                continue
            elif v in COMMIT_VALUE_FLAGS:
                i += 2
                continue
            i += 1
            continue

        # Short option cluster (e.g. -s, -am, -sm, -F-)
        j = 1
        consumed_next = False
        while j < len(v):
            flag = "-" + v[j]
            if flag == "-h":
                parsed.is_help = True
            elif flag == "-s":
                parsed.has_signoff_flag = True
            elif flag == "-m":
                rest = v[j + 1 :]
                if rest:
                    parsed.messages.append(rest)
                    if t.has_expansion:
                        parsed.message_expansion = True
                elif i + 1 < len(tokens):
                    nxt = tokens[i + 1]
                    parsed.messages.append(nxt.value)
                    if nxt.has_expansion:
                        parsed.message_expansion = True
                    consumed_next = True
                break
            elif flag == "-F":
                rest = v[j + 1 :]
                if rest:
                    parsed.file_paths.append(rest)
                elif i + 1 < len(tokens):
                    parsed.file_paths.append(tokens[i + 1].value)
                    consumed_next = True
                break
            elif flag in ("-t", "-C", "-c"):
                parsed.other_msg_source = flag
                rest = v[j + 1 :]
                if not rest and i + 1 < len(tokens):
                    consumed_next = True
                break
            elif flag == "-S":
                # -S accepts optional keyid attached directly (-SKEY); don't consume next unless bare?
                # Wait: in git, -S takes optional arg attached; bare -S doesn't consume next.
                break
            j += 1
        i += 2 if consumed_next else 1

    return parsed


def is_gpgsign_enabled(cwd: str) -> bool:
    if not cwd or not os.path.isdir(cwd):
        return False
    try:
        res = subprocess.run(
            ["git", "config", "--type=bool", "--get", "commit.gpgsign"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return res.returncode == 0 and res.stdout.strip().lower() == "true"
    except Exception:
        return False


def validate_commit(commit: ParsedCommit, enforce_signoff: bool) -> list[str]:
    violations: list[str] = []
    if commit.is_help:
        return violations

    if commit.target_error:
        violations.append(
            f"{commit.target_error} Run git commit directly in the target checkout without -C, "
            "Git dir/config flags, environment overrides, or cd wrappers."
        )

    if commit.message_expansion:
        violations.append(
            "Cannot validate a message containing shell expansion. Supply the final message literally."
        )
        return violations

    if commit.has_trailer:
        violations.append(
            "Cannot validate --trailer. Put the trailer in the literal message body or use -s."
        )
        return violations

    if commit.other_msg_source:
        violations.append(
            f"Cannot validate a commit message from {commit.other_msg_source}. "
            "Use an inline $'...' message or one quoted stdin heredoc."
        )
        return violations

    if commit.file_paths:
        if commit.file_paths[-1] != "-" or len(commit.file_paths) != 1:
            violations.append(
                "Cannot validate a commit message from -F/--file. "
                "Use an inline $'...' message or one quoted stdin heredoc (-F -)."
            )
            return violations
        if commit.stdin_error or commit.stdin_message is None or commit.messages:
            violations.append(
                commit.stdin_error
                or "Cannot combine -F - with -m or unsupported stdin input. "
                "Use an inline $'...' message or one quoted stdin heredoc."
            )
            return violations
        messages = [commit.stdin_message]
    else:
        messages = commit.messages

    if not messages:
        if not ((commit.is_amend and commit.has_no_edit) or commit.is_fixup):
            violations.append(
                'No commit message provided. Provide an inline message via -m "<scope>: <subject>".'
            )
        return violations

    lines = "\n\n".join(messages).splitlines()
    subject = lines[0].strip() if lines else ""
    effective = FIXUP_PREFIX_RE.sub("", subject)

    scope_match = SCOPE_RE.match(effective)
    if ALLOWED_SCOPES:
        if scope_match:
            raw_scope = scope_match.group("scope")
            conv = CONVENTIONAL_RE.match(raw_scope)
            candidates = [raw_scope]
            if conv:
                candidates.extend([conv.group("type"), conv.group("scope")])
            if not any(c in ALLOWED_SCOPES for c in candidates):
                violations.append(
                    f'Scope "{raw_scope}" is not in allowed scopes: {", ".join(ALLOWED_SCOPES)}.'
                )

    if REQUIRE_SCOPE:
        if not subject:
            violations.append('Subject line is empty. Expected "<scope>: <subject>".')
        elif not scope_match:
            if effective.startswith(":"):
                violations.append(
                    f'Missing scope before colon in subject line "{subject}". Expected "<scope>: <subject>".'
                )
            elif re.match(r"^[^:]+:\S", effective):
                violations.append(
                    f'Missing space after colon in subject line "{subject}". Expected "<scope>: <subject>".'
                )
            elif re.match(r"^[^:]+:\s*$", effective):
                violations.append(
                    f'Subject text after colon is empty in "{subject}". Expected "<scope>: <subject>".'
                )
            else:
                violations.append(
                    f'Missing scope in subject line "{subject}". Expected "<scope>: <subject>".'
                )

    if MAX_LINE_LENGTH > 0:
        overlong = [
            f'  - Line {idx + 1} ({len(line)} chars, max {MAX_LINE_LENGTH}): "{line}"'
            for idx, line in enumerate(lines)
            if len(line) > MAX_LINE_LENGTH
        ]
        if overlong:
            violations.append(
                f"Commit message exceeds maximum line length of {MAX_LINE_LENGTH} characters:\n"
                + "\n".join(overlong)
                + '\nWrap with real newlines inside $\'...\'; "\\n" inside double quotes stays literal.'
            )

    subject_idx = next((idx for idx, line in enumerate(lines) if line.strip()), -1)
    has_signoff_trailer = subject_idx != -1 and any(
        SIGNOFF_RE.match(line) for line in lines[subject_idx + 1 :]
    )
    if enforce_signoff and not commit.has_signoff_flag and not has_signoff_trailer:
        violations.append(
            "Missing commit signoff (commit.gpgsign=true). Add -s/--signoff or a "
            "'Signed-off-by: Name <email>' trailer."
        )

    return violations


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("{}")
        return 0

    tool_call = payload.get("toolCall") or {}
    if tool_call.get("name") != "run_command":
        print("{}")
        return 0

    args = tool_call.get("args") or {}
    command = args.get("CommandLine")
    if not isinstance(command, str) or not command.strip():
        print("{}")
        return 0

    # Fast path: ignore commands that don't mention commit at all
    if "commit" not in command:
        print("{}")
        return 0

    segments = parse_segments(command)
    saw_dir_change = False
    commits: list[ParsedCommit] = []

    for seg in segments:
        if not seg.tokens:
            continue
        first_cmd = os.path.basename(seg.tokens[0].value)
        if first_cmd in DIR_CHANGE_CMDS:
            saw_dir_change = True
            continue
        parsed = parse_commit_segment(seg, saw_dir_change)
        if parsed is not None:
            commits.append(parsed)

    if not commits or all(c.is_help for c in commits):
        print("{}")
        return 0

    cwd = payload.get("cwd") or os.getcwd()
    enforce_signoff = is_gpgsign_enabled(cwd)

    all_violations: list[str] = []
    for commit in commits:
        all_violations.extend(validate_commit(commit, enforce_signoff))

    if not all_violations:
        print("{}")
        return 0

    details = "\n\n".join(f"{i + 1}. {v}" for i, v in enumerate(all_violations[:10]))
    signoff_flag = " -s" if enforce_signoff else ""
    reason = (
        "[commit-guard] Git commit rejected:\n\n"
        f"{details}\n\n"
        f"Example:\n  git commit{signoff_flag} -m $'scope: Subject\\n\\nBody line.'"
    )
    print(json.dumps({"decision": "deny", "reason": reason}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
