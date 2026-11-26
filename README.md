# FLE Factory Generator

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
