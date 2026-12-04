"""SessionStart hook (matchers `startup`, `resume` and `clear`): take the baseline the Stop gate compares against.

The PostToolUse hook only sees Write, Edit and MultiEdit, so a file changed through Bash (`sed -i`, a script,
a redirect) would go unnoticed. This stores the size, modification time and SHA-256 of every file that counts
in the repo (`hook_common.scan_files`), and the Stop gate later lists what differs. It is not run after a
compaction, because the session goes on and its baseline must stay. It stores only when the session starts in the
repo, inside it, or in the folder directly above it, and it prints nothing.
"""

from __future__ import annotations

from hook_common import read_event, session_concerns_repo, write_baseline


def main() -> None:
    event = read_event()

    if not session_concerns_repo(event.get("cwd") or ""):
        return

    write_baseline(event.get("session_id") or "")


if __name__ == "__main__":
    main()
