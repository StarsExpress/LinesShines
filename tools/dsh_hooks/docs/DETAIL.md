# LinesShines hooks

Runs this repository's existing Claude Code hooks while a DeepSeek Harness session works in
this checkout, through the
[`@deepseek-ai/dsh-hooks-claude-code`](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/experimental/hooks-claude-code/README.md)
bridge.

## What it runs

`hooks.json` registers one command hook per event, all of them `dispatch.py`, which routes the event to
the matching script in `tools/claude_hooks/`:

| Event | Matcher | Script | Effect |
|---|---|---|---|
| `SessionStart` | — | `session_start.py` | takes the baseline snapshot the Stop gate compares against |
| `PreToolUse` | `bash` | `pre_bash.py` | refuses a shell command that would modify PFF data or the owner's files |
| `PreToolUse` | `write` / `edit` | `pre_write.py` | blocks a `.csv` / `.xlsx` inside the repo, asks before `playbook/discussions/` |
| `PostToolUse` | `write` / `edit` | `post_write.py` | formats the written file (`black -S` / Prettier) and runs the code-style / ESLint check |
| `Stop` | — | `stop_gate.py` | the five CI checks, the sandbox browser tests when a browser-relevant file changed, and the cache cleanup |

## The Stop cap

The bridge always reports `stop_hook_active: false`, which is the flag that tells `stop_gate.py` not to
block twice in a row. `dispatch.py` keeps its own per-session counter instead: after two consecutive
blocks it sets the flag itself and lets the turn end with a warning. Without that, a gate the session
cannot satisfy would force another model turn forever.

## Known limits of the bridge

- Only command hooks run; `http`, `mcp_tool`, `prompt` and `agent` handlers are skipped.
- The hook config is read once when the process loads, so editing `hooks.json` needs a DSH restart.
- `transcript_path` is always `""`, `stop_hook_active` is always `false`, and `last_assistant_message`
  is omitted. This repository's hooks read only `session_id`, `cwd` and `tool_input`, so they are
  unaffected.
- Tool names are DeepSeek Harness ids (`bash`, `write`, `edit`), not Claude Code's (`Bash`, `Write`,
  `Edit`, `MultiEdit`); there is no `MultiEdit` here.
- `{"continue": false}` is recorded but does not halt a run.

## Checking it works

Every event the dispatcher receives is appended to `events.jsonl` next to `dispatch.py` (rotated at
1 MB). If an event shows up there but the hook did not act, the event name or tool name is wrong; if
nothing shows up, the bridge is not loaded.
