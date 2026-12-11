# tools/dsh_hooks — the Claude Code hooks, for DeepSeek Harness sessions

DeepSeek Harness does not read `~/.claude/settings.json`, so the hooks in `tools/claude_hooks/` would
never fire there. This folder is a DSH bundle that runs them through
[`@deepseek-ai/dsh-hooks-claude-code`](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/experimental/hooks-claude-code/README.md),
so a DSH session gets the same gate as a Claude Code one: data blocking, format and style checks on
every write, and the Stop gate with the cache cleanup.

| File | Tracked? | What it is |
|---|---|---|
| `dispatch.py` | yes | one command hook for every event; routes to `tools/claude_hooks/` and caps repeated Stop blocks |
| `hooks.json` | yes | which events run, and the `${CLAUDE_PROJECT_DIR}` command that calls the dispatcher |
| `package.json` | yes | the bundle manifest; declares the bridge and the protocol as dependencies |
| `locale/`, `docs/DETAIL.md`, `icon.svg` | yes | what the Plugins page shows |
| `cordis.patch.example.yml` | yes | the row to insert, with `<REPO_ROOT>` placeholders |
| `cordis.patch.yml` | no | the same row with this checkout's absolute paths |
| `dist/*.tgz` | no | the packed bundle that `install_bundle` installs |
| `events.jsonl` | no | every event the bridge delivered, for checking the wiring |

## Install or reinstall

```bash
cd tools/dsh_hooks
cp -n cordis.patch.example.yml cordis.patch.yml   # first time: then replace <REPO_ROOT>
pnpm pack --pack-destination dist
```

Then, in DSH: `plugin_manager` `remove_bundle` `@local/lines-shines-hooks` if it is installed, and
`install_bundle` the new tarball in `dist/`. The hook config is read once when the plugin loads, so a
reinstall (or a DSH restart) is what makes an edited `hooks.json` take effect; `dispatch.py` is called by
absolute path, so editing it is immediate.

## If the wiring breaks

Every hooked tool (`bash`, `write`, `edit`) runs `dispatch.py` by absolute path, so a broken
`dispatch.py` (a wrong `REPO_ROOT`, a syntax error) takes all three down at once: the hook cannot
start, and the tool call comes back with only the hook's error. The way out is `plugin_manager`, which
is not on a hook path: `remove_bundle` `@local/lines-shines-hooks` unloads the bridge, fix the file,
then `install_bundle` the tarball again.

## Verify

Every delivered event is appended to `events.jsonl`. Write any file in the repo and look for a
`PreToolUse` / `PostToolUse` pair with `"tool": "write"`; the end of a run adds `"event": "Stop"`.

## Limits

- The bridge runs command hooks only, and reports `stop_hook_active: false` always, so `dispatch.py`
  caps the Stop gate at two consecutive blocks itself (Claude Code's own guard normally does that).
- `transcript_path` is always `""` and `last_assistant_message` is omitted; this repo's hooks read only
  `session_id`, `cwd` and `tool_input`.
- Tool names are DSH ids (`bash`, `write`, `edit`), not Claude Code's (`Bash`, `Write`, `Edit`,
  `MultiEdit`); there is no `MultiEdit` here.
- `SessionStart` in the bridge is partial: it can inject context, not read `initialUserMessage` or
  `watchPaths`. This repo's `session_start.py` only writes the baseline file, so it is unaffected.
