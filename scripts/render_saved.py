#!/usr/bin/env python3
"""Capture new screenshots from a verified factory save."""

import argparse
from contextlib import ExitStack
import fcntl
import json
from pathlib import Path
import shutil
import tempfile

from fle_factory.artifacts import verify_artifact
from fle_factory.capture import Renderer
from fle_factory.core import ROOT, PipelineError, digest, write_json
from fle_factory.environment import command, resolve_client
from fle_factory.game import connect_wait
from fle_factory.power import factory_box


def replay(artifact: Path, client: Path, runtime: Path):
    if not verify_artifact(artifact):
        raise PipelineError("A complete verified artifact is required")

    metrics_path = artifact / "metrics.json"
    metrics = json.loads(metrics_path.read_text())
    task = metrics["task"]
    with ExitStack() as resources:
        temporary = Path(
            resources.enter_context(tempfile.TemporaryDirectory(prefix="replay-", dir=runtime))
        )
        container_dir = Path("/workspace") / temporary.relative_to(ROOT)
        save = temporary / "factory.zip"
        shutil.copy2(artifact / "factory.zip", save)
        settings = json.loads((ROOT / "config/server-settings.json").read_text())
        settings["auto_pause"] = True
        write_json(temporary / "server-settings.json", settings)
        override = temporary / "compose.json"
        write_json(
            override,
            {
                "services": {
                    "server": {
                        "command": [
                            "/opt/factorio/bin/x64/factorio",
                            "--config",
                            "/workspace/config/server.ini",
                            "--start-server",
                            str(container_dir / "factory.zip"),
                            "--server-settings",
                            str(container_dir / "server-settings.json"),
                            "--mod-directory",
                            "/workspace/.runtime/server/mods",
                            "--rcon-port",
                            "27015",
                            "--rcon-password",
                            "factorio",
                            "--port",
                            "34197",
                        ],
                    },
                },
            },
        )
        compose = ["docker", "compose", "-f", "compose.yaml", "-f", str(override)]
        resources.callback(command, [*compose, "stop", "server"], 30)
        command([*compose, "up", "-d", "server"], 60)

        game = connect_wait()
        resources.callback(game.close)
        game.pause()
        counters = game.stats(task["product"])
        if counters["produced"] != metrics["fle_verification"]["after"]["produced"]:
            raise PipelineError("Loaded save production counter differs from verified state")

        renderer = Renderer(client)
        resources.callback(renderer.close)
        renderer.start()

        replays = artifact / "replays"
        replays.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".capture-", dir=replays) as directory:
            staging = Path(directory)
            renderer.capture(game, task["task_id"], factory_box(game), staging)
            write_json(
                staging / "replay.json",
                {
                    "task_id": task["task_id"],
                    "save_sha256": metrics["files"]["factory.zip"],
                    "loaded_counters": counters,
                    "renderer_binary_sha256": digest(client),
                    "source_metrics_sha256": digest(metrics_path),
                },
            )
            output = staging.with_name(staging.name.removeprefix("."))
            staging.rename(output)
        return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="Directory of a verified task result")
    parser.add_argument("--client", type=Path, help="Path to the full Factorio 2.0.73 binary")
    args = parser.parse_args()
    artifact = args.artifact.resolve()
    if not artifact.is_relative_to(ROOT):
        parser.error("The artifact directory must be inside the project")
    client = resolve_client(args.client)
    if not client or not client.is_file():
        parser.error("Install the Factorio client or set --client")

    runtime = ROOT / ".runtime"
    try:
        with (runtime / "run.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise PipelineError("Another runner owns this project's server") from exc
            print(replay(artifact, client, runtime))
    except (OSError, PipelineError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
