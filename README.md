# Factorio Factory Screenshot Generator

This project provides tooling for generating Factorio factories for the Factorio
Learning Environment (FLE) Lab-Play throughput tasks. The local server runs
Factorio 2.0.73 with the FLE lab scenario. The upstream source revisions and
server image digest are pinned in [config/versions.json](config/versions.json).

## Start the lab server

On Linux x86-64, install Python 3.12, Git, and Docker with the Compose plugin.
From the repository root, run:

```sh
python3.12 scripts/bootstrap.py
export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
docker compose up -d server
docker compose logs -f server
```

Bootstrap exports the pinned FLE and factory compiler sources into `.runtime/`.
It uses a sibling `factorio-learning-environment` checkout if present, or clones
the upstream repository. Use `--fle-source` to point to a different checkout
that contains the pinned FLE revision.

Compose binds RCON to `127.0.0.1:27115` and the game port to
`127.0.0.1:34297` (UDP). Run `docker compose stop server` to stop the server.

## Generate a blueprint

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run
from the repository root:

```sh
python3.12 scripts/bootstrap.py
uv sync --locked
uv run --locked fle-factory tasks
uv run --locked fle-factory generate --task iron_gear_wheel_throughput
```

Blueprint generation runs without a Factorio server. The generator reads the
pinned FLE Lab-Play task registry and uses the bundled
[Factorio 2.0.73 prototype catalog](config/prototypes-2.0.73.json), exported
from the base game using [catalog.lua](src/fle_factory/lua/catalog.lua). Use
`--all` to generate candidates for every task or `--output` to change the
destination from `artifacts/generated/`.

Each candidate includes a blueprint string and its planned inputs. The
generation report records successes and failures.
Throughput still needs to be measured in the game.

## Validate a factory and capture a screenshot

Start the lab server and sync the Python dependencies as shown above. Then
build the Xvfb/Mesa renderer and install the full Linux x64 Factorio 2.0.73
client from your [Factorio account](https://www.factorio.com/download/archive/2.0.73):

```sh
uv run --locked python scripts/setup_renderer.py
uv run --locked python scripts/install_client.py ~/Downloads/factorio_linux_2.0.73.tar.xz
uv run --locked fle-factory doctor
uv run --locked fle-factory run --task iron_gear_wheel_throughput --mode controlled --run-id example
```

Use `--client /path/to/bin/x64/factorio` with an existing installation. In
`controlled` mode the runner supplies raw materials and builds the production
chain in the game. In `extraction` mode it connects the factory to resource
sites on the map. The runner measures three consecutive 60-second windows of
game time after a two-minute warm-up and runs the pinned FLE verifier.

A successful run writes a native 2560×1440 PNG, a blueprint, a game save,
and measurement metadata under `artifacts/`. The command prints the run
directory. Use it with `fle-factory report <run-directory>` or
`fle-factory export <run-directory> <destination>`. Both commands return a
nonzero status for an incomplete set of tasks. The export still copies
verified screenshots from that set.

`--simulation-only` runs the measurements without the graphics client.
Its results are provisional and excluded from screenshot export.

## Capture again from a verified save

With the renderer and Factorio client installed, pass the task subdirectory
of a successful run. The script loads a copy of its saved game:

```sh
uv run --locked python scripts/render_saved.py <verified-task-directory>
```

Pass `--client /path/to/bin/x64/factorio` to use an existing installation.
The script uses the local lab server and stops it when the replay ends.
It writes the new PNGs, frame metadata, and source save hash to a new
`replays/capture-*/` directory inside the task directory. The verified
save, measurements, and original screenshots remain intact.
