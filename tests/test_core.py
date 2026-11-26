import json

import pytest

from fle_factory.core import ROOT, PipelineError
from fle_factory.recipes import RecipePlanner
from fle_factory.tasks import load_tasks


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
