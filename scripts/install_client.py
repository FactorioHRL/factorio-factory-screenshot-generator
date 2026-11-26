#!/usr/bin/env python3
"""Install the user's official Linux archive locally; no account secrets needed."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path, nargs="?", help="Official Factorio 2.0.73 Linux tar.xz")
    args = ap.parse_args()
    if args.archive:
        archive = args.archive.expanduser().resolve()
    else:
        matches = sorted((Path.home() / "Downloads").glob("factorio*2.0.73*.tar.xz"))
        if len(matches) != 1:
            ap.error(
                "Download the full Linux archive from https://www.factorio.com/download/archive/2.0.73 after Steam login; then pass its path here"
            )
        archive = matches[0]
    runtime = ROOT / ".runtime"
    runtime.mkdir(exist_ok=True)
    destination = runtime / "factorio-client"
    if destination.exists():
        ap.error(f"Destination already exists: {destination}")
    with tempfile.TemporaryDirectory(dir=runtime) as temporary:
        staging = Path(temporary)
        with tarfile.open(archive) as tar:
            tar.extractall(staging, filter="data")
        binary = staging / "factorio/bin/x64/factorio"
        if not binary.is_file() or not (staging / "factorio/data/base").is_dir():
            ap.error("Not a complete Linux Factorio archive")
        result = subprocess.run(
            [str(binary), "--version"], capture_output=True, text=True, timeout=20
        )
        if (
            result.returncode
            or "Version: 2.0.73 " not in result.stdout
            or "headless" in result.stdout.lower()
            or "demo" in result.stdout.lower()
        ):
            ap.error("Expected the full, graphics-enabled Linux version 2.0.73")
        shutil.move(staging / "factorio", destination)
    installed = destination / "bin/x64/factorio"
    (runtime / "client-path.json").write_text(json.dumps({"binary": str(installed)}) + "\n")
    print(f"Installed: {installed}\nRun: .venv/bin/fle-factory doctor")


if __name__ == "__main__":
    main()
