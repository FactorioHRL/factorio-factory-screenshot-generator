from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys

from .artifacts import export, report
from .core import ROOT, SCALES, PipelineError, write_json
from .environment import doctor, source_manifest, resolve_client, command
from .generation_worker import generate_bounded
from .tasks import load_tasks


def parser():
    ap = argparse.ArgumentParser(
        description="Measured FLE factories and native Factorio screenshots"
    )
    sub = ap.add_subparsers(dest="command", required=True)
    diagnostic = sub.add_parser("doctor", help="check pinned dependencies, server and graphics")
    diagnostic.add_argument("--simulation-only", action="store_true")
    diagnostic.add_argument("--client", type=Path, default=os.environ.get("FACTORIO_CLIENT"))
    listing = sub.add_parser("tasks", help="list/export the exact pinned Lab-Play registry")
    listing.add_argument("--output", type=Path)
    for name in ("generate", "run"):
        command = sub.add_parser(name)
        group = command.add_mutually_exclusive_group(required=True)
        group.add_argument(
            "--task", choices=tuple(load_tasks()) if (ROOT / ".runtime/fle").exists() else None
        )
        group.add_argument("--all", action="store_true")
        if name == "generate":
            command.add_argument(
                "--catalog", type=Path, default=ROOT / "config/prototypes-2.0.73.json"
            )
            command.add_argument("--output", type=Path, default=ROOT / "artifacts/generated")
            command.add_argument("--scale", choices=SCALES, type=float, default=1.25)
        else:
            command.add_argument("--mode", choices=("controlled", "extraction"), required=True)
            command.add_argument(
                "--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            )
            command.add_argument("--client", type=Path, default=os.environ.get("FACTORIO_CLIENT"))
            command.add_argument("--resume", action="store_true")
            command.add_argument(
                "--simulation-only",
                action="store_true",
                help="provisional evidence; never publish or export without a screenshot",
            )
    for name in ("report", "export"):
        command = sub.add_parser(name)
        command.add_argument("directory", type=Path)
        if name == "export":
            command.add_argument("destination", type=Path)
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "doctor":
            result = doctor(args.client, args.simulation_only)
            print(json.dumps(result, indent=2))
            return 0 if result["passed"] else 1
        tasks = load_tasks()
        if args.command == "tasks":
            result = [t.to_dict() for t in tasks.values()]
            if args.output:
                write_json(args.output, result)
            print(json.dumps(result, indent=2))
            return 0
        if args.command in ("report", "export"):
            if args.command == "export":
                copied = export(args.directory, args.destination, tasks)
                print(json.dumps({"exported": copied}, indent=2))
                return 0 if len([f for f in copied if "_detail_" not in f]) == len(tasks) else 1
            result = report(args.directory, tasks)
            print(json.dumps(result, indent=2))
            return 0 if result["passed"] else 1
        source_manifest()
        selected = tasks if args.all else {args.task: tasks[args.task]}
        if args.command == "generate":
            if not args.catalog.exists():
                raise PipelineError(
                    "Catalog missing: use the bundled Factorio prototype catalog or pass --catalog"
                )
            args.output.mkdir(parents=True, exist_ok=True)
            failed = []
            generated_tasks = []
            for task_id in selected:
                directory = args.output / task_id
                directory.mkdir(exist_ok=True)
                try:
                    result = generate_bounded(
                        task_id, args.catalog.resolve(), args.scale, directory / "generated.json"
                    )
                    (directory / "blueprint.txt").write_text(result["blueprint"] + "\n")
                    print(
                        f"{task_id}: generated {len(result['entities'])} entities; simulation required"
                    )
                    generated_tasks.append(
                        {
                            "task_id": task_id,
                            "entity_count": len(result["entities"]),
                            "backend": result["backend"],
                            "generated": True,
                        }
                    )
                except Exception as exc:
                    write_json(directory / "failure.json", {"error": str(exc)})
                    print(f"{task_id}: {exc}")
                    failed.append(task_id)
                    generated_tasks.append(
                        {"task_id": task_id, "generated": False, "error": str(exc)}
                    )
            write_json(
                args.output / "generation-report.json",
                {
                    "generated_count": len(selected) - len(failed),
                    "total": len(selected),
                    "simulation_verified": False,
                    "tasks": generated_tasks,
                },
            )
            return int(bool(failed))
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.run_id):
            raise PipelineError("run-id must be a safe identifier of 1–64 characters")
        command(["docker", "compose", "up", "-d", "server"], 60)
        from .game import connect_wait

        game = connect_wait()
        game.close()
        checks = doctor(args.client, args.simulation_only)
        if not checks["passed"]:
            print(json.dumps(checks, indent=2))
            return 1
        from .runner import run

        args.client = resolve_client(args.client)
        result = run(
            selected, args.mode, args.run_id, args.client, args.resume, args.simulation_only
        )
        return 0 if result["passed"] else 1
    except (PipelineError, OSError, ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
