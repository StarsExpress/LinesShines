"""One command hook for every event: pass the event to the matching repo hook script.

The DSH Claude Code bridge reads its hook config once at load, so the commands in `hooks.json` never
change; this dispatcher is what routes an event to `tools/claude_hooks/`. It also adds the one thing
the bridge cannot: a cap on consecutive Stop blocks.

Why the cap: the repo's `stop_gate.py` never blocks once the event says `stop_hook_active` (Claude
Code sets it on the second Stop in a row), but the bridge always reports `false`. Without a cap a gate
that a session cannot satisfy would force another model turn forever.

It logs every event it receives to `events.jsonl` next to this file (rotated at 1 MB), so the wiring
can be checked from the outside.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
HOOKS_DIR = REPO_ROOT / "tools" / "claude_hooks"
EVENT_LOG = HERE / "events.jsonl"
EVENT_LOG_MAX_BYTES = 1_000_000
STATE_DIR = Path(tempfile.gettempdir()) / "lines_shines_dsh_stop"

# Forced continuations allowed before the Stop gate is told to let the turn end (Claude Code's own
# guard makes the second Stop unable to block; this is that same bound).
MAX_STOP_BLOCKS = 2

BASH_TOOL_NAMES = {"bash"}
FILE_TOOL_NAMES = {"write", "edit", "multiedit"}


def read_event() -> dict:
    """Read the JSON the bridge sends on stdin; an empty or broken input gives {}."""
    try:
        event = json.load(sys.stdin)

    except (json.JSONDecodeError, OSError):
        return {}

    return event if isinstance(event, dict) else {}


def log_event(event: dict, exit_code: int) -> None:
    """Append one line describing the event, rotating the file when it grows past its cap."""
    if EVENT_LOG.exists() and EVENT_LOG.stat().st_size > EVENT_LOG_MAX_BYTES:
        EVENT_LOG.unlink(missing_ok=True)

    line = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "event": event.get("hook_event_name"),
        "tool": event.get("tool_name"),
        "cwd": event.get("cwd"),
        "exit": exit_code,
    }
    with EVENT_LOG.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(line) + "\n")


def stop_counter_path(session_id: str) -> Path:
    """The file that counts this session's consecutive Stop blocks."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    safe_session_id = "".join(
        character
        for character in (session_id or "unknown")
        if character.isalnum() or character in "-_"
    )

    return STATE_DIR / f"{safe_session_id}.blocks"


def read_stop_blocks(session_id: str) -> int:
    """How many times this session's Stop gate has blocked in a row."""
    path = stop_counter_path(session_id)
    try:
        return int(path.read_text(encoding="utf-8").strip() or "0")

    except (OSError, ValueError):
        return 0


def write_stop_blocks(session_id: str, count: int) -> None:
    """Store the new consecutive-block count; zero removes the file."""
    path = stop_counter_path(session_id)

    if count <= 0:
        path.unlink(missing_ok=True)
        return

    path.write_text(str(count), encoding="utf-8")


def target_script(event: dict) -> Path | None:
    """The repo hook script this event belongs to, or None when nothing should run."""
    event_name = event.get("hook_event_name")
    tool_name = str(event.get("tool_name") or "").lower()

    if event_name == "SessionStart":
        return HOOKS_DIR / "session_start.py"

    if event_name == "PreToolUse" and tool_name in BASH_TOOL_NAMES:
        return HOOKS_DIR / "pre_bash.py"

    if event_name in {"PreToolUse", "PostToolUse"} and tool_name in FILE_TOOL_NAMES:
        return HOOKS_DIR / (
            "pre_write.py" if event_name == "PreToolUse" else "post_write.py"
        )

    if event_name == "Stop":
        return HOOKS_DIR / "stop_gate.py"

    return None


def run_script(script_path: Path, event: dict) -> int:
    """Run one hook script with the event on stdin, passing its streams through; returns its exit code."""
    try:
        result = subprocess.run(
            [sys.executable, str(script_path)],
            input=json.dumps(event),
            text=True,
            cwd=REPO_ROOT,
        )

    except OSError as error:
        sys.stderr.write(f"dispatch: could not run {script_path.name}: {error}\n")
        return 0

    return result.returncode


def main() -> int:
    event = read_event()
    script_path = target_script(event)
    exit_code = 0

    if script_path is not None:
        if event.get("hook_event_name") == "Stop":
            session_id = str(event.get("session_id") or "")
            blocked = read_stop_blocks(session_id)

            # Past the cap, tell the gate what Claude Code would: this Stop already blocked, let it end.
            if blocked >= MAX_STOP_BLOCKS:
                event["stop_hook_active"] = True
                sys.stderr.write(
                    f"dispatch: Stop gate blocked {blocked} times in a row; letting the turn end.\n"
                )

        exit_code = run_script(script_path, event)

        if event.get("hook_event_name") == "Stop":
            session_id = str(event.get("session_id") or "")
            write_stop_blocks(
                session_id, read_stop_blocks(session_id) + 1 if exit_code == 2 else 0
            )

    log_event(event, exit_code)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
