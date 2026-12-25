"""Native text export for Node Configurations builders.

The node configuration kinds are edited with the normal schema tree.  When
they are saved, this module turns the values into the format a node reads:
TOML for containerd / CRI-O, JSON for CNI, sysctl and module-load files,
systemd units, chrony.conf, etcd YAML, haproxy.cfg, and BIND 9 named.conf
plus one zone file per zone (db.<zone>).
"""
from __future__ import annotations

import base64
import json
import os
import re
import time

import yaml

META_PREFIX = "# crdforge-meta: "
JSON_META_KEY = "_crdforge"

EXPORT_KEYS = {
    "containerdconfiguration", "crioconfiguration", "cniconfiguration",
    "kernelmodules", "sysctlparameters", "systemdunit",
    "chronyconfiguration", "etcdconfiguration", "haproxyconfiguration",
    "bind9configuration",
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
    "bind9configuration": "named.conf",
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
    if v.get("snapshotter"):
        cri["snapshotter"] = v["snapshotter"]
    if v.get("runtime"):
        cri["default_runtime_name"] = v["runtime"]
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


def _crio_toml(values):
    v = _clean(values)
    known = {
        "root": ("crio", "root"),
        "runroot": ("crio", "runroot"),
        "storage_driver": ("crio", "storage_driver"),
        "storage_option": ("crio", "storage_option"),
        "default_runtime": ("crio.runtime", "default_runtime"),
        "runtimes": ("crio.runtime", "runtimes"),
        "cgroup_manager": ("crio.runtime", "cgroup_manager"),
        "log_level": ("crio.runtime", "log_level"),
        "log_dir": ("crio.runtime", "log_dir"),
        "conmon": ("crio.runtime", "conmon"),
        "conmon_cgroup": ("crio.runtime", "conmon_cgroup"),
        "default_capabilities": ("crio.runtime", "default_capabilities"),
        "pids_limit": ("crio.runtime", "pids_limit"),
        "default_env": ("crio.runtime", "default_env"),
        "default_sysctls": ("crio.runtime", "default_sysctls"),
        "ctr_stop_timeout": ("crio.runtime", "ctr_stop_timeout"),
        "selinux": ("crio.runtime", "selinux"),
        "seccomp_profile": ("crio.runtime", "seccomp_profile"),
        "pause_image": ("crio.image", "pause_image"),
        "pause_command": ("crio.image", "pause_command"),
        "image_volumes": ("crio.image", "image_volumes"),
        "network_dir": ("crio.network", "network_dir"),
        "cni_default_network": ("crio.network", "cni_default_network"),
        "enable_metrics": ("crio.metrics", "enable_metrics"),
        "metrics_port": ("crio.metrics", "metrics_port"),
    }
    out = {}
    for key, value in v.items():
        if value is None:
            continue
        target = known.get(key)
        if target is None:
            out.setdefault("crio", {})[key] = value
            continue
        section, name = target
        if section == "crio":
            out.setdefault(section, {})[name] = value
        else:
            out.setdefault("crio", {}).setdefault(
                section.split(".", 1)[1], {})[name] = value
    if not out:
        out = {"crio": {}}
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
    blacklist = v.get("blacklist")
    if isinstance(blacklist, list):
        entries = [str(x).strip() for x in blacklist if str(x).strip()]
        if entries:
            lines.append("")
            lines.append("# /etc/modprobe.d/crdforge-blacklist.conf")
            for name in entries:
                lines.append(f"blacklist {name}")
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


def _sd_bool(val):
    return "yes" if val else "no"


def _systemd_unit(values):
    v = _clean(values)
    unit = ["[Unit]"]
    if v.get("description"):
        unit.append(f"Description={v['description']}")
    for key, directive in (("after", "After"), ("requires", "Requires"),
                           ("wants", "Wants"), ("before", "Before")):
        val = v.get(key)
        if isinstance(val, list) and val:
            unit.append(f"{directive}=" + " ".join(str(x) for x in val))
        elif isinstance(val, str) and val:
            unit.append(f"{directive}={val}")
    if v.get("start_limit_burst") not in (None, ""):
        unit.append(f"StartLimitBurst={v['start_limit_burst']}")
    if v.get("start_limit_interval"):
        unit.append(f"StartLimitIntervalSec={v['start_limit_interval']}")
    service = ["", "[Service]"]
    for key, directive in (("type", "Type"), ("exec_start", "ExecStart"),
                           ("exec_reload", "ExecReload"),
                           ("exec_stop", "ExecStop"), ("user", "User"),
                           ("group", "Group"), ("working_directory", "WorkingDirectory"),
                           ("restart", "Restart"), ("restart_sec", "RestartSec"),
                           ("kill_mode", "KillMode"),
                           ("limit_nofile", "LimitNOFILE"),
                           ("oom_score_adjust", "OOMScoreAdjust")):
        val = v.get(key)
        if val not in (None, ""):
            service.append(f"{directive}={val}")
    for key, directive in (("protect_system", "ProtectSystem"),
                           ("protect_home", "ProtectHome")):
        val = v.get(key)
        if val not in (None, ""):
            service.append(f"{directive}={val}")
    for key, directive in (("private_tmp", "PrivateTmp"),
                           ("private_devices", "PrivateDevices"),
                           ("no_new_privileges", "NoNewPrivileges"),
                           ("protect_kernel_tunables", "ProtectKernelTunables"),
                           ("protect_kernel_modules", "ProtectKernelModules"),
                           ("protect_control_groups", "ProtectControlGroups"),
                           ("protect_clock", "ProtectClock")):
        val = v.get(key)
        if val is not None:
            service.append(f"{directive}={_sd_bool(val)}")
    families = v.get("restrict_address_families")
    if isinstance(families, list) and families:
        service.append("RestrictAddressFamilies=" + " ".join(str(x) for x in families))
    ro_paths = v.get("read_only_paths")
    if isinstance(ro_paths, list) and ro_paths:
        service.append("ReadOnlyPaths=" + " ".join(str(x) for x in ro_paths))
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
    suffix = ""
    if v.get("iburst"):
        suffix += " iburst"
    if v.get("nts"):
        suffix += " nts"
    for key in ("servers", "pools"):
        val = v.get(key)
        if isinstance(val, list):
            directive = "server" if key == "servers" else "pool"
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
    port = v.get("port")
    if port not in (None, "") and str(port) != "123":
        lines.append(f"port {port}")
    if v.get("cmdport") is not None:
        lines.append(f"cmdport {v['cmdport']}")
    if v.get("local_stratum") is not None:
        lines.append(f"local stratum {v['local_stratum']}")
    if v.get("max_sources") is not None:
        lines.append(f"maxsources {v['max_sources']}")
    if v.get("min_sources") is not None:
        lines.append(f"minsources {v['min_sources']}")
    if v.get("leapsecmode"):
        lines.append(f"leapsecmode {v['leapsecmode']}")
    if v.get("leapsectz"):
        lines.append(f"leapsectz {v['leapsectz']}")
    if v.get("log_tracking"):
        lines.append("log tracking")
    if v.get("log_statistics"):
        lines.append("log statistics")
    return "\n".join(lines) + ("\n" if lines else "")


def _haproxy(values):
    v = _clean(values)
    mode = v.get("mode") or "tcp"
    maxconn = v.get("maxconn") or 2000
    lines = ["global", f"    maxconn {maxconn}"]
    if v.get("nbthread") is not None:
        lines.append(f"    nbthread {v['nbthread']}")
    lines += ["", "defaults", f"    mode {mode}"]
    for key, directive in (("timeout_client", "timeout client"),
                           ("timeout_server", "timeout server"),
                           ("timeout_connect", "timeout connect"),
                           ("timeout_check", "timeout check")):
        val = v.get(key)
        if val:
            lines.append(f"    {directive} {val}")
    for option in v.get("defaults_options") or []:
        if option:
            text = str(option).strip()
            if not text.startswith("option "):
                text = "option " + text
            lines.append(f"    {text}")
    if v.get("stats_bind"):
        lines += ["", "frontend stats", f"    bind {v['stats_bind']}",
                  "    stats enable", f"    stats uri {v.get('stats_uri') or '/stats'}"]
        if v.get("stats_refresh"):
            lines.append(f"    stats refresh {v['stats_refresh']}")
    lines += ["", "frontend kubernetes-apiserver",
              f"    bind {v.get('frontend_bind') or '*:6443'}",
              f"    mode {mode}"]
    for option in v.get("frontend_options") or []:
        if option:
            text = str(option).strip()
            if not text.startswith("option "):
                text = "option " + text
            lines.append(f"    {text}")
    lines.append("    default_backend kubernetes-apiserver" if not v.get("backend_name")
                 else f"    default_backend {v.get('backend_name')}")
    lines += ["", f"backend {v.get('backend_name') or 'kubernetes-apiserver'}",
              f"    mode {mode}",
              f"    balance {v.get('balance') or 'roundrobin'}"]
    for option in v.get("options") or []:
        if option:
            text = str(option).strip()
            if not text.startswith("option "):
                text = "option " + text
            lines.append(f"    {text}")
    servers = v.get("backend_servers") or []
    for i, server in enumerate(servers, 1):
        if server:
            lines.append(f"    server node{i} {server}:{v.get('backend_port', 6443)} check")
    return "\n".join(lines) + "\n"


def _etcd_yaml(values):
    v = _clean(values)
    out = {}
    for key, value in v.items():
        if value is None or value == "" or value == []:
            continue
        # etcd accepts its flag names (hyphenated) in the YAML config file.
        out[str(key).replace("_", "-")] = value
    return yaml.safe_dump(out, sort_keys=False)


def _fqdn(name):
    name = str(name or "").strip()
    if not name or name == "@":
        return name
    if name.endswith("."):
        return name
    return name + "."


def _zone_filename(zone):
    name = str(zone.get("name") or "zone").strip()
    provided = zone.get("file")
    if isinstance(provided, str) and provided.strip():
        fname = os.path.basename(provided.strip())
    else:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", name).replace("..", "_").strip(".")
        fname = f"db.{safe or 'zone'}"
    return fname


def _bind9_conf(values):
    v = _clean(values)
    opts = v.get("options") if isinstance(v.get("options"), dict) else {}
    lines = ["// /etc/bind/named.conf — generated by crdforge", "options {"]
    directory = opts.get("directory") or "/var/cache/bind"
    lines.append(f'    directory "{directory}";')
    port = opts.get("port")
    if port not in (None, "") and str(port) != "53":
        lines.append(f"    port {int(port)};")
    for key, directive in (("listen_on", "listen-on"),
                           ("listen_on_v6", "listen-on-v6"),
                           ("allow_query", "allow-query"),
                           ("allow_recursion", "allow-recursion"),
                           ("allow_transfer", "allow-transfer")):
        vals = opts.get(key)
        if isinstance(vals, list) and vals:
            joined = "; ".join(str(x).strip() for x in vals if str(x).strip())
            if joined:
                lines.append(f"    {directive} {{ {joined}; }};")
    if opts.get("recursion") is not None:
        lines.append(f"    recursion {_sd_bool(opts['recursion'])};")
    forwarders = opts.get("forwarders")
    if isinstance(forwarders, list):
        joined = "; ".join(str(x).strip() for x in forwarders if str(x).strip())
        if joined:
            lines.append(f"    forwarders {{ {joined}; }};")
    if opts.get("forward"):
        lines.append(f"    forward {opts['forward']};")
    if opts.get("dnssec_validation"):
        lines.append(f"    dnssec-validation {opts['dnssec_validation']};")
    if opts.get("querylog") is not None:
        lines.append(f"    querylog {_sd_bool(opts['querylog'])};")
    if opts.get("minimal_responses") is not None:
        lines.append(f"    minimal-responses {_sd_bool(opts['minimal_responses'])};")
    if opts.get("pid_file"):
        lines.append(f'    pid-file "{opts["pid_file"]}";')
    lines.append("};")
    zones = v.get("zones")
    if isinstance(zones, list):
        for zone in zones:
            if not isinstance(zone, dict):
                continue
            name = str(zone.get("name") or "").strip()
            if not name:
                continue
            ztype = zone.get("type") or "primary"
            lines += ["", f'zone "{name}" IN {{',
                      f"    type {ztype};",
                      f'    file "{_zone_filename(zone)}";']
            primaries = zone.get("primaries")
            if isinstance(primaries, list):
                joined = "; ".join(str(x).strip() for x in primaries if str(x).strip())
                if joined:
                    lines.append(f"    primaries {{ {joined}; }};")
            for key, directive in (("allow_update", "allow-update"),
                                   ("allow_transfer", "allow-transfer")):
                vals = zone.get(key)
                if isinstance(vals, list):
                    joined = "; ".join(str(x).strip() for x in vals if str(x).strip())
                    if joined:
                        lines.append(f"    {directive} {{ {joined}; }};")
            lines.append("};")
    return "\n".join(lines) + "\n"


def _bind9_zone_text(zone):
    name = str(zone.get("name") or "").strip()
    ttl = zone.get("ttl") or 3600
    soa = zone.get("soa") if isinstance(zone.get("soa"), dict) else {}
    records = zone.get("records") if isinstance(zone.get("records"), list) else []
    ns_default = None
    for rec in records:
        if isinstance(rec, dict) and str(rec.get("type") or "").upper() == "NS" \
                and rec.get("value"):
            ns_default = _fqdn(rec["value"])
            break
    primary_ns = _fqdn(soa.get("primary_ns") or ns_default or f"ns1.{name}")
    admin = _fqdn(soa.get("admin") or f"hostmaster.{name}")
    serial = soa.get("serial") or int(time.strftime("%Y%m%d") + "01")
    refresh = soa.get("refresh") or 3600
    retry = soa.get("retry") or 900
    expire = soa.get("expire") or 604800
    minimum = soa.get("minimum") or 300
    lines = [f"$TTL {ttl}", f"@   IN  SOA {primary_ns} {admin} (",
             f"        {serial} ; serial",
             f"        {refresh} ; refresh",
             f"        {retry} ; retry",
             f"        {expire} ; expire",
             f"        {minimum} ; minimum",
             ")"]
    if not any(isinstance(r, dict) and str(r.get("type") or "").upper() == "NS"
               for r in records):
        lines.append(f"@    IN  NS  {primary_ns}")
    for rec in records:
        if not isinstance(rec, dict):
            continue
        rname = str(rec.get("name") or "@").strip() or "@"
        rtype = str(rec.get("type") or "A").upper()
        value = str(rec.get("value") or "").strip()
        if not value and rtype != "TXT":
            continue
        if rtype == "MX":
            target = _fqdn(value)
            value = f"{rec.get('priority', 10)} {target}"
        elif rtype == "SRV":
            target = _fqdn(value)
            value = (f"{rec.get('priority', 0)} {rec.get('weight', 0)} "
                     f"{rec.get('port', 0)} {target}")
        elif rtype in ("CNAME", "NS", "PTR"):
            value = _fqdn(value)
        elif rtype == "TXT" and not value.startswith('"'):
            value = json.dumps(value)
        rec_ttl = (str(rec.get("ttl")) + " ") if rec.get("ttl") not in (None, "") else ""
        lines.append(f"{rname} {rec_ttl}IN {rtype} {value}")
    return "\n".join(lines) + "\n"


def zone_files(crd_key, values):
    """Return extra files (name -> text) written next to a node config export."""
    if crd_key != "bind9configuration":
        return {}
    v = _clean(values)
    zones = v.get("zones")
    out = {}
    if isinstance(zones, list):
        for zone in zones:
            if not isinstance(zone, dict):
                continue
            if not str(zone.get("name") or "").strip():
                continue
            fname = _zone_filename(zone)
            text = _bind9_zone_text(zone)
            if fname in out:
                base, dot, ext = fname.partition(".")
                fname = f"{base}-{len(out) + 1}.{ext}" if dot else f"{fname}-{len(out) + 1}"
            out[fname] = text
    return out


def _metadata_record(crd_key, values):
    from .schema import BUNDLED
    b = next((x for x in BUNDLED if x.key == crd_key), None)
    return {
        "key": crd_key,
        "apiVersion": b.api_version if b else "",
        "kind": b.label if b else "",
        "values": values if isinstance(values, dict) else {},
    }


def metadata_token(crd_key, values):
    """Encode a node configuration as one base64 metadata token."""
    raw = json.dumps(_metadata_record(crd_key, values), sort_keys=True,
                     ensure_ascii=False).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def metadata_comment(crd_key, values):
    return META_PREFIX + metadata_token(crd_key, values) + "\n"


def extract_metadata(text):
    """Read the crdforge metadata token back from a native node file.

    Returns a dict with ``key``, ``apiVersion``, ``kind``, and ``values``, or
    None when the text has no crdforge metadata.
    """
    if not isinstance(text, str):
        return None
    token = None
    for line in text.splitlines()[:5]:
        if line.startswith(META_PREFIX):
            token = line[len(META_PREFIX):].strip()
            break
    if token is None:
        stripped = text.lstrip()
        if stripped.startswith("{"):
            try:
                obj = json.loads(text)
            except Exception:
                obj = None
            if isinstance(obj, dict) and isinstance(obj.get(JSON_META_KEY), str):
                token = obj[JSON_META_KEY]
    if not token:
        return None
    try:
        raw = base64.b64decode(token.encode("ascii")).decode("utf-8")
        meta = json.loads(raw)
    except Exception:
        return None
    if not isinstance(meta, dict) or not isinstance(meta.get("key"), str):
        return None
    return meta


def embed_metadata(crd_key, text, values):
    """Add the import metadata to a native file."""
    if crd_key == "cniconfiguration":
        try:
            obj = json.loads(text)
        except Exception:
            return text
        if isinstance(obj, dict):
            obj[JSON_META_KEY] = metadata_token(crd_key, values)
            return json.dumps(obj, indent=2) + "\n"
        return text
    return metadata_comment(crd_key, values) + text


def export_text(crd_key, values):
    """Return the native text for a node configuration kind, or None."""
    if crd_key not in EXPORT_KEYS:
        return None
    v = _clean(values)
    text = None
    if crd_key == "containerdconfiguration":
        text = _containerd_toml(values)
    elif crd_key == "crioconfiguration":
        text = _crio_toml(values)
    elif crd_key == "cniconfiguration":
        text = json.dumps(v, indent=2) + "\n"
    elif crd_key == "kernelmodules":
        text = _kernelmodules(v)
    elif crd_key == "sysctlparameters":
        text = _sysctl(v)
    elif crd_key == "systemdunit":
        text = _systemd_unit(values)
    elif crd_key == "chronyconfiguration":
        text = _chrony(values)
    elif crd_key == "etcdconfiguration":
        text = _etcd_yaml(v)
    elif crd_key == "haproxyconfiguration":
        text = _haproxy(values)
    elif crd_key == "bind9configuration":
        text = _bind9_conf(values)
    if text is None:
        return None
    return embed_metadata(crd_key, text, values)
