# Docker

The Docker image runs two web services in one container:

1. **TUI in a browser terminal** on port `7681`, served by
   [ttyd](https://github.com/tsl0922/ttyd). The terminal starts `crdforge`, so
   you can use the full TUI from a browser: pick a kind, edit fields, press
   `g` to write manifests, build Helm charts, and assemble CLI commands
   (`kubectl`, `cilium`, `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, `helm`).
2. **Interactive docs website** on port `8999`, served by
   `crdforge doc --web`. It is the same page as the local docs website, with
   animated demos and live interactive examples.

## Files

| File | Purpose |
| --- | --- |
| `Dockerfile` | Builds the image from `python:3.12-slim`. Installs the package and downloads the static `ttyd` binary. |
| `docker-entrypoint.sh` | Starts the docs server in the background, then runs ttyd in the foreground. |
| `docker-compose.yml` | Optional Compose service with both ports and an `out/` volume. |
| `.dockerignore` | Keeps build output, local environments, and tests out of the build context. |

## Build

From the repository root:

```sh
docker build -t crdforge .
```

The build supports `x86_64` and `aarch64` hosts. It downloads
`ttyd.<arch>` version `1.7.7` from GitHub releases. Override the version with
`--build-arg TTYD_VERSION=...` if needed.

## Run

```sh
docker run --rm -p 7681:7681 -p 8999:8999 crdforge
```

Open:

| URL | What you get |
| --- | --- |
| `http://localhost:7681/` | Browser terminal running `crdforge` |
| `http://localhost:8999/` | Interactive documentation page |

The terminal uses ttyd with `-W` (writable). Without `-W`, ttyd is read-only.

## Ports and environment

| Variable | Default | Published port | Meaning |
| --- | --- | --- | --- |
| `CRDFORGE_TUI_PORT` | `7681` | `7681` | ttyd web terminal port |
| `CRDFORGE_WEB_PORT` | `8999` | `8999` | Docs website port (`crdforge doc --web`) |

To change ports, set both the environment variable and the host mapping:

```sh
docker run --rm \
  -e CRDFORGE_TUI_PORT=8080 -e CRDFORGE_WEB_PORT=9000 \
  -p 8080:8080 -p 9000:9000 \
  crdforge
```

The container's docs server runs with `--host 0.0.0.0` so the published port
works. Outside Docker, `crdforge doc --web` binds to `127.0.0.1` by default.

## Files written inside the container

The container user is `crdforge` (UID 1000) and the working directory is
`/work`. Manifests written with `g` go to `/work` unless you change the path
in the TUI. Mount a host folder to keep them:

```sh
mkdir -p out
docker run --rm -p 7681:7681 -p 8999:8999 -v "$PWD/out:/work" crdforge
```

Config lives in `/home/crdforge/.config/crdforge/config.toml` inside the
container. Mount it if you want settings to persist:

```sh
docker run --rm -p 7681:7681 -p 8999:8999 \
  -v "$PWD/config:/home/crdforge/.config/crdforge" \
  crdforge
```

## Docker Compose

```sh
docker compose up --build
```

The provided `docker-compose.yml` maps both ports and mounts `./out` at
`/work`.

## Security notes

- ttyd gives the browser full shell access to the container. Anyone who can
  reach the port can run commands in the container. Keep the port local, or
  add ttyd `-c user:password` basic auth in `docker-entrypoint.sh`.
- The docs website is read-only (it serves docs pages and JSON APIs). It still
  exposes part of the bundled schemas and the Helm renderer.
- No data leaves the container. The image does not include `kubectl`,
  `cilium`, `vault`, `argocd`, or the CloudNativePG `kubectl cnpg` plugin. The
  CLI command builders still assemble and copy commands; `r` (run) only works
  for tools installed in the container. Build a derived image if you want the
  binaries available inside it.

## Without Docker

You can run the same two servers directly on a machine:

```sh
crdforge doc --web --host 0.0.0.0 --port 8999 --no-open &
ttyd -W -p 7681 crdforge
```
