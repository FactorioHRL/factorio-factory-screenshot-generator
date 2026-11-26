from __future__ import annotations

from .core import RAW, PipelineError


def audit_inputs(game, task, mode):
    products = game.lua(
        "local out={};for _,e in pairs(game.surfaces[1].find_entities_filtered{name='infinity-chest'}) do for i=1,100 do local f=e.get_infinity_container_filter(i);if f then out[#out+1]=f.name end end end;for _,e in pairs(game.surfaces[1].find_entities_filtered{name='infinity-pipe'}) do local f=e.get_infinity_pipe_filter();if f then out[#out+1]=f.name end end;return out"
    )
    if mode == "extraction" and products:
        raise PipelineError("Controlled source remained in extraction mode")
    if any(p not in RAW or p == task.product for p in products):
        raise PipelineError("Forbidden controlled product source")
    return products


def measure(game, task, warmup=120):
    game.pause()
    warmup_start = game.stats(task.product)["tick"]
    game.advance(warmup * 60)
    windows = []
    for _ in range(3):
        before = game.stats(task.product)
        game.advance(task.window_seconds * 60)
        after = game.stats(task.product)
        if after["tick"] - before["tick"] != task.window_seconds * 60:
            raise PipelineError("Measurement window tick mismatch")
        output = after["produced"] - before["produced"]
        windows.append(
            {"before": before, "after": after, "output": output, "passed": output >= task.quota}
        )
    return {
        "warmup_start_tick": warmup_start,
        "warmup_ticks": warmup * 60,
        "windows": windows,
        "passed": all(w["passed"] for w in windows),
    }
