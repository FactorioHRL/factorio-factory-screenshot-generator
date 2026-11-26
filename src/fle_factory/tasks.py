"""Read the pinned FLE registry without importing the agent SDK or executing source."""

import ast
from pathlib import Path

from .core import ROOT, PipelineError, Task


def load_tasks(source: Path | None = None) -> dict[str, Task]:
    source = source or ROOT / ".runtime/fle"
    try:
        enums = ast.parse((source / "fle/env/game_types.py").read_text())
        module = ast.parse(
            (source / "fle/eval/tasks/task_definitions/lab_play/throughput_tasks.py").read_text()
        )
    except FileNotFoundError as exc:
        raise PipelineError("Pinned FLE source missing; run scripts/bootstrap.py") from exc
    prototypes = {}
    for node in enums.body:
        if isinstance(node, ast.ClassDef) and node.name == "Prototype":
            for entry in node.body:
                if isinstance(entry, ast.Assign):
                    value = (
                        entry.value.elts[0] if isinstance(entry.value, ast.Tuple) else entry.value
                    )
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        prototypes[entry.targets[0].id] = value.value
    constants, configs, registry = {}, {}, None
    for entry in module.body:
        if not isinstance(entry, ast.Assign):
            continue
        name, value = entry.targets[0].id, entry.value
        if isinstance(value, ast.Constant):
            constants[name] = value.value
        elif (
            isinstance(value, ast.Call) and getattr(value.func, "id", "") == "ThroughputTaskConfig"
        ):
            kw = {k.arg: k.value for k in value.keywords}
            product = kw["throughput_entity"]
            product = (
                prototypes[product.attr]
                if isinstance(product, ast.Attribute)
                else ast.literal_eval(product)
            )
            configs[name] = Task(
                constants[kw["task_key"].id], product, ast.literal_eval(kw["quota"])
            )
        elif name == "THROUGHPUT_TASKS":
            registry = value
    if not isinstance(registry, ast.Dict):
        raise PipelineError("Unrecognized FLE task registry")
    tasks = {
        constants[key.id]: configs[value.id] for key, value in zip(registry.keys, registry.values)
    }
    if len(tasks) != 24 or any(k != v.task_id for k, v in tasks.items()):
        raise PipelineError("Pinned registry must contain exactly 24 matching task IDs")
    return dict(sorted(tasks.items()))
