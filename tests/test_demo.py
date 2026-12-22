"""The documented example runs end to end over stdio."""

import os
import subprocess
import sys
from pathlib import Path

from conftest import BASE_URL


def test_demo_client():
    script = Path(__file__).parents[1] / "examples" / "demo_client.py"

    done = subprocess.run(
        [sys.executable, str(script)],
        env={**os.environ, "DATABASE_URL": BASE_URL},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.count("REFUSED: ") == 1
    assert "permission_denied" in done.stdout
    assert "'replayed': True" in done.stdout
