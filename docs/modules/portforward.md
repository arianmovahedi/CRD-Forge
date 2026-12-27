# `portforward.py`

Tracks background `kubectl port-forward` processes started by crdforge.

## Storage

Entries are stored in `.portforwards.json` next to `config.toml`:

```json
{
  "pid": 12345,
  "context": "prod",
  "kind": "service",
  "name": "web",
  "namespace": "shop",
  "local": 8080,
  "remote": 80,
  "command": "kubectl port-forward service/web 8080:80 -n shop --context prod",
  "log": "/tmp/crdforge-port-forward-web-8080.log",
  "started": 1767000000.0
}
```

## Functions

- `load()` / `save(items)` — read and write the JSON list.
- `add(entry)` — add or replace one running port-forward by PID.
- `alive(pid)` — test whether a process exists.
- `list_entries(prune=False)` — return entries with an `alive` flag.
- `stop(pid)` — send SIGTERM to the process group and remove the entry.
- `clear_dead()` — drop entries whose process is gone.
- `label(entry)` — short target and port text for the TUI.

`cluster.start_port_forward` calls `add()` after it starts a process. The app
also calls `add()` for patched or external starts.
