"""A stand-in for the Azure CLI in script tests: ``answer`` (Python source) gets the arguments and the calls so far, and returns what to print."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]


def run(tmp_path, script, args, answer):
    """Runs the script with the fake on PATH; returns the process and every call as a list of arguments."""
    log = tmp_path / "calls.txt"
    az = tmp_path / "az"
    az.write_text(f"#!{sys.executable}\nimport json, sys\nfrom pathlib import Path\nargs, log = sys.argv[1:], Path({str(log)!r})\n"
                  "log.open('a').write(json.dumps(args) + '\\n')\n" + answer)
    az.chmod(az.stat().st_mode | stat.S_IXUSR)
    done = subprocess.run(["bash", str(SCRIPTS / script), *args], env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}, capture_output=True, text=True, timeout=60)
    return done, [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
