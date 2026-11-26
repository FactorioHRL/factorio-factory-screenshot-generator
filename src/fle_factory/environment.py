from __future__ import annotations

import json

from .core import ROOT, VERSIONS, PipelineError


def tree_hash(root):
    import hashlib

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


def source_manifest():
    try:
        manifest = json.loads((ROOT / ".runtime/sources.json").read_text())
    except FileNotFoundError as exc:
        raise PipelineError("Run scripts/bootstrap.py before using the pipeline") from exc
    for name in ("fle", "fgr"):
        if manifest[name]["commit"] != VERSIONS[name + "_commit"] or manifest[name][
            "tree_sha256"
        ] != tree_hash(ROOT / ".runtime" / name):
            raise PipelineError(f"Pinned {name} source has changed; run bootstrap again")
    return manifest
