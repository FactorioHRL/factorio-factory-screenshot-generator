from __future__ import annotations

import json
import time
from pathlib import Path

from .core import VERSIONS, PipelineError


class Game:
    def __init__(self, host="127.0.0.1", port=27115, timeout=30):
        from factorio_rcon import RCONClient

        self.client = RCONClient(host, port, "factorio", timeout=timeout)

    def close(self):
        self.client.close()

    def lua(self, body):
        response = self.client.send_command(
            "/silent-command local ok,result=pcall(function() "
            + body
            + " end); rcon.print(helpers.table_to_json({ok=ok,result=result}))"
        )
        try:
            result = json.loads(response)
        except (ValueError, TypeError) as exc:
            raise PipelineError(f"Invalid Lua/RCON reply: {response}") from exc
        if not result["ok"]:
            raise PipelineError(str(result.get("result")))
        return result.get("result")

    def script(self, name, **values):
        script = (Path(__file__).parent / "lua" / name).read_text()
        return self.lua(
            "local args=helpers.json_to_table(" + json.dumps(json.dumps(values)) + "); " + script
        )

    def identity(self):
        return self.lua(
            "return {version=script.active_mods.base,mods=script.active_mods,tick=game.tick}"
        )

    def pause(self):
        self.lua("game.tick_paused=true; return game.tick")

    def advance(self, ticks, timeout=180):
        if ticks <= 0 or int(ticks) != ticks:
            raise PipelineError("Tick advance must be a positive integer")
        before = self.lua(
            "assert(game.tick_paused); game.ticks_to_run=0; local t=game.tick; local old=script.get_event_handler(defines.events.on_tick); "
            f"local stop=t+{ticks}; storage.factory_tick_restore=function() script.on_event(defines.events.on_tick,old);storage.factory_tick_restore=nil end; "
            "script.on_event(defines.events.on_tick,function(event) if old then old(event) end; if game.tick>=stop then game.tick_paused=true;storage.factory_tick_restore() end end); "
            "game.tick_paused=false;return t"
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = self.lua("return {tick=game.tick,paused=game.tick_paused}")
            if state["paused"]:
                if state["tick"] != before + ticks:
                    raise PipelineError("Simulation advanced an unexpected number of ticks")
                return state["tick"]
            time.sleep(0.05)
        self.pause()
        self.lua(
            "if storage.factory_tick_restore then storage.factory_tick_restore() end;return true"
        )
        raise PipelineError(f"Simulation timeout after {timeout}s")

    def stats(self, product):
        return self.lua(
            "local s=game.surfaces[1]; local f=game.forces.player; local p="
            + json.dumps(product)
            + "; local stats=prototypes.fluid[p] and f.get_fluid_production_statistics(s) or f.get_item_production_statistics(s); "
            "return {tick=game.tick,produced=stats.input_counts[p] or 0,consumed=stats.output_counts[p] or 0}"
        )

    def catalog(self):
        return self.script("catalog.lua")

    def save(self, name):
        self.lua("game.server_save(" + json.dumps(name) + "); return true")

    def build(self, blueprint, offset):
        # Chunk to avoid the RCON packet size ceiling on large science layouts.
        self.lua("storage.factory_blueprint='' ; return true")
        for start in range(0, len(blueprint), 8000):
            self.lua(
                "storage.factory_blueprint=storage.factory_blueprint.."
                + json.dumps(blueprint[start : start + 8000])
                + "; return true"
            )
        return self.script("build.lua", offset=offset)

    def assert_version(self):
        identity = self.identity()
        if identity["version"] != VERSIONS["factorio"]:
            raise PipelineError(
                f"Expected Factorio {VERSIONS['factorio']}, got {identity['version']}"
            )
        if set(identity["mods"]) != {"base"}:
            raise PipelineError(f"Unexpected server mods: {identity['mods']}")
        return identity


def connect_wait(timeout=60):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            game = Game()
            game.assert_version()
            return game
        except Exception as exc:
            last = exc
            time.sleep(0.25)
    raise PipelineError(f"Server not ready: {last}")
