from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

from .core import ROOT, VERSIONS, PipelineError, digest, fingerprint


def command(args, timeout=30):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise PipelineError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def resolve_client(value=None):
    if value:
        return Path(value).expanduser().resolve()
    installed = ROOT / ".runtime/factorio-client/bin/x64/factorio"
    return installed if installed.is_file() else None


def renderer_image():
    path = ROOT / ".runtime/renderer-image.json"
    return json.loads(path.read_text())["image"] if path.is_file() else None


def client_version(binary):
    image = renderer_image()
    if image:
        root = Path(binary).resolve().parents[2]
        return command(
            [
                "docker",
                "run",
                "--rm",
                "--entrypoint",
                str(binary),
                "-v",
                f"{root}:{root}:ro",
                image,
                "--version",
            ]
        )
    return command([str(binary), "--version"])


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


def manifest(catalog, client=None):
    sources = source_manifest()
    files = (
        sorted((ROOT / "src/fle_factory").rglob("*.py"))
        + sorted((ROOT / "src/fle_factory").rglob("*.lua"))
        + sorted((ROOT / "config").glob("*"))
        + [
            ROOT / "uv.lock",
            ROOT / "compose.yaml",
            ROOT / "pyproject.toml",
            ROOT / "Dockerfile.renderer",
        ]
    )
    value = {
        "versions": VERSIONS,
        "sources": sources,
        "catalog_sha256": fingerprint(catalog),
        "pipeline_files": {str(p.relative_to(ROOT)): digest(p) for p in files},
        "renderer_image": renderer_image(),
        "client_sha256": digest(resolve_client(client)) if resolve_client(client) else None,
    }
    value["sha256"] = fingerprint(value)
    return value


def doctor(binary=None, simulation_only=False):
    binary = resolve_client(binary)
    checks = []

    def check(name, fn):
        try:
            detail = fn()
            checks.append({"name": name, "ok": True, "detail": detail})
        except Exception as exc:
            checks.append({"name": name, "ok": False, "detail": str(exc)})

    check("pinned_sources", source_manifest)
    check("docker", lambda: command(["docker", "info", "--format", "{{.ServerVersion}}"], 15))
    check("compose", lambda: command(["docker", "compose", "config", "--quiet"]))
    check(
        "server_image",
        lambda: command(
            [
                "docker",
                "image",
                "inspect",
                VERSIONS["server_image"],
                "--format",
                "{{json .RepoDigests}}",
            ],
            15,
        ),
    )

    def server():
        from .game import Game

        game = Game(timeout=5)
        try:
            return game.assert_version()
        finally:
            game.close()

    check("rcon_and_mods", server)
    check("python", lambda: command([os.sys.executable, "--version"]))
    if not simulation_only:

        def client():
            if not binary or not Path(binary).is_file():
                raise PipelineError(
                    "Set FACTORIO_CLIENT or --client to a graphics-enabled 2.0.73 binary"
                )
            version = client_version(binary)
            if f"Version: {VERSIONS['factorio']} " not in version or "headless" in version.lower():
                raise PipelineError("Wrong Factorio client version or headless-only binary")
            return {"version": version, "sha256": digest(Path(binary))}

        check("graphics_client", client)
        check(
            "virtual_display",
            lambda: command(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--init",
                    renderer_image(),
                    "sh",
                    "-c",
                    'test -n "$DISPLAY" && echo virtual-screen-ready',
                ],
                20,
            )
            if renderer_image()
            else shutil.which("Xvfb")
            or (_ for _ in ()).throw(PipelineError("Run python scripts/setup_renderer.py")),
        )

    def writable():
        directory = ROOT / ".runtime/client/script-output"
        directory.mkdir(parents=True, exist_ok=True)
        from tempfile import TemporaryFile

        with TemporaryFile(dir=directory) as file:
            file.write(b"probe")
        return str(directory)

    check("script_output_writable", writable)
    return {
        "passed": all(c["ok"] for c in checks),
        "simulation_only": simulation_only,
        "checks": checks,
    }
