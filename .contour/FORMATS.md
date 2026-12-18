# This repository's formats

Worked examples for LinesShines. `main` is the trunk, `nfl-dev` and `ncaaf-dev` are the long-lived branches
work happens on (one per league), and a change lands on `main` as a pull request merged on GitHub. The shapes
below are the ones `contour check` accepts here; `.contour/policy.toml` is still the authority.

## Commit

```
Updated to NFL 2026 Week 14.
```

```
Integrated `Blusher` as code style/format/naming regulator.
```

```
Adjusted metrics notes' formula display.
```

`commits.format = "free"`: the subject is one plain sentence in the past tense, with no `type(scope):` prefix.
`add_period.commit_subject = "require"`, so it always ends with a period. Code names go in backticks. A body is
optional (`body_required = []`); add one only when the subject alone would not explain the change.

## Merge commit

```
Merged PR #45 to main.
```

`merges.method = "merge"`, made on GitHub, and the subject follows `merges.message_subject` exactly:
`{pr_number}` is the pull request's number, not the branch's, `{target}` is the branch it lands on, and the
period is part of the template. An agent stops at a ready pull request and merges only the one the owner
names and asks for (`agent_may_merge = "on_request"`).

## Pull request

```
Title: feat: updated to NFL 2026 Week 14 and integrated `Blusher`.

### Stats
- Updated to NFL 2026 week 14.

### Features
- Legacy scripts that previously regulated Python code styles, formats, and naming during Agent loops is
  succeeded by `Blusher`.
```

```
Title: fix: covered Bash edits in stop gate with a session snapshot.

### Changes
- Stop gate used to learn about edits only from `PostToolUse` hook, which sees Write, Edit and MultiEdit.
  A file changed with `sed -i`, a script or a redirect left no trace.

### Caveats
- Stop gate still blocks only once per turn (`stop_hook_active`), so this can't loop.
```

`prs.title = "free"`: the title is `<type>: <sentence>.` with `feat`, `fix` or `refactor`, lowercase after the
colon, and it ends with a period (`add_period.pr_title = "require"`). The body has no fixed sections
(`prs.body_sections = []`): group bullets under `###` headings named for the topic, such as `### Stats` or
`### PostgreSQL Ingestion`. Say what changed and why it matters, not an inventory of the diff. The pull request
comes from `nfl-dev` or `ncaaf-dev` into `main`.

`### Stats` appears only when the data was updated (a new week of numbers). `### Features` summarises what a
`feat` pull request adds, and comes right after `### Stats` when both are present.

End the body with `### Caveats` only when there is something a reader must know before merging or relying on
the change: a known limit, a follow-up left undone, a manual step, or a behaviour that may surprise. Leave the
heading out when there is nothing to say; do not write "None".

## Branches

```
main
nfl-dev
ncaaf-dev
v0-beginning
v1-productization
v2-traces
```

`nfl-dev` and `ncaaf-dev` are declared in `branch.long_lived`; commit on them, never directly on `main`
(`allow_direct_to_default = false`). The three `v*` branches are `branch.snapshots`: records, not places to
work. Each long-lived branch opens a pull request into `main` (`allow_pr_to_default = true`).

## After a merge

`main` re-enters the long-lived branch by fast-forward right after the merge (`sync.after_merge = "fast-forward"`):

```bash
git checkout nfl-dev
git pull --ff-only origin main
```
