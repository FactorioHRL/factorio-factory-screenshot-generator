"""Opt-in real-engine checks; own the same server lock as the runner."""

import fcntl
import json
import os

import pytest

from fle_factory.core import ROOT, PipelineError
from fle_factory.environment import command
from fle_factory.game import connect_wait
from fle_factory.generator import generate
from fle_factory.power import supply
from fle_factory.tasks import load_tasks
from fle_factory.validation import audit_inputs, measure
from fle_factory.worker import FLEWorker

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("FLE_FACTORY_INTEGRATION") != "1",
        reason="set FLE_FACTORY_INTEGRATION=1 for isolated real-engine tests",
    ),
]


@pytest.fixture
def factory(tmp_path):
    with (ROOT / ".runtime/run.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pytest.skip("runner currently owns the isolated server")
        command(["docker", "compose", "restart", "server"], 60)
        game = connect_wait()
        task = load_tasks()["iron_gear_wheel_throughput"]
        worker = FLEWorker(task.task_id, tmp_path)
        try:
            game.pause()
            game.lua("game.speed=10;return true")
            generated = generate(
                task, json.loads((ROOT / "config/prototypes-2.0.73.json").read_text())
            )
            site = game.script("site.lua", bounds=generated["bounds"])
            built = game.build(generated["blueprint"], site)
            assert built["built"] == len(generated["entities"])
            supply(game)
            yield game, task
        finally:
            game.pause()
            worker.close()
            game.close()


def test_positive_real_engine(factory):
    game, task = factory
    assert audit_inputs(game, task, "controlled") == ["iron-ore"]
    assert measure(game, task)["passed"]


@pytest.mark.parametrize(
    "mutation",
    [
        "for _,e in pairs(game.surfaces[1].find_entities_filtered{name='electric-energy-interface'}) do e.power_production=0;e.energy=0 end",
        "for _,e in pairs(game.surfaces[1].find_entities_filtered{name='infinity-chest'}) do e.destroy() end",
        "for _,e in pairs(game.surfaces[1].find_entities_filtered{name='steel-chest'}) do e.insert{name='stone',count=10000} end",
        "for _,e in pairs(game.surfaces[1].find_entities_filtered{type='assembling-machine'}) do e.set_recipe('pipe') end",
    ],
)
def test_broken_factories_do_not_pass(factory, mutation):
    game, task = factory
    game.lua(mutation + ";return true")
    assert not measure(game, task)["passed"]


def test_ready_product_injection_rejected(factory):
    game, task = factory
    game.lua(
        "for _,e in pairs(game.surfaces[1].find_entities_filtered{name='infinity-chest'}) do e.set_infinity_container_filter(1,{name='iron-gear-wheel',count=4800,mode='exactly'}) end;return true"
    )
    with pytest.raises(PipelineError, match="Forbidden"):
        audit_inputs(game, task, "controlled")
