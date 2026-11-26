"""One explicit benchmark supply, physical poles to all factory consumers."""

from __future__ import annotations

import math

from .core import Box, PipelineError
from .extraction import create, literal
from .routing import route


def factory_box(game):
    value = game.lua(
        "local b=nil;for _,e in pairs(game.surfaces[1].find_entities_filtered{force='player'}) do if e.type~='character' and e.name~='electric-energy-interface' and not (storage.factory_power_poles and storage.factory_power_poles[e.unit_number]) then local a=e.bounding_box;if not b then b={left=a.left_top.x,top=a.left_top.y,right=a.right_bottom.x,bottom=a.right_bottom.y} else b.left=math.min(b.left,a.left_top.x);b.top=math.min(b.top,a.left_top.y);b.right=math.max(b.right,a.right_bottom.x);b.bottom=math.max(b.bottom,a.right_bottom.y) end end end;return b"
    )
    if not value:
        raise PipelineError("Factory is empty")
    # Collision boxes omit the tall sprites of power poles. Include their visual
    # envelope before applying the publication margin.
    return Box(value["left"] - 1, value["top"] - 2, value["right"] + 1, value["bottom"] + 1)


def supply(game):
    game.lua(
        "for _,e in pairs(game.surfaces[1].find_entities_filtered{name='electric-energy-interface'}) do e.destroy() end;storage.factory_power_poles={};return true"
    )
    box = factory_box(game)
    source = game.lua(
        "local s=game.surfaces[1];local p=s.find_non_colliding_position('electric-energy-interface',"
        + literal({"x": math.floor(box.left) - 24, "y": math.floor(box.top)})
        + ",12,.5);assert(p,'No external power site');local e=s.create_entity{name='electric-energy-interface',position=p,force='player'};e.power_production=1000000000;e.electric_buffer_size=1000000000;e.energy=1000000000;return e.position"
    )
    first = game.lua(
        "local s=game.surfaces[1];local p=s.find_non_colliding_position('medium-electric-pole',"
        + literal(source)
        + ",4,.5);assert(p);local e=s.create_entity{name='medium-electric-pole',position=p,force='player'};storage.factory_power_poles[e.unit_number]=true;return e.position"
    )
    powered = game.lua(
        "local out={};for _,e in pairs(game.surfaces[1].find_entities_filtered{force='player'}) do if (e.type=='electric-pole' or e.type=='mining-drill' or e.type=='offshore-pump') and not storage.factory_power_poles[e.unit_number] then out[#out+1]={position=e.position,type=e.type,network=e.electric_network_id} end end;return out"
    )
    targets = []
    core_poles = [c["position"] for c in powered if c["type"] == "electric-pole"]
    if core_poles:
        targets.append(
            min(core_poles, key=lambda p: (p["x"] - first["x"]) ** 2 + (p["y"] - first["y"]) ** 2)
        )
    for consumer in powered:
        if consumer["type"] == "electric-pole":
            continue
        else:
            point = game.lua(
                "local s=game.surfaces[1];local p=s.find_non_colliding_position('medium-electric-pole',"
                + literal(consumer["position"])
                + ",4,.5);assert(p,'No mining power site');local e=s.create_entity{name='medium-electric-pole',position=p,force='player'};return e.position"
            )
            targets.append(point)
    # The core substation graph is already wired. Connecting each pole is also a
    # deterministic repair of any disconnected component and covers extraction.
    connected = [first]
    for target in sorted(targets, key=lambda p: (p["x"], p["y"])):
        origin = min(
            connected, key=lambda p: (p["x"] - target["x"]) ** 2 + (p["y"] - target["y"]) ** 2
        )
        if math.hypot(origin["x"] - target["x"], origin["y"] - target["y"]) <= 7:
            connected.append(target)
            continue
        start = (math.floor(origin["x"]), math.floor(origin["y"]))
        goal = (math.floor(target["x"]), math.floor(target["y"]))
        bounds = (
            min(start[0], goal[0]) - 24,
            min(start[1], goal[1]) - 24,
            max(start[0], goal[0]) + 24,
            max(start[1], goal[1]) + 24,
        )
        blocked = {
            tuple(p)
            for p in game.script(
                "survey.lua", area=[[bounds[0], bounds[1]], [bounds[2], bounds[3]]]
            )
        }
        available = game.lua(
            "local out={};local s=game.surfaces[1];for _,p in pairs("
            + literal([list(start), list(goal)])
            + ") do for dx=-3,3 do for dy=-3,3 do if s.can_place_entity{name='medium-electric-pole',position={p[1]+dx+.5,p[2]+dy+.5}} then out[#out+1]={p[1]+dx,p[2]+dy} end end end end;return out"
        )
        blocked.difference_update(tuple(p) for p in available)
        blocked.discard(goal)
        path = route(start, goal, blocked, bounds)
        last = start
        for point in path[1:-1]:
            if abs(point[0] - last[0]) + abs(point[1] - last[1]) >= 5:
                spec = {"x": point[0] + 0.5, "y": point[1] + 0.5}
                created = create(game, "medium-electric-pole", spec)
                if (
                    point[0] < box.left - 2
                    or point[0] > box.right + 2
                    or point[1] < box.top - 2
                    or point[1] > box.bottom + 2
                ):
                    game.lua(
                        f"storage.factory_power_poles[{created['unit_number']}]=true;return true"
                    )
                last = point
                connected.append(spec)
        connected.append(target)
        if target in core_poles:
            connected.extend(core_poles)
    return {
        "mode": "shared-electric-energy-interface",
        "position": source,
        "power_watts": 1000000000,
    }
