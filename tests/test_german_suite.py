"""A German game (tests/german): the language is read once per process, so its tests run in a process of their own, as
the academy's do (decisions 254, 310)."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_german_suite_passes_in_its_own_process(tmp_path):
    (tmp_path / "werkstatt").mkdir()
    (tmp_path / "werkstatt" / "rules.json").write_text(json.dumps({"rule.language": "German"}), encoding="utf-8")
    env = os.environ | {"VALAR_SETTING": "academy", "VALAR_DATEN": str(tmp_path), "PYTHONUTF8": "1", "VALAR_GERMAN": "1"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/german"],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]
