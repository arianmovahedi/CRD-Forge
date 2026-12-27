"""Optional service integrations: Git hosting, object storage, secret
managers, container registries, and webhook notices.

Every helper returns plain data and never raises for a missing binary.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import time
import urllib.request

import yaml

from . import config as config_mod
from . import copyformats, manifestlib, redact


def _timeout():
    try:
        return max(1, int(config_mod.get("command_timeout") or 30))
    except (TypeError, ValueError):
        return 30


def _run(args, timeout=None):
    args = [str(a) for a in args]
    try:
        p = subprocess.run(args, capture_output=True, text=True,
                           timeout=timeout if timeout is not None else _timeout())
    except FileNotFoundError:
        return {"ok": False, "out": "", "err": f"{args[0]} is not installed or not on PATH",
                "code": 127, "missing": True, "command": " ".join(args)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "", "err": f"command timed out after {timeout}s",
                "code": 124, "missing": False, "command": " ".join(args)}
    except OSError as exc:
        return {"ok": False, "out": "", "err": str(exc), "code": 1,
                "missing": False, "command": " ".join(args)}
    return {"ok": p.returncode == 0, "out": p.stdout or "",
            "err": (p.stderr or "").strip(), "code": p.returncode,
            "missing": False, "command": " ".join(args)}


def _which(name):
    return shutil.which(name)


# ---- 1. Git hosting -------------------------------------------------------

def gitops_bundle(directory=".", out_dir=None, app_name=None, namespace=None,
                  config=None):
    """Write saved manifests, kustomization.yaml, and an Argo CD Application.

    Secret values are masked when ``redact_on_export`` is true.
    """
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    directory = os.path.abspath(os.path.expanduser(directory or "."))
    rows = manifestlib.list_manifests(directory)
    if not rows:
        return {"ok": False, "files": [], "error": f"no manifests found in {directory}"}
    out_dir = os.path.abspath(os.path.expanduser(out_dir or os.path.join(directory, "gitops")))
    repo_url = str(cfg.get("argocd_repo_url") or "").strip()
    project = str(cfg.get("argocd_project") or "default").strip() or "default"
    target_path = str(cfg.get("argocd_path") or ".").strip() or "."
    use_redact = bool(cfg.get("redact_on_export", True))
    docs = []
    resources = []
    try:
        os.makedirs(out_dir, exist_ok=True)
        for row in rows:
            name = row["name"]
            try:
                with open(row["path"], encoding="utf-8") as fh:
                    text = fh.read()
            except OSError:
                continue
            try:
                parsed = [d for d in yaml.safe_load_all(text) if d is not None]
            except yaml.YAMLError:
                parsed = []
            if parsed:
                docs.extend(parsed)
                if use_redact:
                    text = redact.dump_documents(redact.redact_documents(parsed))
            dest = os.path.join(out_dir, name)
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(text)
            resources.append(name)
        if not resources:
            return {"ok": False, "files": [], "error": "could not read any manifests"}
        kustomization = {
            "apiVersion": "kustomize.config.k8s.io/v1beta1",
            "kind": "Kustomization",
            "resources": resources,
        }
        namespaces = {str((d.get("metadata") or {}).get("namespace") or "").strip()
                      for d in docs if isinstance(d, dict)}
        namespaces.discard("")
        if len(namespaces) == 1:
            kustomization["namespace"] = next(iter(namespaces))
        kust_path = os.path.join(out_dir, "kustomization.yaml")
        with open(kust_path, "w", encoding="utf-8") as fh:
            fh.write(yaml.safe_dump(kustomization, sort_keys=False,
                                    default_flow_style=False))
        if target_path not in ("", "."):
            bundle_path = "/" + target_path.strip("/")
        else:
            bundle_path = "/" + os.path.basename(out_dir.rstrip(os.sep))
        app_path = os.path.join(out_dir, "application.yaml")
        app_name = app_name or "crdforge-app"
        app_text = copyformats.argocd_application(
            docs, name=app_name, namespace=namespace, repo_url=repo_url,
            project=project, target_path=(bundle_path or "."))
        with open(app_path, "w", encoding="utf-8") as fh:
            fh.write(app_text)
        return {"ok": True, "directory": out_dir,
                "files": resources + ["kustomization.yaml", "application.yaml"],
                "kustomization": kust_path, "application": app_path,
                "redacted": use_redact, "error": None}
    except OSError as exc:
        return {"ok": False, "files": [], "error": str(exc)}


def git_push(directory=".", message=None, remote="origin", branch=None):
    """Commit and push a folder that is a Git working tree."""
    directory = os.path.abspath(os.path.expanduser(directory or "."))
    if not os.path.isdir(os.path.join(directory, ".git")):
        return {"ok": False, "error": f"{directory} is not a Git repository",
                "output": ""}
    if not _which("git"):
        return {"ok": False, "error": "git is not installed or not on PATH",
                "output": ""}
    out = []
    steps = [["git", "-C", directory, "add", "-A"]]
    for args in steps:
        res = _run(args)
        out.append(res["out"] + res["err"])
        if not res["ok"]:
            return {"ok": False, "error": res["err"] or "git command failed",
                    "output": "\n".join(out).strip()}
    diff = _run(["git", "-C", directory, "diff", "--cached", "--quiet"])
    if diff["code"] == 0:
        return {"ok": True, "error": None, "output": "nothing to commit"}
    msg = message or "Update manifests from crdforge"
    res = _run(["git", "-C", directory, "commit", "-m", msg])
    out.append(res["out"] + res["err"])
    if not res["ok"]:
        return {"ok": False, "error": res["err"] or "git commit failed",
                "output": "\n".join(out).strip()}
    push_args = ["git", "-C", directory, "push", remote]
    if branch:
        push_args.append(branch)
    res = _run(push_args)
    out.append(res["out"] + res["err"])
    if not res["ok"]:
        return {"ok": False, "error": res["err"] or "git push failed",
                "output": "\n".join(out).strip()}
    return {"ok": True, "error": None, "output": "\n".join(out).strip()}


# ---- 2. Object storage ----------------------------------------------------

STORAGE_TOOLS = ("aws", "mc", "rclone", "gsutil", "azcopy")


def storage_command(path, dest, tool=None):
    """Return the argv that uploads ``path`` to ``dest``."""
    if tool is None:
        for cand in STORAGE_TOOLS:
            if cand == "aws" and _which("aws"):
                tool = "aws"
                break
            if cand == "mc" and _which("mc"):
                tool = "mc"
                break
            if cand == "rclone" and _which("rclone"):
                tool = "rclone"
                break
            if cand == "gsutil" and _which("gsutil"):
                tool = "gsutil"
                break
            if cand == "azcopy" and _which("azcopy"):
                tool = "azcopy"
                break
        tool = tool or "aws"
    if tool == "aws":
        return ["aws", "s3", "cp", path, dest]
    if tool == "mc":
        return ["mc", "cp", path, dest]
    if tool == "rclone":
        return ["rclone", "copyto", path, dest]
    if tool == "gsutil":
        return ["gsutil", "cp", path, dest]
    if tool == "azcopy":
        return ["azcopy", "copy", path, dest]
    raise ValueError(f"unknown storage tool: {tool}")


def default_storage_dest():
    dest = (os.environ.get("CRDFORGE_STORAGE_DEST")
            or os.environ.get("CRDFORGE_UPLOAD_DEST") or "").strip()
    if dest:
        return dest
    bucket = (os.environ.get("CRDFORGE_STORAGE_BUCKET")
              or os.environ.get("S3_BUCKET") or "").strip()
    if bucket:
        return bucket if "://" in bucket else f"s3://{bucket}/crdforge/"
    return ""


def upload_file(path, dest=None, tool=None):
    """Upload one file to object storage with an installed CLI."""
    path = os.path.abspath(os.path.expanduser(path or ""))
    if not path or not os.path.isfile(path):
        return {"ok": False, "error": f"file not found: {path or '(empty)'}",
                "command": "", "output": ""}
    dest = (dest or default_storage_dest()).strip()
    if not dest:
        return {"ok": False, "error":
                "no upload destination — pass --dest or set CRDFORGE_STORAGE_DEST",
                "command": "", "output": ""}
    if dest.endswith("/"):
        dest = dest + os.path.basename(path)
    try:
        args = storage_command(path, dest, tool=tool)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "command": "", "output": ""}
    res = _run(args)
    return {"ok": res["ok"], "error": None if res["ok"] else (res["err"] or "upload failed"),
            "command": res["command"], "output": (res["out"] + res["err"]).strip()}


# ---- 3. Secret managers ---------------------------------------------------

SECRET_PROVIDERS = ("vault", "aws", "azure", "onepassword")


def secret_fetch_command(provider, ref, name=None):
    """Return the argv that reads one secret from a manager."""
    provider = (provider or "").lower().strip()
    ref = str(ref or "").strip()
    if not ref:
        raise ValueError("secret reference is empty")
    if provider == "vault":
        return ["vault", "kv", "get", "-format=json", ref]
    if provider in ("aws", "aws-secrets-manager"):
        return ["aws", "secretsmanager", "get-secret-value", "--secret-id", ref,
                "--query", "SecretString", "--output", "text"]
    if provider in ("azure", "az", "keyvault"):
        if "/" in ref:
            vault, secret = ref.split("/", 1)
        else:
            vault, secret = ref, name or ""
        if not secret:
            raise ValueError("use VAULT/SECRET for an Azure Key Vault reference")
        return ["az", "keyvault", "secret", "show", "--vault-name", vault,
                "--name", secret, "--query", "value", "-o", "tsv"]
    if provider in ("onepassword", "1password", "op"):
        return ["op", "item", "get", ref, "--format", "json"]
    raise ValueError(f"unknown secret manager: {provider}")


def parse_secret_output(provider, text):
    """Turn secret-manager output into a flat ``{key: value}`` dict."""
    provider = (provider or "").lower().strip()
    raw = str(text or "").strip()
    if not raw:
        return {}
    if provider in ("aws", "aws-secrets-manager"):
        try:
            data = json.loads(raw)
        except ValueError:
            return {"value": raw}
        if isinstance(data, dict):
            return {str(k): "" if v is None else str(v) for k, v in data.items()}
        return {"value": str(data)}
    if provider in ("azure", "az", "keyvault"):
        return {"value": raw}
    try:
        data = json.loads(raw)
    except ValueError:
        return {"value": raw}
    if provider == "vault" and isinstance(data, dict):
        inner = data.get("data")
        if isinstance(inner, dict) and isinstance(inner.get("data"), dict):
            data = inner["data"]
        elif isinstance(inner, dict):
            data = inner
    if provider in ("onepassword", "1password", "op") and isinstance(data, dict):
        out = {}
        for field in data.get("fields") or []:
            if not isinstance(field, dict):
                continue
            key = field.get("label") or field.get("id") or "value"
            val = field.get("value")
            if val is not None:
                out[str(key)] = str(val)
        return out
    if isinstance(data, dict):
        return {str(k): "" if v is None else str(v) for k, v in data.items()}
    return {"value": str(data)}


def secret_manifest(name, data, namespace="", secret_type="Opaque"):
    """Build a Kubernetes Secret manifest from plain key/value data."""
    meta = {"name": name}
    if namespace:
        meta["namespace"] = namespace
    encoded = {}
    for k, v in (data or {}).items():
        val = str(v).encode("utf-8")
        encoded[str(k)] = base64.b64encode(val).decode("ascii")
    doc = {"apiVersion": "v1", "kind": "Secret", "metadata": meta,
           "type": secret_type or "Opaque", "data": encoded}
    return yaml.safe_dump(doc, sort_keys=False, default_flow_style=False)


def fetch_secret(provider, ref, name=None):
    """Read a secret from a manager and return ``{'ok', 'data', 'error'}``."""
    try:
        args = secret_fetch_command(provider, ref, name=name)
    except ValueError as exc:
        return {"ok": False, "data": {}, "error": str(exc), "command": ""}
    res = _run(args)
    if not res["ok"]:
        return {"ok": False, "data": {}, "command": res["command"],
                "error": res["err"] or "secret manager command failed"}
    return {"ok": True, "data": parse_secret_output(provider, res["out"]),
            "command": res["command"], "error": None}


def import_secret(provider, ref, name=None, namespace=None, secret_type="Opaque"):
    """Fetch a secret and render a Kubernetes Secret manifest."""
    res = fetch_secret(provider, ref, name=name)
    if not res["ok"]:
        return {"ok": False, "manifest": "", "error": res["error"],
                "command": res["command"]}
    secret_name = name or str(ref).rsplit("/", 1)[-1] or "secret"
    secret_name = "".join(ch if ch.isalnum() or ch in "-." else "-"
                          for ch in secret_name).strip("-") or "secret"
    text = secret_manifest(secret_name, res["data"], namespace=namespace or "",
                           secret_type=secret_type)
    return {"ok": True, "manifest": text, "error": None,
            "command": res["command"], "name": secret_name}


# ---- 4. Container registry ------------------------------------------------

REGISTRY_TOOLS = ("skopeo", "crane", "docker")


def registry_command(image, tool=None):
    image = str(image or "").strip()
    if not image:
        raise ValueError("image name is empty")
    if tool is None:
        for cand in REGISTRY_TOOLS:
            if _which(cand):
                tool = cand
                break
        tool = tool or "skopeo"
    if tool == "skopeo":
        return ["skopeo", "inspect", "docker://" + image]
    if tool == "crane":
        return ["crane", "digest", image]
    if tool == "docker":
        return ["docker", "manifest", "inspect", image]
    raise ValueError(f"unknown registry tool: {tool}")


def check_image(image, tool=None):
    """Check that an image reference exists in its registry."""
    try:
        args = registry_command(image, tool=tool)
    except ValueError as exc:
        return {"ok": False, "digest": "", "error": str(exc), "command": "",
                "detail": ""}
    res = _run(args)
    text = (res["out"] + res["err"]).strip()
    digest = ""
    for line in (res["out"] or "").splitlines():
        line = line.strip()
        if line.startswith("Digest:"):
            digest = line.split(":", 1)[1].strip()
            break
        if line.startswith("sha256:"):
            digest = line
            break
    if not res["ok"]:
        return {"ok": False, "digest": "", "command": res["command"],
                "error": res["err"] or "registry check failed", "detail": text}
    return {"ok": True, "digest": digest, "command": res["command"],
            "error": None, "detail": text}


# ---- 5. Webhook notices ---------------------------------------------------

def notify(title, detail="", config=None, timeout=8):
    """POST a failure notice to ``notify_webhook`` when it is set."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    url = str(cfg.get("notify_webhook") or "").strip()
    if not url:
        return {"ok": False, "skipped": True, "error": None}
    message = str(title or "crdforge notice")
    if detail:
        message += "\n" + str(detail)[:1800]
    payload = {"text": message, "content": message, "title": title or "",
               "detail": str(detail or "")[:4000]}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "crdforge"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"ok": 200 <= int(getattr(resp, "status", 200)) < 300,
                    "skipped": False, "error": None}
    except Exception as exc:
        return {"ok": False, "skipped": False, "error": str(exc)}


# ---- status ---------------------------------------------------------------

def status(config=None):
    """Return one row per service with local readiness details."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    storage = next((t for t in STORAGE_TOOLS if _which(t)), "")
    registry = next((t for t in REGISTRY_TOOLS if _which(t)), "")
    secrets = [p for p, cmd in (("vault", "vault"), ("aws", "aws"), ("azure", "az"),
                                ("onepassword", "op")) if _which(cmd)]
    repo = str(cfg.get("argocd_repo_url") or "").strip()
    dest = default_storage_dest()
    return [
        {"key": "git", "label": "Git hosting",
         "ready": bool(_which("git") and repo),
         "detail": (f"git found · repo {repo}" if _which("git") and repo else
                    "git found · set argocd_repo_url" if _which("git") else
                    "git is not installed")},
        {"key": "storage", "label": "Object storage",
         "ready": bool(storage and dest),
         "detail": (f"{storage} found · dest {dest}" if storage and dest else
                    f"{storage} found · set CRDFORGE_STORAGE_DEST" if storage else
                    "install aws, mc, rclone, gsutil, or azcopy")},
        {"key": "secrets", "label": "Secret managers",
         "ready": bool(secrets),
         "detail": ("found: " + ", ".join(secrets) if secrets else
                    "install vault, aws, az, or op")},
        {"key": "registry", "label": "Container registry",
         "ready": bool(registry),
         "detail": (f"{registry} found" if registry else
                    "install skopeo, crane, or docker")},
    ]
