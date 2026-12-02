"""Check that the frozen backend can start without the Electron shell."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

executable = Path(__file__).resolve().parent / "dist" / "backend" / (
    "queflow-api.exe" if sys.platform == "win32" else "queflow-api"
)
with tempfile.TemporaryDirectory(prefix="queflow-runtime-") as directory:
    result = subprocess.run(
        [str(executable), directory],
        input=json.dumps({
            "sessionKey": "native-smoke-fixture",
            "modelKey": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
            "transportKey": "native-smoke-fixture",
        }) + "\n",
        capture_output=True,
        text=True,
        timeout=75,
    )
    print(result.stderr, end="")
    print(result.stdout, end="")
    result.check_returncode()
    assert json.loads(result.stdout)["port"] > 0
