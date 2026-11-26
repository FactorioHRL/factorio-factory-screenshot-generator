#!/usr/bin/env python3
"""Materialize exact upstream sources, never the user's dirty working tree."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = json.loads((ROOT / "config/versions.json").read_text())


def tree_hash(root):
    h = hashlib.sha256()
    for file in sorted(
        p
        for p in root.rglob("*")
        if p.is_file()
        and ".git" not in p.parts
        and "__pycache__" not in p.parts
        and not p.name.endswith(".pyc")
    ):
        h.update(file.relative_to(root).as_posix().encode() + b"\0" + file.read_bytes())
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--fle-source", type=Path, default=ROOT.parent / "factorio-learning-environment"
    )
    args = ap.parse_args()
    manifest = {}
    for name, remote, source in (
        (
            "fle",
            "https://github.com/JackHopkins/factorio-learning-environment.git",
            args.fle_source,
        ),
        ("fgr", "https://github.com/MrTsepa/factorio-dsl-compiler.git", ROOT / "vendor/fgr"),
    ):
        sha = VERSIONS[name + "_commit"]
        target = ROOT / ".runtime" / name
        with tempfile.TemporaryDirectory(dir=ROOT / ".runtime") as td:
            td = Path(td)
            if not (source / ".git").exists():
                source = td / "upstream"
                subprocess.run(["git", "clone", remote, str(source)], check=True)
            archive = td / "source.tar"
            with archive.open("wb") as out:
                subprocess.run(["git", "-C", str(source), "archive", sha], stdout=out, check=True)
            staging = td / "source"
            staging.mkdir()
            with tarfile.open(archive) as tar:
                tar.extractall(staging, filter="data")
            if target.exists():
                shutil.rmtree(target)
            shutil.move(staging, target)
        manifest[name] = {"commit": sha, "tree_sha256": tree_hash(target)}
    for folder in ("server/mods", "client/mods", "client/script-output", "server/saves"):
        (ROOT / ".runtime" / folder).mkdir(parents=True, exist_ok=True)
    for instance in ("server", "client"):
        shutil.copy2(
            ROOT / "config/mod-list.json", ROOT / ".runtime" / instance / "mods/mod-list.json"
        )
    (ROOT / ".runtime/sources.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("Pinned sources ready.")


if __name__ == "__main__":
    (ROOT / ".runtime").mkdir(exist_ok=True)
    main()
