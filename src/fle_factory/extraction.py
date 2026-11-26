from __future__ import annotations

import json
import math

from .core import PipelineError
from .routing import DIRS, route


def literal(value):
    return "helpers.json_to_table(" + json.dumps(json.dumps(value)) + ")"


def create(game, name, position, direction=0, **extra):
    spec = {"name": name, "position": position, "direction": direction, "force": "player", **extra}
    return game.lua(
        "local a="
        + literal(spec)
        + "; local s=game.surfaces[1]; assert(s.can_place_entity(a),'Cannot place '..a.name); local e=s.create_entity(a); assert(e); return {position=e.position,unit_number=e.unit_number}"
    )


def connect(game, start, goal, fluid=False):
    start, goal = tuple(map(math.floor, start)), tuple(map(math.floor, goal))
    bounds = (
        min(start[0], goal[0]) - 32,
        min(start[1], goal[1]) - 32,
        max(start[0], goal[0]) + 32,
        max(start[1], goal[1]) + 32,
    )
    survey = game.script(
        "survey.lua", area=[[bounds[0], bounds[1]], [bounds[2] + 1, bounds[3] + 1]]
    )
    blocked = {tuple(p) for p in survey}
    # Endpoints touch their own producer and receiver; permit their immediate apron.
    for x, y in (start, goal):
        blocked.discard((x, y))
        for dx, dy, _ in DIRS:
            point = {"x": x + dx + 0.5, "y": y + dy + 0.5}
            if game.lua(
                "return game.surfaces[1].can_place_entity("
                + literal({"name": "pipe" if fluid else "transport-belt", "position": point})
                + ")"
            ):
                blocked.discard((x + dx, y + dy))
    path = route(start, goal, blocked, bounds)
    specs = []
    for index, point in enumerate(path):
        if fluid:
            direction = 0
        else:
            other = path[index + 1] if index + 1 < len(path) else goal
            delta = (other[0] - point[0], other[1] - point[1])
            direction = next((d for dx, dy, d in DIRS if (dx, dy) == delta), 4)
        specs.append(
            {
                "name": "pipe" if fluid else "transport-belt",
                "position": {"x": point[0] + 0.5, "y": point[1] + 0.5},
                "direction": direction,
                "force": "player",
            }
        )
    for index in range(0, len(specs), 100):
        game.lua(
            "local s=game.surfaces[1]; for _,a in pairs("
            + literal(specs[index : index + 100])
            + ") do local old=s.find_entity(a.name,a.position); if not old then assert(s.can_place_entity(a),'Route collision');assert(s.create_entity(a)) end end;return true"
        )
    return path


def add_extraction(game, ports, mode):
    records = []
    for port in ports:
        if mode != "extraction" and not port.get("requires_extraction"):
            continue
        product, pos = port["product"], port["position"]
        fluid = product in {"water", "crude-oil"}
        game.lua(
            "local s=game.surfaces[1];local p="
            + literal(pos)
            + ";local e=s.find_entity('"
            + ("infinity-pipe" if fluid else "infinity-chest")
            + "',p);assert(e,'Missing raw input port'); e.destroy();return true"
        )
        create(game, "pipe" if fluid else "steel-chest", pos)
        if not fluid:
            # One vanilla input loader supplies the boundary chest; the generator
            # already uses a vanilla output loader on the opposite face.
            loader = {"x": pos["x"] - 1.5, "y": pos["y"]}
            create(game, "loader", loader, 4, type="input")
            goal = (pos["x"] - 3, pos["y"])
        else:
            # Connect to a free neighbouring pipe tile, retaining the existing pipe.
            goal = (pos["x"] - 1, pos["y"])
        sources = []
        if product == "water":
            source = game.lua(
                "local s=game.surfaces[1];local candidates=s.find_tiles_filtered{position="
                + literal(pos)
                + ",radius=700,collision_mask='water_tile'};table.sort(candidates,function(a,b) local da=(a.position.x-"
                + str(pos["x"])
                + ")^2+(a.position.y-"
                + str(pos["y"])
                + ")^2;local db=(b.position.x-"
                + str(pos["x"])
                + ")^2+(b.position.y-"
                + str(pos["y"])
                + ")^2;return da<db end); for _,t in pairs(candidates) do for _,d in pairs{0,4,8,12} do local a={name='offshore-pump',position={t.position.x+.5,t.position.y+.5},direction=d,force='player'};if s.can_place_entity(a) then local e=s.create_entity(a);return {position=e.position,direction=e.direction} end end end;error('No accessible offshore pump position')"
            )
            # The base offshore pump's output is one tile behind its centre.
            dx, dy = next((dx, dy) for dx, dy, d in DIRS if d == source["direction"])
            sources.append((source["position"]["x"] - dx, source["position"]["y"] - dy))
        else:
            resources = game.lua(
                "local p="
                + literal(pos)
                + ";local out={};for _,e in pairs(game.surfaces[1].find_entities_filtered{name="
                + json.dumps(product)
                + ",type='resource'}) do out[#out+1]={position=e.position,amount=e.amount} end;table.sort(out,function(a,b)local da=(a.position.x-p.x)^2+(a.position.y-p.y)^2;local db=(b.position.x-p.x)^2+(b.position.y-p.y)^2;if da==db then if a.position.x==b.position.x then return a.position.y<b.position.y end;return a.position.x<b.position.x end;return da<db end);return out"
            )
            if not resources:
                raise PipelineError(f"No original FLE resource: {product}")
            needed = 1 if fluid else math.ceil(port["rate"] / 0.5)
            for resource in resources:
                if len(sources) >= needed:
                    break
                point = resource["position"]
                name = "pumpjack" if fluid else "electric-mining-drill"
                can = game.lua(
                    "return game.surfaces[1].can_place_entity("
                    + literal(
                        {
                            "name": name,
                            "position": point,
                            "direction": 0 if fluid else 8,
                            "force": "player",
                        }
                    )
                    + ")"
                )
                if not can:
                    continue
                create(game, name, point, 0 if fluid else 8)
                sources.append(
                    (point["x"] + (1 if fluid else 0), point["y"] + (-2 if fluid else 2))
                )
            if len(sources) < needed:
                raise PipelineError(f"Insufficient accessible mining area for {product}")
        paths = []
        for start in sources:
            # Each source connects to the same boundary inlet. Existing same-product
            # routes may merge at the endpoint; different input ports stay separate.
            paths.append(connect(game, start, goal, fluid))
        records.append(
            {"product": product, "rate": port["rate"], "sources": sources, "paths": paths}
        )
    return records
