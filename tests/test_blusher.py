"""The repo passes Blusher, and the settings Blusher reads are the ones the playbook describes."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from blusher.config import load_config

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_repo_has_no_blusher_findings():
    result = subprocess.run(
        [sys.executable, "-m", "blusher", "check", "."],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_blusher_settings_keep_the_rules_the_playbook_names():
    config = load_config(REPO_ROOT)

    assert config.directory.resolve() == REPO_ROOT.resolve()
    assert "dataframe-name" in config.extra_rules
    assert config.allowed_short_names == ()
    assert {"playbook", "sandbox"} <= set(config.exclude)


def test_blusher_settings_exempt_tests_from_the_four_signature_rules():
    config = load_config(REPO_ROOT)
    test_overrides = [entry for entry in config.overrides if entry.path == "tests/**"]

    assert len(test_overrides) == 1
    assert set(test_overrides[0].ignore) == {
        "type-hints",
        "abbreviation",
        "constants-above-functions",
        "statement-wall",
    }
