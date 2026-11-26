"""Deterministic bounded routing over surveyed terrain; no terrain is rewritten."""

from __future__ import annotations

import heapq

from .core import PipelineError

DIRS = ((0, -1, 0), (1, 0, 4), (0, 1, 8), (-1, 0, 12))


def route(start, goal, blocked, bounds):
    left, top, right, bottom = bounds
    queue = [(0, 0, start)]
    costs, previous = {start: 0}, {}
    while queue:
        _, cost, point = heapq.heappop(queue)
        if cost != costs[point]:
            continue
        if point == goal:
            path = [point]
            while point in previous:
                point = previous[point]
                path.append(point)
            return path[::-1]
        for dx, dy, _ in DIRS:
            nxt = (point[0] + dx, point[1] + dy)
            if not (left <= nxt[0] <= right and top <= nxt[1] <= bottom):
                continue
            if nxt != goal and nxt in blocked:
                continue
            new = cost + 1
            if new < costs.get(nxt, float("inf")):
                costs[nxt] = new
                previous[nxt] = point
                heuristic = abs(goal[0] - nxt[0]) + abs(goal[1] - nxt[1])
                heapq.heappush(queue, (new + heuristic, new, nxt))
    raise PipelineError(f"No collision-free route from {start} to {goal}")
