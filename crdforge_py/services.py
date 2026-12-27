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
import tarfile
import tempfile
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


def _run(args, timeout=None, env=None):
    args = [str(a) for a in args]
    merged_env = None
    if env:
        merged_env = dict(os.environ)
        merged_env.update({str(k): str(v) for k, v in env.items() if v is not None})
    try:
        p = subprocess.run(args, capture_output=True, text=True,
                           timeout=timeout if timeout is not None else _timeout(),
                           env=merged_env)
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


def _git_askpass_script(cfg):
    """Create a temporary askpass helper when a Git token is configured."""
    token = str((cfg or {}).get("git_token")
                or os.environ.get("CRDFORGE_GIT_TOKEN") or "").strip()
    if not token:
        return None
    username = str((cfg or {}).get("git_username")
                   or os.environ.get("CRDFORGE_GIT_USERNAME") or "crdforge").strip()
    fd, path = tempfile.mkstemp(prefix="crdforge-askpass-", suffix=".sh")
    try:
        os.write(fd, ("#!/bin/sh\ncase \"$1\" in\n"
                      "  *sername*) printf '%s' \"$CRDFORGE_GIT_USERNAME\" ;;\n"
                      "  *) printf '%s' \"$CRDFORGE_GIT_TOKEN\" ;;\n"
                      "esac\n").encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, 0o700)
    return path, username


def _git_env(cfg, askpass=None):
    cfg = cfg or {}
    env = {"GIT_TERMINAL_PROMPT": "0"}
    name = str(cfg.get("git_author_name") or os.environ.get("CRDFORGE_GIT_AUTHOR_NAME") or "").strip()
    email = str(cfg.get("git_author_email") or os.environ.get("CRDFORGE_GIT_AUTHOR_EMAIL") or "").strip()
    if name:
        env["GIT_AUTHOR_NAME"] = name
        env["GIT_COMMITTER_NAME"] = name
    if email:
        env["GIT_AUTHOR_EMAIL"] = email
        env["GIT_COMMITTER_EMAIL"] = email
    key = str(cfg.get("git_ssh_key_file") or os.environ.get("CRDFORGE_GIT_SSH_KEY_FILE") or "").strip()
    if key:
        key = os.path.abspath(os.path.expanduser(key))
        env["GIT_SSH_COMMAND"] = (
            f"ssh -i {key} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new")
    if askpass:
        path, username = askpass
        env["GIT_ASKPASS"] = path
        env["CRDFORGE_GIT_USERNAME"] = username
        env["CRDFORGE_GIT_TOKEN"] = str(cfg.get("git_token")
                                          or os.environ.get("CRDFORGE_GIT_TOKEN") or "")
    return env


def _git_prepare_repo(directory, cfg, remote):
    """Initialise a repository and add the configured remote when needed."""
    out = []
    repo_url = str((cfg or {}).get("git_repo_url")
                   or os.environ.get("CRDFORGE_GIT_REPO_URL") or "").strip()
    if not os.path.isdir(os.path.join(directory, ".git")):
        if not repo_url:
            return False, [f"{directory} is not a Git repository"]
        res = _run(["git", "-C", directory, "init"])
        out.append((res["out"] + res["err"]).strip())
        if not res["ok"]:
            return False, [res["err"] or "git init failed"]
        res = _run(["git", "-C", directory, "remote", "add", remote, repo_url])
        out.append((res["out"] + res["err"]).strip())
        if not res["ok"]:
            return False, [res["err"] or "git remote add failed"]
        return True, out
    if repo_url:
        check = _run(["git", "-C", directory, "remote", "get-url", remote])
        if check["ok"]:
            current = (check["out"] or "").strip()
            if current != repo_url:
                res = _run(["git", "-C", directory, "remote", "set-url", remote, repo_url])
                out.append((res["out"] + res["err"]).strip())
                if not res["ok"]:
                    return False, [res["err"] or "git remote set-url failed"]
        else:
            res = _run(["git", "-C", directory, "remote", "add", remote, repo_url])
            out.append((res["out"] + res["err"]).strip())
            if not res["ok"]:
                return False, [res["err"] or "git remote add failed"]
    return True, out


def git_push(directory=".", message=None, remote=None, branch=None, config=None):
    """Commit and push a folder using configured Git credentials and remote."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    directory = os.path.abspath(os.path.expanduser(directory or "."))
    remote = remote or str(cfg.get("git_remote_name") or "origin").strip() or "origin"
    branch = branch or str(cfg.get("git_branch") or "").strip() or None
    if not os.path.isdir(directory):
        return {"ok": False, "error": f"directory not found: {directory}",
                "output": ""}
    if not _which("git"):
        return {"ok": False, "error": "git is not installed or not on PATH",
                "output": ""}
    askpass = _git_askpass_script(cfg)
    env = _git_env(cfg, askpass=askpass)
    out = []
    try:
        prepared, prep_out = _git_prepare_repo(directory, cfg, remote)
        out.extend(x for x in prep_out if x)
        if not prepared:
            return {"ok": False, "error": prep_out[-1] if prep_out else "Git setup failed",
                    "output": "\n".join(out).strip()}
        if branch:
            cur = _run(["git", "-C", directory, "rev-parse", "--abbrev-ref", "HEAD"], env=env)
            if (cur.get("out") or "").strip() != branch:
                res = _run(["git", "-C", directory, "checkout", "-B", branch], env=env)
                out.append(res["out"] + res["err"])
                if not res["ok"]:
                    return {"ok": False, "error": res["err"] or "git checkout failed",
                            "output": "\n".join(out).strip()}
        steps = [["git", "-C", directory, "add", "-A"]]
        for args in steps:
            res = _run(args, env=env)
            out.append(res["out"] + res["err"])
            if not res["ok"]:
                return {"ok": False, "error": res["err"] or "git command failed",
                        "output": "\n".join(out).strip()}
        diff = _run(["git", "-C", directory, "diff", "--cached", "--quiet"], env=env)
        if diff["code"] == 0:
            return {"ok": True, "error": None, "output": "nothing to commit"}
        msg = message or str(cfg.get("git_commit_message") or "Update manifests from crdforge")
        res = _run(["git", "-C", directory, "commit", "-m", msg], env=env)
        out.append(res["out"] + res["err"])
        if not res["ok"]:
            # An empty commit can still happen when only file modes change.
            if "nothing to commit" in (res["out"] + res["err"]):
                return {"ok": True, "error": None, "output": "\n".join(out).strip()}
            return {"ok": False, "error": res["err"] or "git commit failed",
                    "output": "\n".join(out).strip()}
        push_args = ["git", "-C", directory, "push", "-u", remote]
        if branch:
            push_args.append(branch)
        res = _run(push_args, env=env)
        out.append(res["out"] + res["err"])
        if not res["ok"]:
            return {"ok": False, "error": res["err"] or "git push failed",
                    "output": "\n".join(out).strip()}
        return {"ok": True, "error": None, "output": "\n".join(out).strip()}
    finally:
        if askpass:
            try:
                os.remove(askpass[0])
            except OSError:
                pass


git_push_configured = git_push


def git_version_path(path, message=None, config=None, push=True):
    """Commit and optionally push the folder that holds a manifest or chart."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    path = os.path.abspath(os.path.expanduser(path or "."))
    directory = path if os.path.isdir(path) else os.path.dirname(path)
    if not os.path.isdir(directory):
        return {"ok": False, "error": f"directory not found: {directory}", "output": ""}
    if push:
        return git_push(directory, message=message, config=cfg)
    askpass = _git_askpass_script(cfg)
    env = _git_env(cfg, askpass=askpass)
    out = []
    try:
        prepared, prep_out = _git_prepare_repo(
            directory, cfg, str(cfg.get("git_remote_name") or "origin") or "origin")
        out.extend(x for x in prep_out if x)
        if not prepared:
            return {"ok": False, "error": prep_out[-1] if prep_out else "Git setup failed",
                    "output": "\n".join(out).strip()}
        for args in (["git", "-C", directory, "add", "-A"],):
            res = _run(args, env=env)
            out.append(res["out"] + res["err"])
            if not res["ok"]:
                return {"ok": False, "error": res["err"] or "git command failed",
                        "output": "\n".join(out).strip()}
        diff = _run(["git", "-C", directory, "diff", "--cached", "--quiet"], env=env)
        if diff["code"] == 0:
            return {"ok": True, "error": None, "output": "nothing to commit"}
        msg = message or "Update manifests from crdforge"
        res = _run(["git", "-C", directory, "commit", "-m", msg], env=env)
        out.append(res["out"] + res["err"])
        if not res["ok"]:
            return {"ok": False, "error": res["err"] or "git commit failed",
                    "output": "\n".join(out).strip()}
        return {"ok": True, "error": None, "output": "\n".join(out).strip()}
    finally:
        if askpass:
            try:
                os.remove(askpass[0])
            except OSError:
                pass


# ---- 2. Object storage ----------------------------------------------------

STORAGE_TOOLS = ("aws", "mc", "rclone", "gsutil", "azcopy")


def _storage_tool(tool=None, config=None):
    if tool:
        return tool
    cfg = config if isinstance(config, dict) else {}
    configured = str(cfg.get("storage_tool") or "").strip()
    if configured:
        return configured
    for cand in STORAGE_TOOLS:
        if _which(cand):
            return cand
    return "aws"


def _storage_env(config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    env = {}
    endpoint = str(cfg.get("storage_endpoint") or "").strip()
    region = str(cfg.get("storage_region") or "").strip()
    access = str(cfg.get("storage_access_key") or "").strip()
    secret = str(cfg.get("storage_secret_key") or "").strip()
    if endpoint:
        env["AWS_ENDPOINT_URL"] = endpoint
        env["AWS_ENDPOINT_URL_S3"] = endpoint
    if region:
        env["AWS_REGION"] = region
        env["AWS_DEFAULT_REGION"] = region
    if access:
        env["AWS_ACCESS_KEY_ID"] = access
    if secret:
        env["AWS_SECRET_ACCESS_KEY"] = secret
    return env


def storage_command(path, dest, tool=None, recursive=False, config=None):
    """Return the argv that uploads ``path`` to ``dest``."""
    tool = _storage_tool(tool, config)
    if tool == "aws":
        args = ["aws", "s3", "cp", path, dest]
        if recursive:
            args.append("--recursive")
        return args
    if tool == "mc":
        args = ["mc", "cp"]
        if recursive:
            args.append("--recursive")
        return args + [path, dest]
    if tool == "rclone":
        return ["rclone", "copy" if recursive else "copyto", path, dest]
    if tool == "gsutil":
        args = ["gsutil"]
        if recursive:
            args.append("-m")
        args += ["cp"]
        if recursive:
            args.append("-r")
        return args + [path, dest]
    if tool == "azcopy":
        args = ["azcopy", "copy", path, dest]
        if recursive:
            args.append("--recursive")
            args.append("--from-to=LocalBlob")
        elif config and str(config.get("storage_endpoint") or "").strip():
            args.append("--from-to=LocalBlob")
        return args
    raise ValueError(f"unknown storage tool: {tool}")


def _storage_dest(dest=None, config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    text = str(dest or "").strip()
    if text:
        return text
    env_dest = (os.environ.get("CRDFORGE_STORAGE_DEST")
                or os.environ.get("CRDFORGE_UPLOAD_DEST") or "").strip()
    if env_dest:
        return env_dest
    bucket = (os.environ.get("CRDFORGE_STORAGE_BUCKET")
              or os.environ.get("S3_BUCKET") or str(cfg.get("storage_bucket") or "")).strip()
    if not bucket:
        return ""
    prefix = str(cfg.get("storage_prefix") or "").strip().strip("/")
    if "://" in bucket:
        base = bucket.rstrip("/") + "/"
    else:
        scheme = "gs" if _storage_tool(None, cfg) == "gsutil" else "s3"
        base = f"{scheme}://{bucket}/"
    if prefix:
        base += prefix + "/"
    return base or ("s3://" + bucket + "/")


def default_storage_dest(config=None):
    return _storage_dest(None, config)


def upload_file(path, dest=None, tool=None, config=None):
    """Upload one file to object storage with an installed CLI."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    path = os.path.abspath(os.path.expanduser(path or ""))
    if not path or not os.path.isfile(path):
        return {"ok": False, "error": f"file not found: {path or '(empty)'}",
                "command": "", "output": ""}
    dest = _storage_dest(dest, cfg)
    if not dest:
        return {"ok": False, "error":
                "no upload destination — pass --dest or set storage_bucket or CRDFORGE_STORAGE_DEST",
                "command": "", "output": ""}
    if dest.endswith("/"):
        dest = dest + os.path.basename(path)
    try:
        args = storage_command(path, dest, tool=tool, config=cfg)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "command": "", "output": ""}
    res = _run(args, env=_storage_env(cfg))
    return {"ok": res["ok"], "error": None if res["ok"] else (res["err"] or "upload failed"),
            "command": res["command"], "output": (res["out"] + res["err"]).strip(),
            "dest": dest}


def archive_folder(directory, out_file=None, config=None):
    """Create a tar.gz archive for a chart or manifest folder."""
    directory = os.path.abspath(os.path.expanduser(directory or ""))
    if not directory or not os.path.isdir(directory):
        return {"ok": False, "path": "", "error": f"directory not found: {directory or '(empty)'}"}
    if not out_file:
        base = os.path.basename(directory.rstrip(os.sep)) or "crdforge"
        out_dir = os.path.join(tempfile.gettempdir(), "crdforge-archives")
        os.makedirs(out_dir, exist_ok=True)
        out_file = os.path.join(out_dir, f"{base}-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz")
    out_file = os.path.abspath(os.path.expanduser(out_file))
    parent = os.path.dirname(out_file)
    if parent:
        os.makedirs(parent, exist_ok=True)
    try:
        with tarfile.open(out_file, "w:gz") as tf:
            tf.add(directory, arcname=os.path.basename(directory.rstrip(os.sep)) or "folder")
    except (OSError, tarfile.TarError) as exc:
        return {"ok": False, "path": out_file, "error": str(exc)}
    return {"ok": True, "path": out_file, "error": None}


def upload_folder(directory, dest=None, tar=False, tool=None, config=None,
                  archive_path=None):
    """Upload a folder recursively, or archive it as tar.gz and upload."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    directory = os.path.abspath(os.path.expanduser(directory or ""))
    if not directory or not os.path.isdir(directory):
        return {"ok": False, "error": f"directory not found: {directory or '(empty)'}",
                "command": "", "output": "", "mode": "tar" if tar else "folder"}
    dest = _storage_dest(dest, cfg)
    if not dest:
        return {"ok": False,
                "error": "no upload destination — pass --dest or set storage_bucket or CRDFORGE_STORAGE_DEST",
                "command": "", "output": "", "mode": "tar" if tar else "folder"}
    if tar:
        res = archive_folder(directory, out_file=archive_path)
        if not res["ok"]:
            return {"ok": False, "error": res["error"], "command": "",
                    "output": "", "mode": "tar", "archive": res.get("path", "")}
        archive = res["path"]
        target = dest
        if (target.endswith("/")
                or not target.lower().endswith((".tar.gz", ".tgz"))):
            target = target.rstrip("/") + "/" + os.path.basename(archive)
        upload = upload_file(archive, dest=target, tool=tool, config=cfg)
        upload["mode"] = "tar"
        upload["archive"] = archive
        upload["source"] = directory
        return upload
    if not dest.endswith("/"):
        dest += "/" + os.path.basename(directory.rstrip(os.sep))
    try:
        args = storage_command(directory, dest, tool=tool, recursive=True, config=cfg)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "command": "", "output": "",
                "mode": "folder"}
    res = _run(args, env=_storage_env(cfg))
    return {"ok": res["ok"], "error": None if res["ok"] else (res["err"] or "upload failed"),
            "command": res["command"], "output": (res["out"] + res["err"]).strip(),
            "mode": "folder", "source": directory, "dest": dest}


def upload_path(path, dest=None, tar=False, tool=None, config=None, archive_path=None):
    """Upload a file or folder. Folders use tar.gz when ``tar`` is true."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    path = os.path.abspath(os.path.expanduser(path or ""))
    if os.path.isdir(path):
        res = upload_folder(path, dest=dest, tar=tar, tool=tool, config=cfg,
                            archive_path=archive_path)
    elif os.path.isfile(path):
        res = upload_file(path, dest=dest, tool=tool, config=cfg)
        res["mode"] = "file"
    else:
        return {"ok": False, "error": f"path not found: {path or '(empty)'}",
                "command": "", "output": "", "mode": "tar" if tar else "file"}
    if res.get("ok") and bool(cfg.get("git_auto_commit")):
        git_res = git_version_path(path, config=cfg)
        res["git"] = git_res
    return res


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
    repo = str(cfg.get("git_repo_url") or cfg.get("argocd_repo_url") or "").strip()
    dest = default_storage_dest(cfg)
    git_ready = bool(_which("git") and (repo or cfg.get("git_token")))
    git_detail = (f"git found · repo {repo}" if _which("git") and repo else
                  "git found · set git_repo_url" if _which("git") else
                  "git is not installed")
    if _which("git") and (cfg.get("git_token") or cfg.get("git_ssh_key_file")):
        git_detail += " · credentials configured"
    return [
        {"key": "git", "label": "Git hosting",
         "ready": git_ready, "detail": git_detail},
        {"key": "storage", "label": "Object storage",
         "ready": bool(storage and dest),
         "detail": (f"{storage} found · dest {dest}" if storage and dest else
                    f"{storage} found · set storage_bucket or CRDFORGE_STORAGE_DEST" if storage else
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

# ---- Helm chart registry --------------------------------------------------

def _chart_meta(chart_dir):
    import os
    import yaml
    path = os.path.join(chart_dir, "Chart.yaml")
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return str(data.get("name") or os.path.basename(os.path.abspath(chart_dir))), str(data.get("version") or "0.1.0")


def _registry_host(registry=None, config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    value = str(registry or cfg.get("helm_registry") or "").strip()
    if not value:
        return "", ""
    value = value.rstrip("/")
    bare = value[6:] if value.startswith("oci://") else value
    host = bare.split("/", 1)[0]
    return value, host


def helm_registry_login(registry=None, config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    ref, host = _registry_host(registry, cfg)
    user = str(cfg.get("helm_registry_username") or "").strip()
    password = str(cfg.get("helm_registry_password") or "")
    if not host or not user:
        return {"ok": True, "skipped": True, "command": "", "output": "", "error": None}
    res = _run(["helm", "registry", "login", host, "--username", user,
                "--password", password])
    return {"ok": res["ok"], "skipped": False, "command": res["command"],
            "output": res["out"].strip(), "error": res["err"].strip() or None}


def helm_chart_push(chart_dir, registry=None, config=None):
    """Package a Helm chart folder and push it to an OCI registry."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    ref, host = _registry_host(registry, cfg)
    if not ref:
        return {"ok": False, "error": "set helm_registry or pass --registry",
                "command": "", "output": "", "ref": ""}
    login = helm_registry_login(registry, cfg)
    if not login["ok"]:
        return {"ok": False, "error": login["error"], "command": login["command"],
                "output": login["output"], "ref": ""}
    archived = archive_folder(chart_dir, config=cfg)
    if not archived.get("ok"):
        return {"ok": False, "error": archived.get("error") or "could not package chart",
                "command": "", "output": "", "ref": ""}
    archive = archived["path"]
    name, version = _chart_meta(chart_dir)
    dest = ref if ref.startswith("oci://") else "oci://" + ref
    res = _run(["helm", "push", archive, dest])
    return {"ok": res["ok"], "error": res["err"].strip() or None,
            "command": res["command"], "output": res["out"].strip(),
            "archive": archive, "ref": f"{dest}/{name}:{version}"}


def helm_chart_pull(chart_ref, out_dir=None, untar=False, registry=None, config=None):
    """Pull a Helm chart from an OCI registry (or classic repo reference)."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    ref = str(chart_ref or "").strip()
    if not ref:
        return {"ok": False, "error": "chart reference is empty", "command": "", "output": ""}
    if registry and not ref.startswith(("oci://", "http://", "https://")):
        base = str(registry).rstrip("/")
        if not base.startswith("oci://"):
            base = "oci://" + base
        ref = base + "/" + ref
    login = helm_registry_login(registry, cfg)
    if not login["ok"]:
        return {"ok": False, "error": login["error"], "command": login["command"],
                "output": login["output"]}
    args = ["helm", "pull", ref]
    if out_dir:
        args += ["--destination", str(out_dir)]
    if untar:
        args.append("--untar")
    res = _run(args)
    return {"ok": res["ok"], "error": res["err"].strip() or None,
            "command": res["command"], "output": res["out"].strip(), "ref": ref}


# ---- Jira and Confluence export -------------------------------------------

def _atlassian_request(url, payload, email, token, timeout=15):
    import base64
    import urllib.request
    auth = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": "Basic " + auth,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "crdforge",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
            try:
                body = json.loads(text) if text else {}
            except ValueError:
                body = {"raw": text}
            return {"ok": 200 <= int(getattr(resp, "status", 200)) < 300,
                    "status": int(getattr(resp, "status", 200)), "data": body,
                    "error": None}
    except Exception as exc:
        return {"ok": False, "status": 0, "data": {}, "error": str(exc)}


def _manifest_title(path, fallback="crdforge manifest"):
    import os
    name = os.path.basename(str(path or "")) or fallback
    return f"crdforge: {name}"


def jira_create_issue(summary, description="", project=None, issue_type=None,
                      labels=None, config=None, timeout=15):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    base = str(cfg.get("jira_url") or "").strip().rstrip("/")
    project_key = str(project or cfg.get("jira_project") or "").strip()
    email = str(cfg.get("jira_email") or "").strip()
    token = str(cfg.get("jira_token") or "")
    if not base:
        return {"ok": False, "error": "set jira_url"}
    if not project_key:
        return {"ok": False, "error": "set jira_project or pass --project"}
    if not email or not token:
        return {"ok": False, "error": "set jira_email and jira_token"}
    fields = {
        "project": {"key": project_key},
        "summary": str(summary or "crdforge export")[:250],
        "description": str(description or ""),
        "issuetype": {"name": str(issue_type or cfg.get("jira_issue_type") or "Task")},
    }
    if labels:
        fields["labels"] = list(labels)
    res = _atlassian_request(base + "/rest/api/2/issue",
                             {"fields": fields}, email, token, timeout)
    data = res.get("data") or {}
    issue_key = data.get("key") or ""
    if res["ok"]:
        res["key"] = issue_key
        res["url"] = f"{base}/browse/{issue_key}" if issue_key else base
    return res


def jira_export_manifest(path, summary=None, description=None, project=None,
                         issue_type=None, config=None):
    import os
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    title = summary or _manifest_title(path)
    body = description if description is not None else (
        f"Exported from crdforge: {os.path.abspath(path)}\n\n{{noformat}}\n{text}\n{{noformat}}")
    return jira_create_issue(title, body, project=project, issue_type=issue_type,
                             config=config)


def confluence_create_page(title, body, space=None, parent_id=None,
                           config=None, timeout=15):
    import html
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    base = str(cfg.get("confluence_url") or "").strip().rstrip("/")
    space_key = str(space or cfg.get("confluence_space") or "").strip()
    email = str(cfg.get("confluence_email") or cfg.get("jira_email") or "").strip()
    token = str(cfg.get("confluence_token") or cfg.get("jira_token") or "")
    if not base:
        return {"ok": False, "error": "set confluence_url"}
    if not space_key:
        return {"ok": False, "error": "set confluence_space or pass --space"}
    if not email or not token:
        return {"ok": False, "error": "set confluence_email and confluence_token"}
    storage = "<pre>" + html.escape(str(body or "")) + "</pre>"
    payload = {
        "type": "page",
        "title": str(title or "crdforge page")[:250],
        "space": {"key": space_key},
        "body": {"storage": {"value": storage, "representation": "storage"}},
    }
    pid = str(parent_id or cfg.get("confluence_parent_id") or "").strip()
    if pid:
        payload["ancestors"] = [{"id": pid}]
    # base may already end with /wiki; Confluence REST path is below /wiki
    if base.endswith("/wiki"):
        url = base + "/rest/api/content"
    else:
        url = base + "/wiki/rest/api/content"
    res = _atlassian_request(url, payload, email, token, timeout)
    data = res.get("data") or {}
    if res["ok"]:
        page_id = data.get("id") or ""
        res["id"] = page_id
        res["url"] = (f"{base}/pages/{page_id}" if page_id else base)
    return res


def confluence_export_manifest(path, title=None, body=None, space=None,
                               parent_id=None, config=None):
    import os
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    name = title or _manifest_title(path)
    content = body if body is not None else f"Exported from crdforge: {os.path.abspath(path)}\n\n{text}"
    return confluence_create_page(name, content, space=space, parent_id=parent_id,
                                  config=config)

