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
LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)" docker compose up -d server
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
