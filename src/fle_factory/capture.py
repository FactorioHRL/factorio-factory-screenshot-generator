from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time

from PIL import Image

from .core import ROOT, VERSIONS, Box, PipelineError, digest, fingerprint, write_json


def frames(box: Box):
    zoom = min(2560 / (32 * box.width * 1.2), 1440 / (32 * box.height * 1.2))
    result = [
        {
            "position": box.center,
            "zoom": zoom,
            "resolution": {"x": 2560, "y": 1440},
            "kind": "overview",
        }
    ]
    if zoom * 32 < 8:
        width, height = 2560 / 8, 1440 / 8
        nx = max(1, math.ceil((box.width - width) / (width * 0.9)) + 1)
        ny = max(1, math.ceil((box.height - height) / (height * 0.9)) + 1)
        for row in range(ny):
            for column in range(nx):
                x = box.left + width / 2 + column * max(0, box.width - width) / max(1, nx - 1)
                y = box.top + height / 2 + row * max(0, box.height - height) / max(1, ny - 1)
                result.append(
                    {
                        "position": {"x": x, "y": y},
                        "zoom": 0.25,
                        "resolution": {"x": 2560, "y": 1440},
                        "kind": f"detail_{row:02}_{column:02}",
                    }
                )
    return result


def validate_png(path: Path):
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != (2560, 1440):
            raise PipelineError(f"Invalid screenshot: {path}")
        image.verify()


class Renderer:
    def __init__(self, binary: Path):
        self.binary = binary.resolve()
        self.processes = []
        self.log = None
        self.container = None

    def start(self):
        from .environment import client_version, renderer_image

        version = client_version(self.binary)
        if f"Version: {VERSIONS['factorio']} " not in version or "headless" in version.lower():
            raise PipelineError("A graphics-enabled Factorio 2.0.73 binary is required")
        runtime = ROOT / ".runtime/client"
        runtime.mkdir(parents=True, exist_ok=True)
        (runtime / "config.ini").write_text(
            "[path]\nread-data="
            + str(self.binary.parents[2] / "data")
            + "\nwrite-data="
            + str(runtime)
            + "\n[other]\ncheck-updates=false\n[graphics]\nfull-screen=false\n"
        )
        # Local, unauthenticated LAN identity; no Steam credentials are stored.
        if not (runtime / "player-data.json").exists():
            (runtime / "player-data.json").write_text(
                json.dumps(
                    {"service-username": "fle-renderer", "service-token": "", "last-played": {}}
                )
            )
        self.log = (runtime / "renderer.log").open("w")
        client_args = [
            str(self.binary),
            "--config",
            str(runtime / "config.ini"),
            "--mod-directory",
            str(runtime / "mods"),
            "--mp-connect",
            "127.0.0.1:34297",
            "--disable-audio",
            "--force-graphics-preset",
            "low",
        ]
        image = renderer_image()
        if image:
            import uuid

            self.container = "fle-factory-renderer-" + uuid.uuid4().hex[:12]
            args = [
                "docker",
                "run",
                "--rm",
                "--init",
                "--name",
                self.container,
                "--network",
                "host",
                "--user",
                f"{os.getuid()}:{os.getgid()}",
                "-e",
                f"HOME={runtime}",
                "-v",
                f"{ROOT}:{ROOT}",
                "-w",
                str(runtime),
            ]
            install_root = self.binary.parents[2]
            if not install_root.is_relative_to(ROOT):
                args += ["-v", f"{install_root}:{install_root}:ro"]
            self.processes.append(
                subprocess.Popen(args + [image] + client_args, stdout=self.log, stderr=self.log)
            )
            return
        if not shutil.which("Xvfb"):
            raise PipelineError("Run python scripts/setup_renderer.py")
        # Let Xvfb allocate a free display, never commandeer the user's display.
        read_fd, write_fd = os.pipe()
        xvfb = subprocess.Popen(
            [
                "Xvfb",
                "-displayfd",
                str(write_fd),
                "-screen",
                "0",
                "2560x1440x24",
                "-nolisten",
                "tcp",
            ],
            pass_fds=(write_fd,),
            stdout=self.log,
            stderr=self.log,
        )
        os.close(write_fd)
        self.processes.append(xvfb)
        import select

        if not select.select([read_fd], [], [], 15)[0]:
            os.close(read_fd)
            raise PipelineError("Xvfb startup timeout")
        display = os.read(read_fd, 32).decode().strip()
        os.close(read_fd)
        env = {**os.environ, "DISPLAY": ":" + display, "LIBGL_ALWAYS_SOFTWARE": "1"}
        client = subprocess.Popen(
            [
                str(self.binary),
                "--config",
                str(runtime / "config.ini"),
                "--mod-directory",
                str(runtime / "mods"),
                "--mp-connect",
                "127.0.0.1:34297",
                "--disable-audio",
            ],
            env=env,
            stdout=self.log,
            stderr=self.log,
        )
        self.processes.append(client)

    def capture(self, game, task_id, box, directory):
        overview = frames(box)[0]
        half_width = 2560 / (64 * overview["zoom"]) + 2
        half_height = 1440 / (64 * overview["zoom"]) + 2
        area = [
            [box.center["x"] - half_width, box.center["y"] - half_height],
            [box.center["x"] + half_width, box.center["y"] + half_height],
        ]
        game.lua(
            "game.forces.player.chart(game.surfaces[1],helpers.json_to_table("
            + json.dumps(json.dumps(area))
            + "));return true"
        )

        token = fingerprint(
            {"task": task_id, "tick": game.stats("iron-ore")["tick"], "directory": str(directory)}
        )[:16]
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if any(p.poll() is not None for p in self.processes):
                raise PipelineError("Renderer process exited; see .runtime/client/renderer.log")
            ready = game.lua(
                "local out={}; for _,p in pairs(game.connected_players) do out[#out+1]=p.index end; return out"
            )
            if ready:
                break
            # Joining clients cause an automatic server save. Never install a
            # Lua closure in storage while that save may be in progress.
            game.lua("if game.tick_paused then game.ticks_to_run=1 end;return true")
            time.sleep(0.2)
        else:
            raise PipelineError("Graphics client did not connect")
        result = []
        for frame in frames(box):
            filename = (
                f"factory_{task_id}"
                + ("" if frame["kind"] == "overview" else "_" + frame["kind"])
                + ".png"
            )
            relative = f"fle-factory/{token}/{filename}"
            args = {k: v for k, v in frame.items() if k != "kind"}
            args.update(
                path=relative,
                by_player=ready[0],
                surface=1,
                show_gui=False,
                show_entity_info=False,
                hide_clouds=True,
                hide_fog=True,
                hide_health_bars=True,
                daytime=0,
                force_render=True,
            )
            source = ROOT / ".runtime/client/script-output" / relative
            source.unlink(missing_ok=True)
            capture_tick = game.lua(
                "game.take_screenshot(helpers.json_to_table("
                + json.dumps(json.dumps(args))
                + ")); game.set_wait_for_screenshots_to_finish(); return game.tick"
            )
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                try:
                    validate_png(source)
                    break
                except (FileNotFoundError, OSError):
                    if any(p.poll() is not None for p in self.processes):
                        raise PipelineError("Graphics client exited during capture")
                    time.sleep(0.2)
            else:
                raise PipelineError("Screenshot was not written by the native renderer")
            shutil.copy2(source, directory / filename)
            result.append(
                {
                    "file": filename,
                    "sha256": digest(directory / filename),
                    "tick": capture_tick,
                    **frame,
                }
            )
        write_json(directory / "frames.json", result)
        return result

    def close(self):
        if self.container:
            subprocess.run(
                ["docker", "stop", "--timeout", "5", self.container],
                capture_output=True,
                timeout=20,
            )
        for process in reversed(self.processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        if self.log:
            self.log.close()
