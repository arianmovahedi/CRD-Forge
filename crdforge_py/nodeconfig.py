"""Native text export for Node Configurations builders.

The node configuration kinds are edited with the normal schema tree.  When
they are saved, this module turns the values into the format a node reads:
TOML for containerd / CRI-O, JSON for CNI, sysctl and module-load files,
systemd units, chrony.conf, etcd YAML, and haproxy.cfg.
"""
from __future__ import annotations

import json
import re

import yaml

EXPORT_KEYS = {
    "containerdconfiguration", "crioconfiguration", "cniconfiguration",
    "kernelmodules", "sysctlparameters", "systemdunit",
    "chronyconfiguration", "etcdconfiguration", "haproxyconfiguration",
}

_FILENAMES = {
    "containerdconfiguration": "containerd.toml",
    "crioconfiguration": "crio.conf",
    "cniconfiguration": "10-crdforge.conflist",
    "kernelmodules": "kubernetes.conf",
    "sysctlparameters": "99-kubernetes.conf",
    "systemdunit": "kubelet.service",
    "chronyconfiguration": "chrony.conf",
    "etcdconfiguration": "etcd.yaml",
    "haproxyconfiguration": "haproxy.cfg",
}


def suggested_filename(crd_key, values=None):
    name = _FILENAMES.get(crd_key, crd_key + ".yaml")
    meta = values.get("metadata") if isinstance(values, dict) else None
    if isinstance(meta, dict) and isinstance(meta.get("name"), str) and meta["name"]:
        base = name
        ext = "." + base.rsplit(".", 1)[1] if "." in base else ""
        return meta["name"] + ext
    return name


def _clean(values):
    out = {}
    if not isinstance(values, dict):
        return out
    for k, v in values.items():
        if k in ("metadata", "apiVersion", "kind", "status"):
            continue
        out[k] = v
    return out


def _toml_key(key):
    if re.match(r"^[A-Za-z0-9_-]+$", key):
        return key
    return json.dumps(key)


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_toml_key(str(k))} = {_toml_value(x)}"
                                for k, x in v.items()) + " }"
    return json.dumps(str(v))


def toml_dumps(data):
    """Small TOML writer for scalar values, arrays, and nested tables."""
    lines = []

    def emit(table, path):
        if path:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append("[" + ".".join(_toml_key(str(p)) for p in path) + "]")
        scalars = [(k, v) for k, v in table.items()
                   if not isinstance(v, dict) and v is not None]
        tables = [(k, v) for k, v in table.items() if isinstance(v, dict)]
        for k, v in scalars:
            lines.append(f"{_toml_key(str(k))} = {_toml_value(v)}")
        for k, v in tables:
            emit(v, path + [str(k)])

    emit(data, [])
    return "\n".join(lines).rstrip() + "\n"


def _containerd_toml(values):
    v = _clean(values)
    out = {"version": v.get("version", 2)}
    for key in ("root", "state", "temp", "plugin_dir"):
        val = v.get(key)
        if val not in (None, ""):
            out[key] = val
    imports = v.get("imports")
    if isinstance(imports, list) and imports:
        out["imports"] = [str(x) for x in imports]
    for key in ("grpc", "debug", "metrics"):
        tbl = v.get(key)
        if isinstance(tbl, dict) and tbl:
            out[key] = {k: x for k, x in tbl.items() if x not in (None, "")}
    plugins = {}
    raw_plugins = v.get("plugins")
    if isinstance(raw_plugins, dict):
        plugins = {str(k): x for k, x in raw_plugins.items() if isinstance(x, dict)}
    cri_id = "io.containerd.grpc.v1.cri"
    cri = dict(plugins.get(cri_id) or {})
    if v.get("sandbox_image"):
        cri["sandbox_image"] = v["sandbox_image"]
    if v.get("max_concurrent_downloads") is not None:
        cri["max_concurrent_downloads"] = v["max_concurrent_downloads"]
    driver = v.get("cgroup_driver")
    if driver:
        containerd = dict(cri.get("containerd") or {})
        runtimes = dict(containerd.get("runtimes") or {})
        runc = dict(runtimes.get("runc") or {})
        options = dict(runc.get("options") or {})
        options["SystemdCgroup"] = driver == "systemd"
        runc["options"] = options
        runtimes["runc"] = runc
        containerd["runtimes"] = runtimes
        cri["containerd"] = containerd
    if cri:
        plugins[cri_id] = cri
    if plugins:
        out["plugins"] = plugins
    return toml_dumps(out)


def _kernelmodules(v):
    lines = ["# /etc/modules-load.d/kubernetes.conf"]
    mods = v.get("modules")
    seen = set()
    if isinstance(mods, list):
        for item in mods:
            if isinstance(item, dict):
                name = item.get("name")
            else:
                name = item
            if isinstance(name, str) and name.strip() and name.strip() not in seen:
                seen.add(name.strip())
                lines.append(name.strip())
    common = v.get("modules_common")
    if isinstance(common, list):
        for name in common:
            if isinstance(name, str) and name.strip() and name.strip() not in seen:
                seen.add(name.strip())
                lines.append(name.strip())
    return "\n".join(lines) + "\n"


def _sysctl(v):
    lines = []
    for key in sorted(v):
        val = v[key]
        if val is None or val == "":
            continue
        if isinstance(val, bool):
            val = "1" if val else "0"
        lines.append(f"{key} = {val}")
    title = "# /etc/sysctl.d/99-kubernetes.conf"
    return title + "\n" + "\n".join(lines) + ("\n" if lines else "")


def _systemd_unit(values):
    v = _clean(values)
    unit = []
    unit.append("[Unit]")
    if v.get("description"):
        unit.append(f"Description={v['description']}")
    for key, directive in (("after", "After"), ("requires", "Requires"),
                           ("wants", "Wants")):
        val = v.get(key)
        if isinstance(val, list) and val:
            unit.append(f"{directive}=" + " ".join(str(x) for x in val))
        elif isinstance(val, str) and val:
            unit.append(f"{directive}={val}")
    service = ["", "[Service]"]
    for key, directive in (("exec_start", "ExecStart"), ("exec_reload", "ExecReload"),
                           ("exec_stop", "ExecStop"), ("user", "User"),
                           ("group", "Group"), ("restart", "Restart"),
                           ("type", "Type"), ("limit_nofile", "LimitNOFILE"),
                           ("oom_score_adjust", "OOMScoreAdjust")):
        val = v.get(key)
        if val not in (None, ""):
            service.append(f"{directive}={val}")
    env = v.get("environment")
    if isinstance(env, list):
        for item in env:
            service.append(f"Environment=\"{item}\"")
    install = ["", "[Install]"]
    wanted = v.get("wanted_by")
    if isinstance(wanted, list) and wanted:
        install.append("WantedBy=" + " ".join(str(x) for x in wanted))
    elif isinstance(wanted, str) and wanted:
        install.append(f"WantedBy={wanted}")
    return "\n".join(unit + service + install) + "\n"


def _chrony(values):
    v = _clean(values)
    lines = []
    for key in ("servers", "pools"):
        val = v.get(key)
        if isinstance(val, list):
            directive = "server" if key == "servers" else "pool"
            suffix = " iburst" if v.get("iburst") else ""
            for item in val:
                if item:
                    lines.append(f"{directive} {item}{suffix}")
    allow = v.get("allow")
    if isinstance(allow, list):
        for item in allow:
            if item:
                lines.append(f"allow {item}")
    for key in ("driftfile", "logdir"):
        if v.get(key):
            lines.append(f"{key} {v[key]}")
    makestep = v.get("makestep")
    if makestep:
        lines.append(f"makestep {makestep}")
    if v.get("rtcsync"):
        lines.append("rtcsync")
    return "\n".join(lines) + ("\n" if lines else "")


def _haproxy(values):
    v = _clean(values)
    mode = v.get("mode") or "tcp"
    lines = ["global", "    maxconn 2000", "", "defaults",
             f"    mode {mode}"]
    for key, directive in (("timeout_client", "timeout client"),
                           ("timeout_server", "timeout server"),
                           ("timeout_connect", "timeout connect")):
        if v.get(key):
            lines.append(f"    {directive} {v[key]}")
    if v.get("stats_bind"):
        lines += ["", "frontend stats", f"    bind {v['stats_bind']}",
                  "    stats enable", "    stats uri /stats"]
    lines += ["", "frontend kubernetes-apiserver",
              f"    bind {v.get('frontend_bind') or '*:6443'}",
              f"    mode {mode}",
              "    default_backend kubernetes-apiserver"]
    lines += ["", f"backend {v.get('backend_name') or 'kubernetes-apiserver'}",
              f"    mode {mode}",
              f"    balance {v.get('balance') or 'roundrobin'}"]
    for option in v.get("options") or []:
        if option:
            lines.append(f"    option {option}")
    servers = v.get("backend_servers") or []
    for i, server in enumerate(servers, 1):
        if server:
            lines.append(f"    server node{i} {server}:{v.get('backend_port', 6443)} check")
    return "\n".join(lines) + "\n"


def export_text(crd_key, values):
    """Return the native text for a node configuration kind, or None."""
    if crd_key not in EXPORT_KEYS:
        return None
    v = _clean(values)
    if crd_key == "containerdconfiguration":
        return _containerd_toml(values)
    if crd_key == "crioconfiguration":
        return toml_dumps(v)
    if crd_key == "cniconfiguration":
        return json.dumps(v, indent=2) + "\n"
    if crd_key == "kernelmodules":
        return _kernelmodules(v)
    if crd_key == "sysctlparameters":
        return _sysctl(v)
    if crd_key == "systemdunit":
        return _systemd_unit(values)
    if crd_key == "chronyconfiguration":
        return _chrony(values)
    if crd_key == "etcdconfiguration":
        return yaml.safe_dump(v, sort_keys=False)
    if crd_key == "haproxyconfiguration":
        return _haproxy(values)
    return None
