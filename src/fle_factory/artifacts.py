from __future__ import annotations

import json
from pathlib import Path
import shutil
import zipfile

from .capture import validate_png
from .core import PipelineError, digest, write_json


def verify_artifact(directory: Path, manifest_sha=None):
    try:
        metrics = json.loads((directory / "metrics.json").read_text())
        if metrics.get("passed") is not True:
            return False
        if manifest_sha and metrics.get("manifest_sha256") != manifest_sha:
            return False
        required = {
            "blueprint.txt",
            "factory.zip",
            "caption.txt",
            "frames.json",
            f"factory_{metrics['task']['task_id']}.png",
        }
        hashes = metrics["files"]
        if not required <= hashes.keys():
            return False
        frames = metrics["screenshots"]
        if not frames or any(
            Path(f["file"]).name != f["file"]
            or f["file"] not in hashes
            or hashes[f["file"]] != f["sha256"]
            for f in frames
        ):
            return False
        if json.loads((directory / "frames.json").read_text()) != frames:
            return False
        for name, sha in hashes.items():
            # Reject traversal in metadata before opening or exporting anything.
            if Path(name).name != name or digest(directory / name) != sha:
                return False
            if name.endswith(".png"):
                validate_png(directory / name)
        with zipfile.ZipFile(directory / "factory.zip") as save:
            if save.testzip() is not None:
                return False
        return (
            metrics["measurement"]["passed"]
            and metrics["fle_verification"]["success"]
            and bool(metrics["screenshots"])
        )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, PipelineError):
        return False


def report(directory, tasks):
    rows = []
    for task_id in tasks:
        path = directory / task_id
        if verify_artifact(path):
            status = "passed"
        elif (path / "metrics.json").exists():
            metrics = json.loads((path / "metrics.json").read_text())
            status = (
                "corrupt"
                if metrics.get("passed")
                else "simulation_passed"
                if metrics.get("simulation_passed") and not metrics.get("error")
                else "failed"
            )
        else:
            status = "missing"
        rows.append({"task_id": task_id, "status": status})
    return {
        "passed": all(r["status"] == "passed" for r in rows),
        "count_passed": sum(r["status"] == "passed" for r in rows),
        "total": len(rows),
        "tasks": rows,
    }


def export(directory, destination, tasks):
    destination.mkdir(parents=True, exist_ok=True)
    copied = []
    for task_id in tasks:
        source = directory / task_id
        if not verify_artifact(source):
            continue
        metrics = json.loads((source / "metrics.json").read_text())
        for frame in metrics["screenshots"]:
            shutil.copy2(source / frame["file"], destination / frame["file"])
            copied.append(frame["file"])
        shutil.copy2(source / "caption.txt", destination / f"factory_{task_id}.txt")
    write_json(destination / "export.json", {"source": str(directory.resolve()), "files": copied})
    return copied
