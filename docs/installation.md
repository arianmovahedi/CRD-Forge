# Installation

## Requirements

- Python 3.9 or newer.
- Linux or macOS. The TUI terminal layer uses `termios`, `tty`, `fcntl`, and
  `select`, so native Windows terminals are not supported. The Docker image
  serves the TUI in a browser terminal instead.
- A terminal that understands ANSI/VT100 escape codes and UTF-8 text.
- CLI binaries are optional: `kubectl`, `cilium`, `vault`, `argocd`,
  `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, and `helm` (and the CloudNativePG `kubectl cnpg`
  plugin). The command builders copy commands
  by default; a binary is only needed to check the kubectl context and to run
  commands from the review screen.
- Docker is optional. Use it to run the TUI in a browser terminal and the docs
  website on two ports.

Runtime dependencies come from `pyproject.toml`:

- `click>=8`
- `PyYAML>=6`
- `fastapi>=0.110` (for `crdforge doc --web`)
- `uvicorn>=0.27` (for `crdforge doc --web`)

## Install from this repository

From the repository root:

```sh
pip3 install --break-system-packages .
```

Some systems mark `pip3` as externally managed (PEP 668). The
`--break-system-packages` flag lets the install continue there. On a system
that is not externally managed, plain `pip3 install .` works too. A virtual
environment is the cleaner option if you prefer one:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install .
```

## Reinstall during development

```sh
pip3 install --force-reinstall --no-deps --break-system-packages .
```

`--no-deps` skips dependency resolution and is faster. `--force-reinstall`
replaces the installed copy under site-packages. Check the installed copy when
a change does not seem to take effect:

```sh
python3 -c "import crdforge_py, inspect; print(inspect.getfile(crdforge_py))"
```

## Run without installing

```sh
PYTHONPATH=. python3 -m crdforge_py --help
```

`python -m crdforge_py` uses the same CLI as the installed `crdforge` script.
The `doc --web` page reads the `web/` files from the package folder, so use the
installed package or the repo root `PYTHONPATH` for the web page.

## Verify the install

```sh
crdforge --help
crdforge --version
crdforge config
crdforge doc --list
crdforge doc --web --no-open --port 8999
```

Stop the server with `Ctrl+C`.

## First run

The TUI creates no files until you generate something. `crdforge config edit`
creates `~/.config/crdforge/config.toml` with defaults. The Helm builder
creates its chart folder when you open the Helm screen.

## Docker

Build and run the container from the repository root:

```sh
docker build -t crdforge .
docker run --rm -p 7681:7681 -p 8999:8999 -p 8090:8090 crdforge
```

- `http://localhost:7681/` — a browser terminal running `crdforge`.
- `http://localhost:8999/` — the interactive docs website.
- `http://localhost:8090/` — the admin panel. It uses SQLite in the same
  container. Read the root token with `docker logs <container>` or
  `docker exec <container> /crdforge admin token`.

For a single-container SQLite test with a named volume, use
`./docker-run.sh --build`. The admin panel is available on port `8090` in
this path too. See [docker.md](docker.md) for ports, environment variables,
and volumes.

## Repository layout

This repository is self-contained:

- `pyproject.toml`, `README.md`, `docs/`, and `crdforge_py/` are the package
  and its documentation.
- `Dockerfile`, `docker-entrypoint.sh`, `docker-compose.yml`, and
  `.dockerignore` build and run the container.
- `registry.json` and `bundled.tar.gz` live inside `crdforge_py/` and are
  listed in `[tool.setuptools.package-data]`, together with `web/*`.
