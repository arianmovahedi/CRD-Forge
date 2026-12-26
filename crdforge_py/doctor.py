"""Environment checks for `crdforge doctor`."""
from __future__ import annotations

import os
import shutil
import sys

from . import cluster
from . import config as config_mod


def _check(name, status, detail, hint=None):
    return {"name": name, "status": status, "detail": str(detail or ""),
            "hint": str(hint or "")}


def _dir_writable(path):
    target = path
    while target and not os.path.exists(target):
        parent = os.path.dirname(target)
        if parent == target:
            break
        target = parent
    return bool(target) and os.path.isdir(target) and os.access(target, os.W_OK)


def run_checks(context=None):
    checks = []
    ver = sys.version_info
    checks.append(_check(
        "python", "ok" if ver >= (3, 9) else "fail",
        f"{ver.major}.{ver.minor}.{ver.micro}",
        "Python 3.9 or newer is required."))

    try:
        cfg = config_mod.load()
        checks.append(_check("config", "ok", config_mod.config_path()))
    except config_mod.ConfigError as exc:
        cfg = dict(config_mod.DEFAULTS)
        checks.append(_check("config", "fail", str(exc),
                             "Fix config.toml, or run 'crdforge config edit'."))

    cfg_dir = os.path.dirname(config_mod.config_path()) or "."
    ok_dir = _dir_writable(cfg_dir)
    checks.append(_check(
        "config writable", "ok" if ok_dir else "fail", cfg_dir,
        "Make the config folder writable so crdforge can save settings."))

    kube = shutil.which("kubectl")
    if kube:
        checks.append(_check("kubectl", "ok", kube))
    else:
        checks.append(_check("kubectl", "fail", "not found on PATH",
                             "Install kubectl and add it to PATH."))
    helm = shutil.which("helm")
    if helm:
        checks.append(_check("helm", "ok", helm))
    else:
        checks.append(_check("helm", "warn", "not found on PATH",
                             "Helm features need the helm binary."))

    ctx = context or cluster.current_context() or ""
    checks.append(_check(
        "context", "ok" if ctx else "warn", ctx or "(none selected)",
        "Run 'kubectl config use-context NAME' or set kube_context in config.toml."))

    version = cluster.run(["get", "--raw=/version"], timeout=10)
    if version.ok:
        checks.append(_check("cluster", "ok",
                             ctx or "current kubeconfig context"))
        req = {"verb": "list", "resource": "pods", "name": None,
               "namespace": None, "subresource": None, "as_user": None,
               "as_group": None}
        res = cluster.can_i(context, req)
        allowed = cluster.can_i_allowed(res)
        if allowed:
            checks.append(_check("permissions", "ok", "list pods is allowed"))
        elif allowed is False:
            checks.append(_check(
                "permissions", "warn", "list pods is not allowed",
                "Ask a cluster admin for read access, or check the context."))
        else:
            checks.append(_check(
                "permissions", "warn",
                (res.err or res.out or "can-i returned no clear answer").strip(),
                "Run 'kubectl auth can-i list pods' to inspect access."))
    else:
        detail = (version.err or version.out or "cluster is not reachable").strip()
        first = next((ln.strip() for ln in detail.splitlines() if ln.strip()),
                     "cluster is not reachable")
        checks.append(_check(
            "cluster", "fail", first,
            "Check that the cluster is running and the kubeconfig is valid."))

    save_dir = os.path.expanduser(str(cfg.get("save_dir") or "."))
    if os.path.isdir(save_dir):
        if os.access(save_dir, os.W_OK):
            checks.append(_check("save_dir", "ok", save_dir))
        else:
            checks.append(_check("save_dir", "fail", f"{save_dir} is not writable",
                                 "Pick another save_dir in config.toml."))
    else:
        checks.append(_check("save_dir", "warn", f"{save_dir} does not exist yet",
                             "crdforge creates it when it saves a manifest."))

    ok = not any(c["status"] == "fail" for c in checks)
    return {"ok": ok, "context": ctx, "checks": checks}


def format_report(result):
    label = {"ok": "OK", "warn": "WARN", "fail": "FAIL"}
    lines = []
    for c in result.get("checks") or []:
        lines.append(f"[{label.get(c['status'], c['status'])}] "
                     f"{c['name']}: {c['detail']}")
        if c.get("status") != "ok" and c.get("hint"):
            lines.append(f"       {c['hint']}")
    lines.append("")
    lines.append("All checks passed." if result.get("ok")
                 else "One or more checks failed.")
    return "\n".join(lines)
