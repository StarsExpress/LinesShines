# test_blusher.py

> **Add tests here when:** changing the `[tool.blusher]` table of `pyproject.toml` (a setting, an override, the excluded folders) or the Blusher tag pinned in `requirements-dev.txt`. A rule of Blusher itself is tested in its own repository, not here.

- **Kind:** pure Python. One test runs `python -m blusher check .` in a subprocess from the repo root; the other two read the table through `blusher.config.load_config`.
- **Needs:** Blusher, installed from `requirements-dev.txt`.
- **Covers:** the whole repo has no finding (the table is the one place a rule is switched off, so a finding is fixed in the code); the table parses and carries the settings the playbook names (`dataframe-name` on, no one-letter name allowed, `playbook` and `sandbox` excluded); `tests/**` is exempt from exactly `type-hints`, `abbreviation`, `constants-above-functions` and `statement-wall`.
- **Not here:** what each rule means (Blusher's README and tests); that the post-write hook runs Blusher on a file (`TEST_HOOKS.md`); `black -S`, which the CI gate runs by itself; the JavaScript rules (ESLint and Prettier).
- **Known gaps:** the line length is 210 only because the longest line today is 203, so the rule catches almost nothing yet; a rule that needs judgment (that a comment says why and not what, that a blank line sits between steps rather than just somewhere) is not checked.
