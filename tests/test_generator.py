import json

import pytest

from fle_factory.core import ROOT
from fle_factory.generator import generate
from fle_factory.tasks import load_tasks


@pytest.mark.parametrize("task_id", ["iron_gear_wheel_throughput", "iron_ore_throughput"])
def test_blueprint_contains_only_raw_controlled_inputs_and_valid_wire_references(task_id):
    if not (ROOT / ".runtime/fgr").exists():
        pytest.skip("run bootstrap first")
    from draftsman.utils import string_to_JSON

    result = generate(
        load_tasks()[task_id], json.loads((ROOT / "config/prototypes-2.0.73.json").read_text())
    )
    bp = string_to_JSON(result["blueprint"])["blueprint"]
    numbers = {e["entity_number"] for e in bp["entities"]}
    assert len(numbers) == len(bp["entities"])
    assert all(w[0] in numbers and w[2] in numbers for w in bp.get("wires", []))
    assert {p["product"] for p in result["ports"]} == {"iron-ore"}
    assert all(
        p.get("requires_extraction", False) == (task_id == "iron_ore_throughput")
        for p in result["ports"]
    )
    assert "=> PASS" in result["static_report"]
