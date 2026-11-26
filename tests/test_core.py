import json

import pytest

from fle_factory.capture import frames, validate_png
from fle_factory.core import ROOT, Box, PipelineError, Task
from fle_factory.recipes import RecipePlanner
from fle_factory.routing import route
from fle_factory.tasks import load_tasks
from fle_factory.validation import measure


@pytest.fixture
def catalog():
    return json.loads((ROOT / "config/prototypes-2.0.73.json").read_text())


def test_pinned_registry_matches_export():
    tasks = load_tasks()
    assert len(tasks) == 24
    assert [t.to_dict() for t in tasks.values()] == json.loads(
        (ROOT / "config/tasks.json").read_text()
    )
    assert tasks["sufuric_acid_throughput"].product == "sulfuric-acid"
    assert tasks["sufuric_acid_throughput"].rate == 250 / 60
    assert tasks["iron_ore_throughput"].rate == 16 / 60


def test_all_recipe_graphs_resolve_to_raw_inputs(catalog):
    planner = RecipePlanner(catalog)
    for task in load_tasks().values():
        plan = planner.plan(task, 1.25)
        assert set(plan["raw_inputs"]) <= {
            "iron-ore",
            "copper-ore",
            "stone",
            "coal",
            "water",
            "crude-oil",
        }
        assert all(s["count"] > 0 for s in plan["stages"].values())
        if task.product not in {"iron-ore", "crude-oil"}:
            assert task.product not in plan["raw_inputs"]


def test_gears_include_smelting_and_scaled_ore_demand(catalog):
    plan = RecipePlanner(catalog).plan(load_tasks()["iron_gear_wheel_throughput"], 1.5)
    assert plan["raw_inputs"] == pytest.approx({"iron-ore": 0.8})
    assert plan["stages"]["iron-plate"]["machine"] == "electric-furnace"


def test_oil_coproducts_not_discarded_by_resolver(catalog):
    plan = RecipePlanner(catalog).plan(load_tasks()["utility_science_pack_throughput"], 1.25)
    assert plan["stages"]["heavy-oil"]["recipe"]["name"] == "advanced-oil-processing"
    assert {p["name"] for p in plan["stages"]["heavy-oil"]["recipe"]["products"]} == {
        "heavy-oil",
        "light-oil",
        "petroleum-gas",
    }


def test_catalog_version_mismatch(catalog):
    catalog["version"] = "2.1.0"
    with pytest.raises(PipelineError):
        RecipePlanner(catalog)


def test_detail_frames_cover_large_factory():
    box = Box(-100, -200, 1300, 500)
    result = frames(box)
    assert result[0]["zoom"] * 32 < 8
    details = result[1:]
    assert details
    for x in range(-100, 1301, 20):
        for y in range(-200, 501, 20):
            assert any(
                abs(f["position"]["x"] - x) <= 160 and abs(f["position"]["y"] - y) <= 90
                for f in details
            )


def test_overview_contains_factory_with_margin():
    box = Box(-12, -5, 40, 100)
    frame = frames(box)[0]
    assert 2560 / (32 * frame["zoom"]) >= box.width * 1.2
    assert 1440 / (32 * frame["zoom"]) >= box.height * 1.2
    assert frame["position"] == box.center


def test_route_avoids_obstacles_and_is_deterministic():
    blocked = {(2, 0), (2, 1), (2, 2)}
    a = route((0, 1), (4, 1), blocked, (0, -1, 4, 3))
    assert not set(a) & blocked
    assert a == route((0, 1), (4, 1), blocked, (0, -1, 4, 3))
    assert all(abs(x[0] - y[0]) + abs(x[1] - y[1]) == 1 for x, y in zip(a, a[1:]))
    with pytest.raises(PipelineError):
        route((0, 1), (4, 1), {(2, y) for y in range(-1, 4)}, (0, -1, 4, 3))


class Measurements:
    def __init__(self, outputs):
        self.tick = 0
        self.count = 0
        self.outputs = iter(outputs)

    def pause(self):
        pass

    def advance(self, ticks):
        self.tick += ticks
        if ticks == 3600:
            self.count += next(self.outputs)

    def stats(self, _):
        return {"tick": self.tick, "produced": self.count, "consumed": 0}


def test_stability_rejects_one_failing_window_even_after_large_burst():
    task = Task("test", "iron-plate", 16)
    result = measure(Measurements([100, 15, 16]), task)
    assert not result["passed"]
    assert [w["output"] for w in result["windows"]] == [100, 15, 16]
    assert result["windows"][0]["before"]["tick"] == 7200
    assert result["windows"][-1]["after"]["tick"] == 18000
    assert measure(Measurements([16, 17, 16]), task)["passed"]


def test_png_validation_rejects_wrong_resolution(tmp_path):
    from PIL import Image

    path = tmp_path / "image.png"
    Image.new("RGB", (10, 10)).save(path)
    with pytest.raises(PipelineError):
        validate_png(path)
