from __future__ import annotations

import json
from pathlib import Path
import shutil
import time
import traceback

from .artifacts import report, verify_artifact
from .capture import Renderer
from .core import ROOT, SCALES, VERSIONS, PipelineError, digest, write_json
from .environment import command, manifest
from .extraction import add_extraction
from .game import connect_wait
from .generation_worker import generate_bounded
from .power import factory_box, supply
from .validation import measure, audit_inputs
from .worker import FLEWorker


def snapshot(game, directory, save_name):
    blueprint = game.lua(
        "local i=game.create_inventory(1);i[1].set_stack{name='blueprint'};i[1].create_blueprint{surface=game.surfaces[1],force='player',area={{-2000,-2000},{2000,2000}},include_entities=true,include_modules=true};local out=i[1].export_stack();i.destroy();return out"
    )
    (directory / "blueprint.txt").write_text(blueprint + "\n")
    # FLE installs its RCON toolkit as Lua functions in storage. Factorio cannot
    # serialize functions, including during a multiplayer client's join save.
    # Remove only non-serializable toolkit values after the verifier is finished.
    removed = game.script("finalize.lua")
    game.save(save_name)
    source = ROOT / ".runtime/server/saves" / (save_name + ".zip")
    deadline = time.monotonic() + 30
    import zipfile

    while time.monotonic() < deadline:
        try:
            with zipfile.ZipFile(source) as archive:
                if archive.testzip() is None:
                    shutil.copy2(source, directory / "factory.zip")
                    return removed
        except (OSError, zipfile.BadZipFile):
            pass
        time.sleep(0.2)
    raise PipelineError("Server save not completed")


def run(tasks, mode, run_id, client=None, resume=False, simulation_only=False):
    environment_id = f"factorio-{VERSIONS['factorio']}-fle-{VERSIONS['fle_commit'][:12]}"
    directory = ROOT / "artifacts" / environment_id / mode / run_id
    directory.mkdir(parents=True, exist_ok=True)
    with (ROOT / ".runtime/run.lock").open("w") as lock:
        import fcntl

        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise PipelineError("Another runner owns this project's server") from exc
        for task_id, task in tasks.items():
            task_dir = directory / task_id
            task_dir.mkdir(parents=True, exist_ok=True)
            for attempt, scale in enumerate(SCALES, 1):
                worker, game, renderer = None, None, None
                work = task_dir / f"attempt_{attempt}"
                if work.exists() and any(work.iterdir()):
                    import uuid

                    history = task_dir / "history"
                    history.mkdir(exist_ok=True)
                    work.rename(history / f"attempt_{attempt}-{uuid.uuid4().hex[:8]}")
                work.mkdir(exist_ok=True)
                metrics = {
                    "task": task.to_dict(),
                    "mode": mode,
                    "attempt": attempt,
                    "scale": scale,
                    "passed": False,
                    "simulation_only": simulation_only,
                }
                print(f"{task_id}: attempt {attempt} ({scale:.0%}), {mode}", flush=True)
                try:
                    command(["docker", "compose", "restart", "server"], 60)
                    game = connect_wait()
                    worker = FLEWorker(task_id, work)
                    game.pause()
                    game.lua("game.speed=10;game.ticks_to_run=0;return true")
                    catalog = game.catalog()
                    catalog_path = ROOT / ".runtime/catalog.json"
                    write_json(catalog_path, catalog)
                    environment = manifest(catalog, client)
                    previous_manifest = directory / "manifest.json"
                    if previous_manifest.exists():
                        previous = json.loads(previous_manifest.read_text())
                        write_json(directory / "manifests" / f"{previous['sha256']}.json", previous)
                    write_json(
                        directory / "manifests" / f"{environment['sha256']}.json", environment
                    )
                    write_json(work / "environment.json", environment)
                    write_json(directory / "manifest.json", environment)
                    metrics["manifest_sha256"] = environment["sha256"]
                    if resume and verify_artifact(task_dir, environment["sha256"]):
                        print(f"{task_id}: verified existing artifact", flush=True)
                        break
                    generated = generate_bounded(
                        task_id, catalog_path, scale, work / "generated.json"
                    )
                    metrics["generator"] = {
                        "backend": generated["backend"],
                        "commit": VERSIONS["fgr_commit"],
                        "spec_sha256": generated["spec_sha256"],
                        "static_report": generated["static_report"],
                    }
                    site = game.script("site.lua", bounds=generated["bounds"])
                    build = game.build(generated["blueprint"], site)
                    metrics["build"] = build
                    ports = [
                        {
                            **p,
                            "position": {
                                k: p["position"][k] + build["transform"][k] for k in ("x", "y")
                            },
                        }
                        for p in generated["ports"]
                    ]
                    metrics["extraction"] = add_extraction(game, ports, mode)
                    metrics["power"] = supply(game)
                    print(
                        f"{task_id}: built {build['built']} entities; measuring three windows",
                        flush=True,
                    )
                    # No source may deliver a target or a manufactured intermediate.
                    metrics["controlled_input_products"] = audit_inputs(game, task, mode)
                    metrics["measurement"] = measure(game, task)
                    print(
                        f"{task_id}: measured {[w['output'] for w in metrics['measurement']['windows']]}; running original FLE verifier",
                        flush=True,
                    )
                    metrics["fle_verification"] = worker.verify()
                    game.pause()
                    metrics["simulation_passed"] = (
                        metrics["measurement"]["passed"] and metrics["fle_verification"]["success"]
                    )
                    if not metrics["simulation_passed"]:
                        raise PipelineError("Throughput validation failed")
                    metrics["bounds"] = factory_box(game).to_dict()
                    worker.close()
                    worker = None
                    metrics["save"] = snapshot(game, work, f"factory_{run_id}_{task_id}_{attempt}")
                    if not simulation_only:
                        renderer = Renderer(Path(client))
                        renderer.start()
                        metrics["screenshots"] = renderer.capture(
                            game, task_id, factory_box(game), work
                        )
                    else:
                        metrics["screenshots"] = []
                    (work / "caption.txt").write_text(
                        f"Task: {task_id}\nFactorio: {VERSIONS['factorio']}\nFLE: {VERSIONS['fle']}\n"
                        f"Inputs: {mode}; energy: shared benchmark supply; construction: scripted.\n"
                        f"Target: {task.quota}/{task.window_seconds}s; measured: "
                        + ", ".join(str(w["output"]) for w in metrics["measurement"]["windows"])
                        + "; warm-up: 120 game seconds; three 60 game second windows.\n"
                        + (
                            "Screenshot: native Factorio renderer.\n"
                            if not simulation_only
                            else "No screenshot: simulation-only evidence.\n"
                        )
                    )
                    metrics["files"] = {
                        p.name: digest(p)
                        for p in work.iterdir()
                        if p.is_file() and p.name != "metrics.json"
                    }
                    metrics["passed"] = not simulation_only
                    write_json(work / "metrics.json", metrics)
                    for file in work.iterdir():
                        if file.is_file():
                            shutil.copy2(file, task_dir / file.name)
                    print(
                        f"{task_id}: {'PASS' if metrics['passed'] else 'SIMULATION PASS (no screenshot)'}",
                        flush=True,
                    )
                    break
                except Exception as exc:
                    metrics["error"] = str(exc)
                    (work / "error.log").write_text(traceback.format_exc())
                    if game:
                        try:
                            metrics["diagnostics"] = game.lua(
                                "local out={};for _,e in pairs(game.surfaces[1].find_entities_filtered{force='player'}) do if e.type=='assembling-machine' or e.type=='furnace' or e.type=='mining-drill' then out[#out+1]={name=e.name,position=e.position,status=e.status} end end;return out"
                            )
                        except Exception:
                            pass
                    write_json(work / "metrics.json", metrics)
                    write_json(task_dir / "metrics.json", metrics)
                    print(f"{task_id}: FAIL: {exc}", flush=True)
                finally:
                    from contextlib import suppress

                    if renderer:
                        with suppress(Exception):
                            renderer.close()
                    if worker:
                        with suppress(Exception):
                            worker.close()
                    if game:
                        with suppress(Exception):
                            game.pause()
                        with suppress(Exception):
                            game.close()
        result = report(directory, tasks)
        write_json(directory / "report.json", result)
        print(directory)
        return result
