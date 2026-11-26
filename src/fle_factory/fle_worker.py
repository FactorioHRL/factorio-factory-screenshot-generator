"""Separate process so an upstream verifier timeout can actually be terminated."""

import contextlib
import json
import sys
import traceback


def main():
    channel = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        from fle.env import FactorioInstance
        from fle.eval.tasks.task_factory import TaskFactory
        from .game import Game

        instance = FactorioInstance(
            address="127.0.0.1", tcp_port=27115, fast=True, reset_speed=10, reset_paused=True
        )
        task = TaskFactory.create_task(sys.argv[1])
        task.setup(instance)
        game = Game()
        game.pause()
    print(json.dumps({"ready": True}), file=channel, flush=True)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if request["operation"] == "close":
                break
            if request["operation"] != "verify":
                raise ValueError("Unknown operation")
            with contextlib.redirect_stdout(sys.stderr):
                # The pinned verifier uses FLE's normal wall-time simulation policy.
                # Do not alter verify(), its sleep tool, or its production metric.
                # Upstream sleep converts game seconds to wall time using the
                # requested speed. At accelerated speed a busy host can fall
                # behind; use real-time speed for the independent FLE verdict.
                instance.game_control.set_speed(1)
                instance.game_control.unpause()
                before = game.stats(task.throughput_entity)
                try:
                    response = task.verify(0, instance, {})
                finally:
                    instance.game_control.pause()
                after = game.stats(task.throughput_entity)
            print(
                json.dumps(
                    {
                        "success": bool(response.success),
                        "meta": response.meta,
                        "before": before,
                        "after": after,
                    }
                ),
                file=channel,
                flush=True,
            )
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            print(json.dumps({"error": str(exc)}), file=channel, flush=True)
    instance.cleanup()


if __name__ == "__main__":
    main()
