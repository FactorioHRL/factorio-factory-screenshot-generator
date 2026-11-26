"""Scalable recipe banks joined by physical item/fluid buses.

Each bank is compiled independently; global crossings use underground carriers.
No intermediate material is supplied by the benchmark infrastructure.
"""

from __future__ import annotations

import math

from .core import PipelineError, fingerprint


def bank(product, stage, catalog):
    from fgr.ir import Graph, Node, NodeKind
    from fgr import fbsr_validation as fv
    from fgr.layout_bank import compile_bank
    from fgr.blueprint import to_blueprint
    from fgr.verify import verify

    graph = Graph()
    recipe = stage["recipe"]
    for i, ingredient in enumerate(recipe["ingredients"]):
        fluid = ingredient["type"] == "fluid"
        graph.add_node(
            Node(f"in_{i}", NodeKind.FLUID if fluid else NodeKind.INPUT, item=ingredient["name"])
        )
    kind = {
        "assembling-machine-2": NodeKind.ASSEMBLER,
        "electric-furnace": NodeKind.FURNACE,
        "chemical-plant": NodeKind.CHEMICAL,
    }[stage["machine"]]
    graph.add_node(Node("machine", kind, recipe=recipe["name"]))
    amount = next(
        p["amount"] * p["probability"] for p in recipe["products"] if p["name"] == product
    )
    graph.add_node(Node("output", NodeKind.OUTPUT, rate=stage["crafts_per_second"] * amount))
    for i, ing in enumerate(recipe["ingredients"]):
        graph.add_edge(f"in_{i}", "machine", fluid=ing["type"] == "fluid")
    graph.add_edge("machine", "output")
    old = fv._load_dump

    def dump(name, kind, profile, dumper):
        if kind == "recipe":
            r = catalog["recipes"][name]
            return {
                "energy_required": r["energy"],
                "ingredients": r["ingredients"],
                "results": r["products"],
            }
        return {"crafting_speed": catalog["entities"][name]["speed"]}

    fv._load_dump = dump
    try:
        expanded, _, layout = compile_bank(graph, dumper=lambda *a: None)
        static = verify(expanded, layout)
        if not static.ok:
            raise PipelineError("Recipe bank failed static verification: " + static.format())
        body = to_blueprint(layout)["blueprint"]
        ports = []
        sinks = []
        for e, p in zip(body["entities"], layout.entities):
            n = expanded.nodes.get(p.meta.get("node"))
            if n and n.kind in (NodeKind.INPUT, NodeKind.FLUID):
                ports.append(
                    {
                        "entity_number": e["entity_number"],
                        "product": n.item,
                        "position": e["position"],
                    }
                )
            elif n and n.kind == NodeKind.OUTPUT:
                sinks.append(
                    {
                        "entity_number": e["entity_number"],
                        "product": product,
                        "position": e["position"],
                    }
                )
        return body, ports, sinks
    finally:
        fv._load_dump = old


def generate_bus(task, catalog, plan):
    from draftsman.utils import JSON_to_string, string_to_JSON
    from .generator import generate

    recipes = plan["stages"]
    order = []
    seen = set()

    def visit(p):
        if p in seen or p not in recipes:
            return
        seen.add(p)
        for ingredient in recipes[p]["recipe"]["ingredients"]:
            visit(ingredient["name"])
        order.append(p)

    visit(task.product)
    products = list(plan["raw_inputs"]) + order
    columns = {p: i * 8 for i, p in enumerate(products)}
    # Buses occupy the west side; all recipe banks are east of them.
    x_bank = len(products) * 8 + 16
    entities = []
    wires = []
    raw_ports = []
    connections = []
    extents = {}
    occupied = {}
    sizes = {
        "steel-chest": (1, 1),
        "infinity-chest": (1, 1),
        "pipe": (1, 1),
        "infinity-pipe": (1, 1),
        "transport-belt": (1, 1),
        "express-transport-belt": (1, 1),
        "underground-belt": (1, 1),
        "express-underground-belt": (1, 1),
        "pipe-to-ground": (1, 1),
        "assembling-machine-2": (3, 3),
        "electric-furnace": (3, 3),
        "chemical-plant": (3, 3),
        "oil-refinery": (5, 5),
        "substation": (2, 2),
        "electric-energy-interface": (2, 2),
        "inserter": (1, 1),
        "bulk-inserter": (1, 1),
        "long-handed-inserter": (1, 1),
        "storage-tank": (3, 3),
    }

    def tiles(e):
        name = e["name"]
        d = e.get("direction", 0)
        if name in ("loader", "express-loader"):
            w, h = (2, 1) if d in (4, 12) else (1, 2)
        elif name in ("splitter", "express-splitter"):
            w, h = (1, 2) if d in (4, 12) else (2, 1)
        else:
            w, h = sizes[name]
        x = round(e["position"]["x"] - w / 2)
        y = round(e["position"]["y"] - h / 2)
        return [(x + dx, y + dy) for dx in range(w) for dy in range(h)]

    def put(name, x, y, d=0, **kw):
        e = {
            "entity_number": len(entities) + 1,
            "name": name,
            "position": {"x": x, "y": y},
            "direction": d,
            **kw,
        }
        for t in tiles(e):
            if t in occupied:
                raise PipelineError(f"Bus template overlap at {t}: {name} / {occupied[t]['name']}")
            occupied[t] = e
        entities.append(e)
        return e

    def line(x0, x1, y, fluid=False, d=4):
        step = 1 if x1 >= x0 else -1
        x = x0
        while x <= x1 if step > 0 else x >= x1:
            crossing = next(
                (c for c in columns.values() if c == x + step and min(x0, x1) < c < max(x0, x1)),
                None,
            )
            obstruction = (x + step, y) in occupied
            if (crossing is not None or obstruction) and (
                x + 2 * step <= x1 if step > 0 else x + 2 * step >= x1
            ):
                distance = 2
                while (x + distance * step, y) in occupied and distance < 9:
                    distance += 1
                if (x + distance * step, y) in occupied or (
                    x + distance * step > x1 if step > 0 else x + distance * step < x1
                ):
                    raise PipelineError("No underground landing for bank connection")
                if fluid:
                    put("pipe-to-ground", x + 0.5, y + 0.5, 12 if step > 0 else 4)
                    put("pipe-to-ground", x + distance * step + 0.5, y + 0.5, 4 if step > 0 else 12)
                else:
                    put("express-underground-belt", x + 0.5, y + 0.5, d, type="input")
                    put(
                        "express-underground-belt",
                        x + distance * step + 0.5,
                        y + 0.5,
                        d,
                        type="output",
                    )
                x += (distance + 1) * step
            else:
                put("pipe" if fluid else "express-transport-belt", x + 0.5, y + 0.5, d)
                x += step

    y_base = 16
    reports = []
    modules = []
    for product in order:
        stage = recipes[product]
        amount = next(
            p["amount"] * p["probability"]
            for p in stage["recipe"]["products"]
            if p["name"] == product
        )
        blocks = max(1, math.ceil(stage["crafts_per_second"] * amount / 10))
        for _ in range(blocks):
            modules.append(
                (
                    product,
                    {
                        **stage,
                        "crafts_per_second": stage["crafts_per_second"] / blocks,
                        "count": max(1, math.ceil(stage["count"] / blocks)),
                    },
                )
            )
    for product, stage in modules:
        fluid = any(
            p["name"] == product and p["type"] == "fluid" for p in stage["recipe"]["products"]
        )
        try:
            if fluid or stage["machine"] == "oil-refinery":
                raise PipelineError("fluid output bank")
            body, inputs, outputs = bank(product, stage, catalog)
        except (PipelineError, ValueError, RuntimeError, KeyError):
            ingredients = {
                i["name"]: i["amount"] * stage["crafts_per_second"]
                for i in stage["recipe"]["ingredients"]
            }
            subplan = {
                "task": task.to_dict(),
                "scale": plan["scale"],
                "raw_inputs": ingredients,
                "stages": {product: stage},
            }
            from .core import Task

            module_task = Task(task.task_id, product, task.quota)
            candidate = generate(module_task, catalog, plan["scale"], plan_override=subplan)
            body = string_to_JSON(candidate["blueprint"])["blueprint"]
            inputs = candidate["ports"]
            outputs = []
            for e in body["entities"]:
                if e["name"] in ("steel-chest", "storage-tank"):
                    # A recipe's actual output type determines its buffer type.
                    outputs.append(
                        {
                            "entity_number": e["entity_number"],
                            "product": product,
                            "position": e["position"],
                        }
                    )
            # Multiple-output refinery buffers follow the appended coproduct order.
            extras = [p["name"] for p in stage["recipe"]["products"] if p["name"] != product]
            for output, p in zip(outputs, extras + [product]):
                output["product"] = p
        reports.append({"product": product, "entities": len(body["entities"])})
        left = min(e["position"]["x"] - 3 for e in body["entities"])
        top = min(e["position"]["y"] - 3 for e in body["entities"])
        dx = x_bank - math.floor(left)
        dy = y_base - math.floor(top)
        input_ids = {p["entity_number"] for p in inputs}
        old_new = {}
        for original in body["entities"]:
            if original["name"] == "electric-energy-interface":
                continue
            e = {
                k: v
                for k, v in original.items()
                if k not in ("entity_number", "position", "name", "direction")
            }
            name = original["name"]
            if original["entity_number"] in input_ids:
                name = "pipe" if name == "infinity-pipe" else "steel-chest"
                e.pop("infinity_settings", None)
            if name == "inserter":
                name = "bulk-inserter"
            added = put(
                name,
                original["position"]["x"] + dx,
                original["position"]["y"] + dy,
                original.get("direction", 0),
                **e,
            )
            old_new[original["entity_number"]] = added["entity_number"]
        for wire in body.get("wires", []):
            if wire[0] in old_new and wire[2] in old_new:
                wires.append([old_new[wire[0]], wire[1], old_new[wire[2]], wire[3]])
        right = max(e["position"]["x"] for e in entities)
        bottom = max(e["position"]["y"] for e in entities) + 5
        for i, p in enumerate(inputs):
            px = p["position"]["x"] + dx
            py = p["position"]["y"] + dy
            is_fluid = p["product"] in {
                i["name"] for i in stage["recipe"]["ingredients"] if i["type"] == "fluid"
            }
            if is_fluid:
                # Last pipe is adjacent to the retained input pipe.
                goal = (math.floor(px) - 1, math.floor(py))
            else:
                put("express-loader", px - 1.5, py, 4, type="input")
                goal = (math.floor(px) - 3, math.floor(py))
            connections.append((p["product"], "tap", goal[0], goal[1], is_fluid))
        for i, p in enumerate(outputs):
            px = p["position"]["x"] + dx
            py = p["position"]["y"] + dy
            is_fluid = any(
                r["name"] == p["product"] and r["type"] == "fluid"
                for r in stage["recipe"]["products"]
            )
            if p["product"] != product:
                # Coproduct storage remains attached and needs no global bus.
                continue
            target_y = math.ceil(bottom) + i * 4
            side = math.ceil(right) + 4 + i * 4
            if is_fluid:
                # Tanks connect at their northeast corner (north-facing port).
                sx, sy = math.floor(px) + 2, math.floor(py) + 1
                # Route via the clear apron above the module to its east side.
                line(sx, side - 1, sy, True)
            else:
                put("express-loader", px + 1.5, py, 4, type="output")
                sx, sy = math.floor(px) + 3, math.floor(py)
                line(sx, side - 1, sy, False)
            for yy in range(sy, target_y + 1):
                put("pipe" if is_fluid else "express-transport-belt", side + 0.5, yy + 0.5, 8)
            # Turn west on the final row; do not place the turn twice.
            if not is_fluid:
                occupied[(side, target_y)]["direction"] = 12
            connections.append((product, "feed", side - 1, target_y, is_fluid))
        y_base = math.ceil(bottom) + 20 + len(outputs) * 4
    # Boundary sources feed each raw bus from above the first recipe bank.
    for product, rate in plan["raw_inputs"].items():
        x = columns[product]
        fluid = product in ("water", "crude-oil")
        if fluid:
            e = put(
                "infinity-pipe",
                x + 0.5,
                0.5,
                infinity_settings={"name": product, "percentage": 1, "mode": "at-least"},
            )
            start = 1
        else:
            e = put(
                "infinity-chest",
                x + 0.5,
                -2.5,
                infinity_settings={
                    "remove_unfiltered_items": True,
                    "filters": [{"index": 1, "name": product, "count": 4800, "mode": "exactly"}],
                },
            )
            put("express-loader", x + 0.5, -1, 8, type="output")
            start = 0
        raw_ports.append(
            {
                "entity_number": e["entity_number"],
                "product": product,
                "position": e["position"],
                "rate": rate,
            }
        )
        extents[product] = [start, start, fluid]
    for product, kind, x, y, fluid in connections:
        c = columns[product]
        limits = extents.setdefault(product, [y, y, fluid])
        limits[0] = min(limits[0], y)
        limits[1] = max(limits[1], y + 2)
        if kind == "tap":
            if fluid:
                line(c + 1, x, y, True)
            else:
                put("express-splitter", c + 1, y - 0.5, 8)
                put("express-transport-belt", c + 1.5, y + 0.5, 4)
                line(c + 2, x, y, False)
        else:
            line(x, c + 1, y, fluid, 12)
    # Fill the vertical buses last, preserving splitters and feed junctions.
    for product, (top, bottom, fluid) in extents.items():
        x = columns[product]
        for y in range(top, bottom + 1):
            if (x, y) in occupied:
                continue
            put("pipe" if fluid else "express-transport-belt", x + 0.5, y + 0.5, 8)
    # Export only physical entities; graph roots are the raw boundary sources.
    bp = {
        "blueprint": {
            "item": "blueprint",
            "version": 562949954207746,
            "label": task.task_id,
            "entities": entities,
            "wires": wires,
        }
    }
    points = list(occupied)
    bounds = {
        "left": min(p[0] for p in points),
        "right": max(p[0] for p in points) + 1,
        "top": min(p[1] for p in points),
        "bottom": max(p[1] for p in points) + 1,
    }
    return {
        "blueprint": JSON_to_string(bp),
        "entities": entities,
        "plan": plan,
        "ports": raw_ports,
        "bounds": bounds,
        "static_report": str(reports),
        "backend": "fgr-banks+draftsman-bus",
        "spec_sha256": fingerprint(plan),
    }
