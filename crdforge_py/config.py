"""User configuration for crdforge: reading, writing and editing config.toml."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys

from . import emit
from .imagepull import DEFAULT_IMAGES, DEFAULT_MIRRORS

APP_NAME = "crdforge"
FILE_NAME = "config.toml"

DEFAULTS = {
    "indent": 2,
    "save_dir": ".",
    "helm_dir": "helm-chart",
    "comments": True,
    "wrap": 78,
    "refresh_dir": "src/bundled",
    "web_port": 8999,
    "kube_context": "",
    "helm_namespace": "default",
    "log_tail": 200,
    "server_dry_run": True,
    "backup_dir": "backups",
    "diagram_dir": "diagrams",
    "history_size": 200,
    "image_mirrors": list(DEFAULT_MIRRORS),
    "image_pull_images": list(DEFAULT_IMAGES),
    "image_namespace": "k8s.io",
    "image_source_registry": "registry.k8s.io",
    "image_registry_credentials": [],
    "image_pull_nodes": [],
    "image_pin_digest": False,
    "plugin_dir": "plugins",
    "profile_dir": "profiles",
    "report_dir": "reports",
    "changelog_size": 200,
    "wait_timeout": 60,
    "default_namespace": "",
    "editor": "",
    "auto_wait_ready": False,
    "drift_dir": "",
    "command_timeout": 30,
    "notify_webhook": "",
    "backup_keep": 20,
    "redact_on_export": True,
    "kubeconfig": "",
    "argocd_repo_url": "",
    "argocd_project": "default",
    "argocd_path": ".",
}

# key -> (type, min, max, description)
DOCS = {
    "indent": ("int", 1, 16, "spaces per indentation level (YAML output and editor Tab)"),
    "save_dir": ("str", None, None,
                 "directory for generated manifests ('.' = current directory)"),
    "helm_dir": ("str", None, None,
                 "directory/name of the generated Helm chart"),
    "comments": ("bool", None, None,
                 "include CRD documentation comments in generated manifests"),
    "wrap": ("int", 20, 500, "wrap width for comment and description text"),
    "refresh_dir": ("str", None, None,
                    "default output directory for 'crdforge refresh'"),
    "web_port": ("int", 1024, 65535,
                 "port for 'crdforge doc --web' (the local docs web page)"),
    "kube_context": ("str", None, None,
                     "kubeconfig context to use by default ('' = current context)"),
    "helm_namespace": ("str", None, None,
                       "namespace for helm apply when the release has none"),
    "log_tail": ("int", 10, 5000,
                 "number of log lines the log reader fetches per pod"),
    "server_dry_run": ("bool", None, None,
                       "run kubectl/helm server-side dry-run before apply"),
    "backup_dir": ("str", None, None,
                  "directory for backup archives (manifests, charts, node configs)"),
    "diagram_dir": ("str", None, None,
                    "directory for saved deployment diagrams (.png and .mmd)"),
    "history_size": ("int", 10, 5000,
                     "number of CLI commands kept in the command history"),
    "image_mirrors": ("list", None, None,
                     "mirror registries/repositories tried in order when pulling images"),
    "image_pull_images": ("list", None, None,
                         "image references the image puller pulls from mirrors and re-tags"),
    "image_namespace": ("str", None, None,
                       "containerd namespace for image pulls and tags (default k8s.io)"),
    "image_source_registry": ("str", None, None,
                             "source registry used for image names without a registry"),
    "image_registry_credentials": ("list", None, None,
                                  "mirror login entries as registry=user:password (kept in config.toml)"),
    "image_pull_nodes": ("list", None, None,
                        "nodes used for per-node image pulls over SSH"),
    "image_pin_digest": ("bool", None, None,
                         "also tag pulled images by digest when ctr reports one"),
    "plugin_dir": ("str", None, None,
                   "local folder for YAML/JSON/Python plugin actions"),
    "profile_dir": ("str", None, None,
                    "local folder for shareable config profiles"),
    "report_dir": ("str", None, None,
                   "folder for exported cluster reports"),
    "changelog_size": ("int", 10, 5000,
                      "number of apply entries kept in the local change log"),
    "wait_timeout": ("int", 1, 3600,
                     "seconds to wait for resources to become Ready after apply"),
    "default_namespace": ("str", None, None,
                          "namespace filled into metadata.namespace for new namespaced objects ('' = none)"),
    "editor": ("str", None, None,
               "command used to open a saved file in an external editor ('' = VISUAL/EDITOR)"),
    "auto_wait_ready": ("bool", None, None,
                        "open the Wait for ready screen automatically after a successful apply"),
    "drift_dir": ("str", None, None,
                  "folder used by the drift view ('' = save_dir)"),
    "command_timeout": ("int", 1, 3600,
                        "default timeout in seconds for kubectl and helm calls"),
    "notify_webhook": ("str", None, None,
                       "webhook URL for failure notices (Slack, Teams, Discord, or generic JSON)"),
    "backup_keep": ("int", 1, 1000,
                    "number of backup archives to keep in backup_dir"),
    "redact_on_export": ("bool", None, None,
                         "mask Secret values in exported bundles and reports"),
    "kubeconfig": ("str", None, None,
                   "path to a kubeconfig file ('' = default KUBECONFIG)"),
    "argocd_repo_url": ("str", None, None,
                        "default Git repository URL for Argo CD export"),
    "argocd_project": ("str", None, None,
                       "default Argo CD project for exported Applications"),
    "argocd_path": ("str", None, None,
                    "default path inside the Git repository for Argo CD export"),
}

_current = dict(DEFAULTS)


class ConfigError(Exception):
    pass


def config_path() -> str:
    override = os.environ.get("CRDFORGE_CONFIG")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".config", APP_NAME, FILE_NAME)


def _toml_str(s: str) -> str:
    import json
    return json.dumps(s)


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        import json
        return json.dumps([str(x) for x in v])
    return _toml_str(str(v))


def dump(cfg: dict | None = None) -> str:
    """Render the configuration as TOML, with comments."""
    if cfg is None:
        cfg = dict(_current)
    lines = ["# crdforge configuration file", ""]
    for key, (kind, lo, hi, desc) in DOCS.items():
        val = cfg.get(key, DEFAULTS[key])
        lines.append(f"# {desc}")
        if kind == "int" and lo is not None:
            lines.append(f"# range: {lo}..{hi}")
        lines.append(f"{key} = {_toml_value(val)}")
        lines.append("")
    return "\n".join(lines)


def _parse(text: str) -> dict:
    try:
        import tomllib
    except ImportError:  # Python < 3.11
        return _mini_parse(text)
    try:
        return tomllib.loads(text)
    except Exception as e:
        raise ConfigError(str(e))


def _mini_parse(text: str) -> dict:
    """Small fallback parser for flat scalar TOML values."""
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().strip('"')
        val = val.strip()
        if val.startswith("["):
            try:
                import json
                parsed = json.loads(val)
                if isinstance(parsed, list):
                    out[key] = [str(x) for x in parsed]
                    continue
            except Exception:
                pass
        if val.startswith(('"', "'")) and val.endswith(('"', "'")) and len(val) >= 2:
            out[key] = val[1:-1]
        elif val in ("true", "false"):
            out[key] = val == "true"
        else:
            try:
                out[key] = int(val)
            except ValueError:
                out[key] = val
    return out


def _clean(raw: dict) -> dict:
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    for key, (kind, lo, hi, _desc) in DOCS.items():
        if key not in raw:
            continue
        val = raw[key]
        if kind == "list":
            if isinstance(val, (list, tuple)):
                cfg[key] = [str(x).strip() for x in val if str(x).strip()]
            continue
        if kind == "bool":
            if isinstance(val, bool):
                cfg[key] = val
        elif kind == "int":
            if isinstance(val, int) and not isinstance(val, bool):
                if lo is not None and (val < lo or val > hi):
                    val = min(max(val, lo), hi)
                cfg[key] = val
        else:
            if isinstance(val, str) and val != "":
                cfg[key] = val
    return cfg


def load() -> dict:
    """Read config.toml, merge with defaults, validate and apply it."""
    global _current
    path = config_path()
    raw = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as e:
            raise ConfigError(str(e))
        raw = _parse(text)
    cfg = _clean(raw)
    _current = cfg
    emit.set_format(indent=cfg["indent"], wrap=cfg["wrap"])
    return cfg


def load_safe() -> dict:
    try:
        return load()
    except ConfigError:
        global _current
        _current = dict(DEFAULTS)
        emit.set_format(indent=DEFAULTS["indent"], wrap=DEFAULTS["wrap"])
        return dict(_current)


def get(key: str):
    val = _current.get(key, DEFAULTS[key])
    return list(val) if isinstance(val, list) else val


def set_values(changes: dict) -> dict:
    """Update config keys, write config.toml and return the new config."""
    global _current
    cfg = load_safe()
    merged = dict(cfg)
    merged.update(changes)
    cleaned = _clean(merged)
    path = config_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(dump(cleaned))
    _current = cleaned
    return cleaned


def ensure_file() -> str:
    """Create config.toml with defaults if it does not exist yet."""
    path = config_path()
    if not os.path.exists(path):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(dump(dict(DEFAULTS)))
        except OSError as e:
            raise ConfigError(str(e))
    return path


def editor_command() -> list:
    """Return the external editor command prefix (without the file path)."""
    editor = str(_current.get("editor") or "").strip()
    if not editor:
        editor = (os.environ.get("VISUAL") or os.environ.get("EDITOR") or "").strip()
    if editor:
        try:
            return shlex.split(editor)
        except ValueError:
            return [editor]
    if sys.platform == "win32":
        return ["notepad"]
    for cand in ("nano", "vi", "vim"):
        exe = shutil.which(cand)
        if exe:
            return [exe]
    return ["vi"]


def edit() -> None:
    """Open config.toml in the user's editor, creating it first if needed."""
    path = ensure_file()
    cmd = editor_command() + [path]
    try:
        subprocess.call(cmd)
    except OSError as e:
        raise ConfigError(f"could not start editor: {e}")
    try:
        load()
    except ConfigError as e:
        raise ConfigError(f"config.toml has an error: {e}")
