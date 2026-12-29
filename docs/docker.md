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
| `http://localhost:7681/` | Main crdforge web page: login required, then the `/editor` workspace (manifests, CRD browser, Helm builder, all cluster/tools/system sections, autocomplete, shadows, help), dashboard, my config, users, docs |
| `http://localhost:8999/` | Same crdforge web page with the same login required |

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
- No data leaves the container unless you enable Git, object storage,
  Jira, or Confluence export. The image includes kubectl, cilium, vault,
  argocd, helm, kind, yq, and other tools. The CloudNativePG plugin can be
  added in a derived image if needed. Do not expose ttyd or the admin panel
  to untrusted networks without network controls.

## Without Docker

You can run the same two servers directly on a machine:

```sh
crdforge doc --web --host 0.0.0.0 --port 8999 --no-open &
ttyd -W -p 7681 crdforge
```

## Login, users, per-user homes, and config editor

The container sets `CRDFORGE_AUTH_REQUIRED=1`, `CRDFORGE_DB=/work/crdforge.db`,
and `CRDFORGE_USERS_HOME=/work/users`. The main web page at ports `7681` and `8999`
redirects to `/login`. After login, users can open `/config` to edit their own
TOML config (saved in SQLite), `/editor` to edit their own and group
workspace manifests, and `/admin` to manage users and groups. Each logged-in
user edits their own config at `/config`. Passwords use SHA-512.

Create and manage users from the shell:

```sh
docker exec -it crdforge /crdforge user add alice --password secret --role devops --address alice@example.com
docker exec -it crdforge /crdforge user list
docker exec -it crdforge /crdforge user set-role alice sre
docker exec -it crdforge /crdforge user passwd alice --password newsecret
docker exec -it crdforge /crdforge user config alice --edit
docker exec -it crdforge /crdforge user delete alice
```

Every new user gets a private home folder under `/work/users/<username>` on
the PVC. Each user's saved manifests and charts can stay in their own home.

The image includes git, sqlite3, aws, rclone, mc, skopeo, crane, kubectl,
kubeadm, helm, kind, jq, yq, argocd, cilium, velero, vault, and nano/vim.
The container has `/crdforge` symlinked to the crdforge CLI.

## Kubernetes deployment chart

Use `charts/crdforge` for Kubernetes. See `charts/crdforge/values.yaml` for
image, ports, auth, persistence, ConfigMap, Secret, Ingress, Gateway API,
probes, resources, and security settings.

## Single container: simple docker run with SQLite

For a quick test, run one container with SQLite and the admin panel on port
8090. No Compose file and no Kubernetes are needed.

```sh
docker build -t crdforge .
docker run -d --name crdforge \
  -p 7681:7681 -p 8999:8999 -p 8090:8090 \
  -v crdforge-test-data:/work \
  -e CRDFORGE_DB=/work/crdforge.db \
  -e CRDFORGE_USERS_HOME=/work/users \
  -e CRDFORGE_WORKSPACES_HOME=/work/workspaces \
  -e CRDFORGE_ADMIN_PORT=8090 \
  -e CRDFORGE_DATABASE_URL= \
  crdforge
```

Or use the helper script:

```sh
./docker-run.sh --build
```

This path uses SQLite at `/work/crdforge.db`. Join the admin panel on
`http://localhost:8090/`. Read the root token with:

```sh
docker logs crdforge | grep "Admin root token"
docker exec crdforge /crdforge admin token
```

Rotate the root token with:

```sh
docker exec crdforge /crdforge admin token --rotate
```

In the admin panel, unlock with the root token, then use the "create user"
form to create users and assign roles and groups. The same page monitors
user item counts, groups, approvals, notes, and audit entries.

The helper script also prints all URLs, the SQLite path, and the admin token
command. Use `docker rm -f crdforge` to stop and remove the test container.
The named volume keeps data between runs. Remove the volume with
`docker volume rm crdforge-test-data` for a clean test.

For a bigger shared database, start the included PostgreSQL service and set
`CRDFORGE_DATABASE_URL=postgresql://crdforge:crdforge@postgres:5432/crdforge`
for Compose, or set `database.type = postgres` in the Helm chart.

## PostgreSQL with Compose

`docker-compose.yml` includes a `postgres:16-alpine` service and a
`pgdata` volume. By default Compose still uses SQLite. To use PostgreSQL:

```sh
CRDFORGE_DATABASE_URL=postgresql://crdforge:crdforge@postgres:5432/crdforge docker compose up --build
```

## Admin panel shortcut

The admin panel is a separate service on port `8090` with its own root token
and separate hostname in the Helm chart (`admin.host` and
`gateway.admin.hostname`). It runs in the same container as the TUI and web UI.

