from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import ROOT, SCALES, PipelineError, write_json
from .environment import source_manifest
from .generation_worker import generate_bounded
from .tasks import load_tasks


def parser():
    ap = argparse.ArgumentParser(
        description="Generate Factorio blueprint candidates for FLE Lab-Play"
    )
    sub = ap.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("tasks", help="list/export the exact pinned Lab-Play registry")
    listing.add_argument("--output", type=Path)
    command = sub.add_parser("generate", help="generate blueprint candidates")
    group = command.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--task", choices=tuple(load_tasks()) if (ROOT / ".runtime/fle").exists() else None
    )
    group.add_argument("--all", action="store_true")
    command.add_argument("--catalog", type=Path, default=ROOT / "config/prototypes-2.0.73.json")
    command.add_argument("--output", type=Path, default=ROOT / "artifacts/generated")
    command.add_argument("--scale", choices=SCALES, type=float, default=1.25)
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        tasks = load_tasks()
        if args.command == "tasks":
            result = [t.to_dict() for t in tasks.values()]
            if args.output:
                write_json(args.output, result)
            print(json.dumps(result, indent=2))
            return 0
        source_manifest()
        selected = tasks if args.all else {args.task: tasks[args.task]}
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
                generated_tasks.append({"task_id": task_id, "generated": False, "error": str(exc)})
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
    except (PipelineError, OSError, ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
