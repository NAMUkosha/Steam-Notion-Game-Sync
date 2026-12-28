"""Prepare the local environment and open the web app; no account access here."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if sys.version_info < (3, 11):
        print("Python 3.11 or newer is required. Install it from https://www.python.org/downloads/.", flush=True)
        return 1
    os.chdir(ROOT)
    environment = ROOT / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("First launch: creating a local Python environment…", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True)

    # Reinstall after moving the checkout or changing its dependencies.
    fingerprint = hashlib.sha256(
        str(ROOT).encode() + (ROOT / "pyproject.toml").read_bytes()
    ).hexdigest()
    stamp = environment / ".sync-launcher-ready"
    ready = stamp.exists() and stamp.read_text() == fingerprint
    if ready:
        ready = subprocess.run(
            [str(python), "-c", "import fastapi, uvicorn, jinja2, steam_notion_sync.web"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0
    if not ready:
        print("Preparing dependencies (internet required on first launch)…", flush=True)
        subprocess.run([str(python), "-m", "pip", "install", "-e", str(ROOT)], check=True)
        stamp.write_text(fingerprint)

    print("Opening http://127.0.0.1:8765/", flush=True)
    print("Keep this window open while using Sync. Press Ctrl+C here to stop.", flush=True)
    print("Closing the browser tab does not stop the local server.", flush=True)
    return subprocess.call([str(python), "-m", "steam_notion_sync.cli", "web"])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nSync stopped.")
        raise SystemExit(0)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Could not start Sync: {error}", file=sys.stderr)
        raise SystemExit(1)
