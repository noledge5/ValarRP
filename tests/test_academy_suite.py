"""The academy's own tests (tests/academy) need VALAR_SETTING=academy, which is read once per process; so they run in
a process of their own (decision 254)."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_academy_suite_passes_in_its_own_process():
    env = os.environ | {"VALAR_SETTING": "academy", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/academy"],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]
