"""Shared helpers for the Claude Code hooks of this repo.

Every hook script in this folder is registered in the user-level Claude Code settings
(see `tools/install_claude_hooks.py`), so it fires in every project on the computer.
The helpers below let a script find the repo from its own location and decide whether
an action concerns LinesShines at all; an action that does not is passed untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

# tools/claude_hooks/hook_common.py -> the repo root is two folders up.
REPO_ROOT = Path(__file__).resolve().parents[2]

# Tests point this at a temporary folder; otherwise the markers live in the system temp folder.
STATE_DIR_ENV_VAR = "LINES_SHINES_HOOK_STATE_DIR"

# Tests point this at a temporary folder; otherwise the baseline covers the repo itself.
SCAN_ROOT_ENV_VAR = "LINES_SHINES_HOOK_SCAN_ROOT"

FILE_TOOL_NAMES = {"Write", "Edit", "MultiEdit"}

# The baseline leaves out what no check reads or what the checks themselves write: caches, third-party code,
# local-only folders (`data/` holds PFF files, `sandbox/` is git-ignored), secrets, databases and logs.
BASELINE_SKIPPED_DIRECTORY_NAMES = {
    ".git",
    "node_modules",
    "__pycache__",
    "__MACOSX",
    ".venv",
    "venv",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".idea",
    ".vscode",
    ".claude",
}
BASELINE_SKIPPED_TOP_LEVEL_NAMES = {"data", "sandbox"}
BASELINE_SKIPPED_FILE_SUFFIXES = {".pyc", ".db", ".sqlite", ".sqlite3", ".log"}
BASELINE_MAX_FILE_BYTES = 5_000_000

# A file modified this close to a scan is read again at the next one: a coarse file clock can hide a later
# edit of the same size behind an unchanged modification time (the "racy" case that git guards against too).
BASELINE_RACY_WINDOW_NS = 2_000_000_000


def read_event() -> dict:
    """Read the JSON that Claude Code sends on stdin; an empty or broken input gives {}."""
    try:
        event = json.load(sys.stdin)

    except (json.JSONDecodeError, OSError):
        return {}

    return event if isinstance(event, dict) else {}


def resolve_path(path_text: str, working_directory: str) -> Path:
    """Turn a path from a tool call into an absolute one, relative paths starting at the cwd."""
    path = Path(path_text).expanduser()

    if not path.is_absolute():
        path = Path(working_directory or ".") / path

    return path.resolve()


def is_under_repo(path: Path) -> bool:
    """True when the path is the repo root or anything inside it."""
    return path == REPO_ROOT or REPO_ROOT in path.parents


def file_path_of(event: dict) -> Path | None:
    """The absolute file a Write or Edit call targets, or None when the call names none."""
    file_path_text = (event.get("tool_input") or {}).get("file_path")

    if not file_path_text:
        return None

    return resolve_path(file_path_text, event.get("cwd") or "")


def command_concerns_repo(command: str, working_directory: str) -> bool:
    """True when a Bash call works in the repo, or names it (an absolute path or a `cd` by folder name)."""
    if working_directory and is_under_repo(resolve_path(working_directory, "")):
        return True

    # The folder name catches `cd lines_shines && ...` started from the parent folder.
    return (
        str(REPO_ROOT) in command
        or re.search(rf"\b{re.escape(REPO_ROOT.name)}\b", command) is not None
    )


def session_concerns_repo(working_directory: str) -> bool:
    """True when the session starts in the repo, inside it, or in the folder directly above it."""
    if not working_directory:
        return False

    start_path = resolve_path(working_directory, "")

    return is_under_repo(start_path) or start_path == REPO_ROOT.parent


def marker_path(session_id: str) -> Path:
    """The file that says the repo changed during this session; the Stop gate reads it."""
    state_dir = Path(
        os.environ.get(STATE_DIR_ENV_VAR)
        or Path(tempfile.gettempdir()) / "lines_shines_hooks"
    )
    safe_session_id = re.sub(r"[^A-Za-z0-9_-]", "_", session_id or "unknown")

    return state_dir / f"{safe_session_id}.changed"


def baseline_path(session_id: str) -> Path:
    """The file that holds the repo as it was when the session started; the Stop gate compares against it."""
    return marker_path(session_id).with_suffix(".baseline.json")


def scan_root() -> Path:
    """The folder the baseline covers: the repo root, or the folder a test names."""
    return Path(os.environ.get(SCAN_ROOT_ENV_VAR) or REPO_ROOT)


def file_digest(file_path: Path) -> str:
    """The SHA-256 of a file's content, read in chunks."""
    digest = hashlib.sha256()

    with file_path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(65536), b""):
            digest.update(chunk)

    return digest.hexdigest()


def is_baseline_file(file_name: str) -> bool:
    """False for the files the baseline leaves out: secrets (`.env*`), Finder files, databases, logs and bytecode."""
    if file_name.startswith(".env") or file_name == ".DS_Store":
        return False

    return Path(file_name).suffix not in BASELINE_SKIPPED_FILE_SUFFIXES


def scan_one_file(
    file_path: Path, root: Path, known_entries: dict[str, dict], scan_started_ns: int
) -> tuple[str, dict] | None:
    """The relative path and the entry (size, modification time, SHA-256) of one file, or None when it is skipped.

    A file whose size and modification time match the known entry keeps its known digest, so only
    changed files are read; an entry marked racy is never trusted that way.
    """
    try:
        stat_result = file_path.stat()

        if stat_result.st_size > BASELINE_MAX_FILE_BYTES:
            return None

        relative_path = file_path.relative_to(root).as_posix()
        known_entry = known_entries.get(relative_path) or {}
        is_unchanged = (
            not known_entry.get("racy")
            and known_entry.get("size") == stat_result.st_size
            and known_entry.get("mtime_ns") == stat_result.st_mtime_ns
        )
        digest = known_entry["sha256"] if is_unchanged else file_digest(file_path)

    except OSError:
        return None

    return relative_path, {
        "size": stat_result.st_size,
        "mtime_ns": stat_result.st_mtime_ns,
        "sha256": digest,
        "racy": stat_result.st_mtime_ns > scan_started_ns - BASELINE_RACY_WINDOW_NS,
    }


def scan_files(
    root: Path, known_entries: dict[str, dict] | None = None
) -> dict[str, dict]:
    """Every file that counts under the root, keyed by its repo-relative path."""
    known_entries = known_entries or {}
    entries: dict[str, dict] = {}
    scan_started_ns = time.time_ns()

    for directory_path, directory_names, file_names in os.walk(root):
        # Pruning the list in place is how os.walk is told not to enter a folder.
        skipped_names = set(BASELINE_SKIPPED_DIRECTORY_NAMES)

        if Path(directory_path) == root:
            skipped_names |= BASELINE_SKIPPED_TOP_LEVEL_NAMES

        directory_names[:] = [
            name for name in directory_names if name not in skipped_names
        ]

        for file_name in file_names:
            if not is_baseline_file(file_name):
                continue

            scanned = scan_one_file(
                Path(directory_path) / file_name, root, known_entries, scan_started_ns
            )

            if scanned:
                entries[scanned[0]] = scanned[1]

    return entries


def read_baseline(session_id: str) -> dict[str, dict] | None:
    """The baseline of this session, or None when none was taken or it cannot be read."""
    try:
        baseline = json.loads(baseline_path(session_id).read_text(encoding="utf-8"))

    except (OSError, json.JSONDecodeError):
        return None

    return baseline if isinstance(baseline, dict) else None


def write_baseline(
    session_id: str, known_entries: dict[str, dict] | None = None
) -> None:
    """Take the baseline now: scan the repo and store the result, replacing any earlier one."""
    root = scan_root()
    path = baseline_path(session_id)
    temporary_path = path.with_name(path.name + ".tmp")

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path.write_text(
        json.dumps(scan_files(root, known_entries)), encoding="utf-8"
    )
    temporary_path.replace(path)


def refresh_baseline(session_id: str) -> None:
    """Move the baseline to the repo as it is now; a session without a baseline stays without one."""
    baseline = read_baseline(session_id)

    if baseline is not None:
        write_baseline(session_id, baseline)


def changed_since_baseline(session_id: str) -> list[str]:
    """The repo-relative paths added, changed or removed since the baseline, sorted.

    The list is empty when there is no baseline. A file that was only touched (same content) is not listed.
    """
    baseline = read_baseline(session_id)
    root = scan_root()

    if baseline is None or not root.is_dir():
        return []

    current_entries = scan_files(root, baseline)
    all_paths = sorted(set(baseline) | set(current_entries))

    return [
        path
        for path in all_paths
        if (baseline.get(path) or {}).get("sha256")
        != (current_entries.get(path) or {}).get("sha256")
    ]


def record_written_path(marker: Path, file_path: Path) -> None:
    """Note in the marker file that this repo file was written; the marker is created if it is not there yet."""
    marker.parent.mkdir(parents=True, exist_ok=True)

    with marker.open("a", encoding="utf-8") as marker_file:
        marker_file.write(file_path.relative_to(REPO_ROOT).as_posix() + "\n")


def read_written_paths(marker: Path) -> list[str]:
    """The repo-relative paths noted in the marker file; an empty or missing marker gives an empty list."""
    try:
        text = marker.read_text(encoding="utf-8")

    except OSError:
        return []

    return [line.strip() for line in text.splitlines() if line.strip()]


def block(reason: str) -> None:
    """Refuse the action: exit code 2 sends the reason back to Claude."""
    print(reason, file=sys.stderr)
    sys.exit(2)
