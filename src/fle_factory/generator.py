"""Pinned fgr adapter; runtime prototypes supply recipe and fluid-port geometry.

The adapter adds refinery/multiple-fluid-output support without editing upstream.
Draftsman handles the final blueprint wire encoding. All candidates still need a
real game throughput measurement; a structural check alone never publishes them.
"""

from __future__ import annotations

import importlib
import math
import sys

from .core import ROOT, PipelineError, fingerprint
from .recipes import RecipePlanner


def generate(task, catalog, scale=1.25, plan_override=None):
    path = str(ROOT / ".runtime/fgr")
    if not (ROOT / ".runtime/fgr/fgr").is_dir():
        raise PipelineError("Pinned fgr missing; run scripts/bootstrap.py")
    if path not in sys.path:
        sys.path.insert(0, path)
    from fgr.ir import Graph, Node, NodeKind
    from fgr import layout as geom
    from fgr import layout_v3 as router

    verifier = importlib.import_module("fgr.verify")
    from fgr.blueprint import to_blueprint

    plan = plan_override or RecipePlanner(catalog).plan(task, scale)
    if plan_override is None and sum(s["count"] for s in plan["stages"].values()) > 35:
        from .templates import generate_bus

        return generate_bus(task, catalog, plan)
    graph = Graph()
    nodes, suppliers, edge_products = {}, {}, {}
    for index, (raw, rate) in enumerate(plan["raw_inputs"].items()):
        fluid = raw in {"water", "crude-oil"}
        names = []
        for number in range(max(1, math.ceil(rate / 10)) if not fluid else 1):
            name = f"raw_{index}_{number}"
            graph.add_node(Node(name, NodeKind.FLUID if fluid else NodeKind.INPUT, item=raw))
            nodes[name] = {"product": raw, "raw": True}
            names.append(name)
        suppliers[raw] = names
    for index, (product, stage) in enumerate(plan["stages"].items()):
        kind = {
            "assembling-machine-2": NodeKind.ASSEMBLER,
            "electric-furnace": NodeKind.FURNACE,
            "chemical-plant": NodeKind.CHEMICAL,
            "oil-refinery": NodeKind.CHEMICAL,
        }[stage["machine"]]
        names = []
        for number in range(stage["count"]):
            name = f"stage_{index}_{number}"
            graph.add_node(Node(name, kind, item=product, recipe=stage["recipe"]["name"]))
            nodes[name] = {"product": product, **stage}
            names.append(name)
        suppliers[product] = names

    def edge(src, dst, product, fluid):
        graph.add_edge(src, dst, fluid=fluid)
        edge_products[(src, dst)] = product

    capacities = {}
    for product, names in suppliers.items():
        if product in plan["stages"]:
            stage = plan["stages"][product]
            amount = next(
                p["amount"] * p["probability"]
                for p in stage["recipe"]["products"]
                if p["name"] == product
            )
            total = stage["crafts_per_second"] * amount
        else:
            total = plan["raw_inputs"][product]
        capacities[product] = [[name, total / len(names)] for name in names]

    def connect(product, dst, demand, fluid):
        for source in capacities[product]:
            if demand <= 1e-8:
                break
            take = min(demand, source[1])
            if take > 1e-8:
                edge(source[0], dst, product, fluid)
                demand -= take
                source[1] -= take
        if demand > 1e-7:
            raise PipelineError(f"Insufficient planned supply of {product}: {demand}")

    for product, stage in plan["stages"].items():
        for ingredient in stage["recipe"]["ingredients"]:
            for dst in suppliers[product]:
                demand = ingredient["amount"] * stage["crafts_per_second"] / stage["count"]
                connect(ingredient["name"], dst, demand, ingredient["type"] == "fluid")
        for byproduct in stage["recipe"]["products"]:
            if byproduct["name"] != product:
                # Every coproduct gets a real storage sink, never a hidden resource source.
                for src in suppliers[product]:
                    name = f"waste_{src}_{byproduct['name'].replace('-', '_')}"
                    graph.add_node(Node(name, NodeKind.OUTPUT))
                    nodes[name] = {"product": byproduct["name"], "sink": True}
                    edge(src, name, byproduct["name"], byproduct["type"] == "fluid")
    graph.add_node(Node("final_output", NodeKind.OUTPUT))
    nodes["final_output"] = {"product": task.product, "sink": True}
    fluid_target = task.product in {"water", "crude-oil"} or any(
        p["name"] == task.product and p["type"] == "fluid"
        for s in plan["stages"].values()
        for p in s["recipe"]["products"]
    )
    for src in suppliers[task.product]:
        edge(src, "final_output", task.product, fluid_target)

    # Extend the upstream router with the actual refinery footprint and pipe ports.
    geom.SIZE["oil-refinery"] = (5, 5)
    geom.FLUID_BOX["oil-refinery"] = [
        ((c["position"]["x"], c["position"]["y"]), c["direction"], box["production_type"])
        for box in catalog["entities"]["oil-refinery"]["fluidboxes"]
        for c in box["connections"]
    ]
    old_proto, old_nets, old_route = router._node_proto, router._build_nets, router._route_fluid_net
    old_place = router._place

    def place(g, gap):
        layout, bodies, sinks = old_place(g, gap)
        columns = {}
        for body in bodies.values():
            columns.setdefault(body.x, []).append(body)
        for column in columns.values():
            bottom = -float("inf")
            for body in sorted(column, key=lambda b: b.y):
                body.y = max(body.y, bottom + 5)
                bottom = body.y + body.size[1]
        return layout, bodies, sinks

    def proto(g, name, sinks):
        return nodes[name].get("machine") or old_proto(g, name, sinks)

    def nets(g, bodies):
        belts, _ = old_nets(g, bodies)
        groups = {}
        for e in g.edges:
            if e.fluid:
                product = edge_products[(e.src, e.dst)]
                group = groups.setdefault(product, [])
                for endpoint in ((e.src, "output"), (e.dst, "input")):
                    if endpoint not in group:
                        group.append(endpoint)
        return belts, [router._FluidNet(f"f:{p}", ports, p) for p, ports in sorted(groups.items())]

    def fluid_ports(ctx, state, net, pres):
        saved = ctx.boxes
        ctx.boxes = dict(saved)
        try:
            for name, want in net.ports:
                data = nodes[name]
                if "recipe" not in data:
                    continue
                recipe = data["recipe"]
                items = recipe["ingredients"] if want == "input" else recipe["products"]
                fluid_names = [p["name"] for p in items if p["type"] == "fluid"]
                if net.fluid not in fluid_names:
                    raise PipelineError(f"No {net.fluid} {want} on {name}")
                index = fluid_names.index(net.fluid)
                ports = [p for p in saved.get(name, []) if p[1] == want]
                # Base oil processing reserves the first refinery input for water
                # and first two outputs for heavy/light oil, even when unused.
                if data["machine"] == "oil-refinery" and recipe["name"] == "basic-oil-processing":
                    index = 1 if want == "input" else 2
                if index >= len(ports):
                    raise PipelineError(f"Missing physical fluid port {name}:{net.fluid}")
                ctx.boxes[name] = [ports[index]]
            return old_route(ctx, state, net, pres)
        finally:
            ctx.boxes = saved

    router._node_proto, router._build_nets, router._route_fluid_net = proto, nets, fluid_ports
    router._place = place
    try:
        layout = router._compile_at(graph, 10)
        static = verifier.verify(graph, layout)
        _, overlaps = verifier._occupancy(layout)
        if overlaps:
            raise PipelineError(f"Layout overlap: {sorted(overlaps)[:5]}")
        raw_ports = []
        entities = to_blueprint(layout, label=task.task_id)["blueprint"]
        for entity, placed in zip(entities["entities"], layout.entities):
            # Same one-tile geometry, with researched bulk-inserter capacity.
            if entity["name"] == "inserter":
                entity["name"] = "bulk-inserter"
            name = placed.meta.get("node")
            if name and nodes[name].get("raw"):
                raw_ports.append(
                    {
                        "entity_number": entity["entity_number"],
                        "product": nodes[name]["product"],
                        "position": entity["position"],
                        "rate": plan["raw_inputs"][nodes[name]["product"]]
                        / len(suppliers[nodes[name]["product"]]),
                    }
                )
            if name and "recipe" in nodes[name] and placed.proto != "electric-furnace":
                entity["recipe"] = nodes[name]["recipe"]["name"]
        # Controlled input for the two extraction tasks must be replaced by real
        # mining even in MVP; extraction mode replaces all raw input ports.
        for port in raw_ports:
            if port["product"] == task.product:
                port["requires_extraction"] = True
        body = {"blueprint": entities}
        from draftsman.utils import JSON_to_string

        blueprint = JSON_to_string(body)
        bounds = {
            "left": min(e.x for e in layout.entities),
            "top": min(e.y for e in layout.entities),
            "right": max(e.x + e.size[0] for e in layout.entities),
            "bottom": max(e.y + e.size[1] for e in layout.entities),
        }
        return {
            "blueprint": blueprint,
            "plan": plan,
            "ports": raw_ports,
            "bounds": bounds,
            "static_report": static.format(),
            "backend": "fgr-v3+draftsman",
            "spec_sha256": fingerprint(plan),
            "entities": entities["entities"],
        }
    finally:
        router._node_proto, router._build_nets, router._route_fluid_net = (
            old_proto,
            old_nets,
            old_route,
        )
        router._place = old_place
