from __future__ import annotations

from collections import defaultdict
import math

from .core import RAW, VERSIONS, PipelineError, Task

MACHINES = {
    "crafting": "assembling-machine-2",
    "advanced-crafting": "assembling-machine-2",
    "crafting-with-fluid": "assembling-machine-2",
    "smelting": "electric-furnace",
    "chemistry": "chemical-plant",
    "oil-processing": "oil-refinery",
}


class RecipePlanner:
    def __init__(self, catalog):
        if catalog["version"] != VERSIONS["factorio"]:
            raise PipelineError("Recipe catalog version mismatch")
        self.catalog = catalog

    def recipe(self, product):
        preferred = {
            "petroleum-gas": "basic-oil-processing",
            "heavy-oil": "advanced-oil-processing",
            "light-oil": "advanced-oil-processing",
        }
        name = preferred.get(product, product)
        recipe = self.catalog["recipes"].get(name)
        if not recipe or recipe["category"] not in MACHINES:
            raise PipelineError(f"Unsupported recipe for {product}: {name}")
        if not any(p["name"] == product for p in recipe["products"]):
            raise PipelineError(f"Recipe {name} does not produce {product}")
        return recipe

    def plan(self, task: Task, scale: float):
        demands, recipes, raw = defaultdict(float), {}, defaultdict(float)

        def pull(product, rate, stack=()):
            if product in RAW:
                raw[product] += rate
                return
            if product in stack:
                raise PipelineError(f"Recipe cycle: {stack} -> {product}")
            recipe = self.recipe(product)
            recipes[product] = recipe
            amount = next(
                p["amount"] * p["probability"] for p in recipe["products"] if p["name"] == product
            )
            crafts = rate / amount
            demands[product] += crafts
            for ingredient in recipe["ingredients"]:
                pull(ingredient["name"], crafts * ingredient["amount"], (*stack, product))

        pull(task.product, task.rate * scale)
        stages = {}
        for product, crafts in sorted(demands.items()):
            recipe = recipes[product]
            machine = MACHINES[recipe["category"]]
            speed = self.catalog["entities"][machine]["speed"]
            cap = speed / recipe["energy"]
            # Budget for researched bulk arms. Runtime verification remains mandatory.
            item_amounts = [i["amount"] for i in recipe["ingredients"] if i["type"] == "item"]
            output_amounts = [p["amount"] for p in recipe["products"] if p["type"] == "item"]
            for amount in item_amounts + output_amounts:
                cap = min(cap, 6.0 / amount)
            stages[product] = {
                "recipe": recipe,
                "machine": machine,
                "crafts_per_second": crafts,
                "count": max(1, math.ceil(crafts / cap)),
            }
        return {
            "task": task.to_dict(),
            "scale": scale,
            "raw_inputs": dict(sorted(raw.items())),
            "stages": stages,
        }
