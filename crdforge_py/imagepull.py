"""Image puller: pull images from configured mirrors and re-tag them.

The configured mirrors replace a blocked source registry such as
registry.k8s.io.  For every image the plan tries candidate mirror
references, pulls the first one that works, then tags it back to the
original image name so Kubernetes manifests keep working unchanged.
"""
from __future__ import annotations

import shlex

DEFAULT_MIRRORS = ["registry.aliyuncs.com/google_containers"]

DEFAULT_IMAGES = [
    "registry.k8s.io/kube-apiserver:v1.32.13",
    "registry.k8s.io/kube-controller-manager:v1.32.13",
    "registry.k8s.io/kube-scheduler:v1.32.13",
    "registry.k8s.io/kube-proxy:v1.32.13",
    "registry.k8s.io/pause:3.10",
    "registry.k8s.io/etcd:3.5.24-0",
    "registry.k8s.io/coredns/coredns:v1.11.3",
    "registry.k8s.io/metrics-server/metrics-server:v0.7.2",
]


def parse_ref(ref, default_registry="registry.k8s.io"):
    """Split an image reference into registry, path, name, tag and target."""
    raw = str(ref or "").strip()
    if not raw:
        raise ValueError("empty image reference")
    if " " in raw:
        raise ValueError("image reference must not contain spaces")
    name_part, digest = (raw.split("@", 1) if "@" in raw else (raw, ""))
    slash = name_part.rfind("/")
    colon = name_part.rfind(":")
    if colon > slash:
        name, tag = name_part[:colon], name_part[colon + 1:]
    else:
        name, tag = name_part, "latest"
    pieces = [p for p in name.split("/") if p]
    if not pieces:
        raise ValueError("image reference has no name")
    first = pieces[0]
    has_registry = (len(pieces) > 1 and ("." in first or ":" in first
                                         or first == "localhost"))
    if has_registry:
        registry = first
        path = "/".join(pieces[1:])
    else:
        registry = (default_registry or "registry.k8s.io").strip().rstrip("/")
        path = "/".join(pieces)
    base_name = path.rsplit("/", 1)[-1]
    if not base_name:
        raise ValueError("image reference has no name")
    target = f"{registry}/{path}"
    target += f"@{digest}" if digest else f":{tag}"
    return {
        "input": raw,
        "registry": registry,
        "path": path,
        "name": base_name,
        "tag": tag,
        "digest": digest,
        "target": target,
    }


def mirror_candidates(ref, mirrors, default_registry="registry.k8s.io"):
    """Candidate mirror references for one image, in configured order."""
    info = parse_ref(ref, default_registry)
    path = info["path"]
    name = info["name"]
    tag = info["tag"]
    out = []

    def add(cand):
        cand = str(cand or "").strip()
        if cand and cand not in out:
            out.append(cand)

    for mirror in mirrors or []:
        m = str(mirror or "").strip().rstrip("/")
        if not m:
            continue
        if "{" in m:
            try:
                add(m.format(registry=info["registry"], path=path,
                             name=name, tag=tag))
            except (KeyError, IndexError, ValueError):
                continue
            continue
        # Try the full repository path first, then the flattened image name
        # used by mirrors such as registry.aliyuncs.com/google_containers.
        add(f"{m}/{path}:{tag}")
        if name != path:
            add(f"{m}/{name}:{tag}")
    return out


def _ref_host(ref):
    raw = str(ref or "").strip()
    if "/" not in raw:
        return ""
    first = raw.split("/", 1)[0]
    if first == "localhost" or "." in first or ":" in first:
        return first
    return ""


def parse_credentials(entries):
    """Parse 'registry=user:password' entries into (host, user, password) rows."""
    rows = []
    for raw in entries or []:
        item = str(raw or "").strip()
        if "=" not in item:
            continue
        host, cred = item.split("=", 1)
        host = host.strip()
        if not host or not cred:
            continue
        if ":" in cred:
            user, password = cred.split(":", 1)
        else:
            user, password = cred, ""
        rows.append((host, user, password))
    return rows


def credential_for(ref, entries):
    """Return (user, password) for the registry host of ref, or (None, None)."""
    host = _ref_host(ref)
    for chost, user, password in parse_credentials(entries):
        if host == chost or host.endswith("." + chost):
            return user, password
    return None, None


def redact_credentials(entries):
    """Show hosts and user names without passwords."""
    out = []
    for host, user, password in parse_credentials(entries):
        out.append(f"{host}={user}:***" if password else f"{host}={user}")
    return out


def ctr_pull(ref, namespace="k8s.io", credentials=None):
    cmd = f"ctr -n {shlex.quote(namespace)} images pull"
    user, password = credential_for(ref, credentials)
    if user:
        pair = f"{user}:{password}" if password else user
        cmd += f" --user {shlex.quote(pair)}"
    return f"{cmd} {shlex.quote(ref)}"


def ctr_tag(source, target, namespace="k8s.io"):
    return (f"ctr -n {shlex.quote(namespace)} images tag "
            f"{shlex.quote(source)} {shlex.quote(target)}")


def build_plan(images, mirrors, namespace="k8s.io",
               default_registry="registry.k8s.io"):
    """Build one plan entry per image with mirror candidates."""
    entries = []
    for ref in images or []:
        raw = str(ref or "").strip()
        if not raw:
            continue
        try:
            info = parse_ref(raw, default_registry)
        except ValueError as exc:
            entries.append({"input": raw, "target": raw, "error": str(exc),
                            "candidates": [], "info": {}})
            continue
        candidates = mirror_candidates(raw, mirrors, default_registry)
        entries.append({
            "input": raw,
            "target": info["target"],
            "error": None if candidates else "no mirrors configured",
            "candidates": candidates,
            "info": info,
        })
    return entries


def digest_ref(target, digest):
    """Return target@sha256:... when a digest is known."""
    if not digest:
        return target
    return str(target).split("@", 1)[0] + "@" + str(digest)


def entry_commands(entry, namespace="k8s.io", credentials=None):
    """Flat list of (action, command) pairs for one plan entry."""
    target = entry.get("target") or ""
    commands = []
    for cand in entry.get("candidates") or []:
        commands.append(("pull", ctr_pull(cand, namespace, credentials)))
        commands.append(("tag", ctr_tag(cand, target, namespace)))
    if entry.get("pin_digest") and entry.get("digest"):
        commands.append(("pin", ctr_tag(
            target, digest_ref(target, entry["digest"]), namespace)))
    return commands


def script(entries, namespace="k8s.io", mirrors=None, credentials=None):
    """Bash script that pulls each image from the first working mirror and tags it."""
    lines = ["#!/bin/bash", "set -euo pipefail", "",
             f"CTR_NS={shlex.quote(namespace)}", ""]
    if mirrors is not None:
        lines.append("# mirrors: " + ", ".join(str(m) for m in mirrors))
        lines.append("")
    lines += [
        "pull_retag() {",
        '  target="$1"; shift',
        '  for spec in "$@"; do',
        '    cand="${spec%%|*}"',
        '    user=""',
        '    case "$spec" in *"|"*) user="${spec#*|}" ;; esac',
        '    echo "Pulling $cand ..."',
        '    if [ -n "$user" ]; then',
        '      if ctr -n "$CTR_NS" images pull --user "$user" "$cand"; then',
        '        echo "Tagging $cand as $target ..."',
        '        ctr -n "$CTR_NS" images tag "$cand" "$target"',
        "        return 0",
        "      fi",
        "    elif ctr -n \"$CTR_NS\" images pull \"$cand\"; then",
        '      echo "Tagging $cand as $target ..."',
        '      ctr -n "$CTR_NS" images tag "$cand" "$target"',
        "      return 0",
        "    fi",
        '    echo "Pull failed for $cand — trying next mirror" >&2',
        "  done",
        '  echo "ERROR: could not pull $target from any configured mirror" >&2',
        "  return 1",
        "}",
        "",
    ]
    for entry in entries or []:
        if entry.get("error"):
            lines.append(f"# skipped {entry.get('input')}: {entry['error']}")
            continue
        cands = entry.get("candidates") or []
        if not cands:
            lines.append(f"# skipped {entry.get('target')}: no mirror candidates")
            continue
        args = []
        for cand in cands:
            user, password = credential_for(cand, credentials)
            if user:
                pair = f"{user}:{password}" if password else user
                args.append(f"{shlex.quote(cand)}|{shlex.quote(pair)}")
            else:
                args.append(shlex.quote(cand))
        lines.append(f"pull_retag {shlex.quote(entry['target'])} " + " ".join(args))
        if entry.get("pin_digest") and entry.get("digest"):
            lines.append(
                'ctr -n "$CTR_NS" images tag '
                f"{shlex.quote(entry['target'])} "
                f"{shlex.quote(digest_ref(entry['target'], entry['digest']))}")
    lines += ["", 'echo "=== Verify ==="',
              'ctr -n "$CTR_NS" images list']
    return "\n".join(lines) + "\n"


def ssh_script(nodes, entries, namespace="k8s.io", mirrors=None,
               credentials=None, user=None):
    """Script that runs the pull script on each listed node over SSH."""
    payload = script(entries, namespace, mirrors, credentials)
    # The payload must not contain the heredoc marker.
    marker = "CRDFORGE_REMOTE_EOF"
    while marker in payload:
        marker += "_"
    node_list = [str(n).strip() for n in (nodes or []) if str(n).strip()]
    if not node_list:
        node_list = [""]
    lines = ["#!/bin/bash", "set -u", ""]
    for node in node_list:
        target = node if not user or "@" in node else f"{user}@{node}"
        lines.append(f'echo "=== node: {target or "local"} ==="')
        if not target:
            lines.append(f"bash -s <<'{marker}'")
        else:
            lines.append(f"ssh -o BatchMode=yes -o ConnectTimeout=10 {shlex.quote(target)} 'bash -s' <<'{marker}'")
        lines.append(payload.rstrip("\n"))
        lines.append(marker)
        lines.append('echo "exit code: $?"')
        lines.append("")
    return "\n".join(lines) + "\n"


def parse_ctr_images(output):
    """Return the set of image references from 'ctr images ls -q' output."""
    refs = set()
    for raw in str(output or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("REF") or line.startswith("-"):
            continue
        ref = line.split()[0]
        if "/" in ref or ":" in ref:
            refs.add(ref)
    return refs


def parse_ctr_images_with_digests(output):
    """Parse 'ctr images ls' table output into refs and digest map."""
    refs = set()
    digests = {}
    for raw in str(output or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("REF") or line.startswith("-"):
            continue
        parts = line.split()
        if not parts:
            continue
        ref = parts[0]
        if "/" not in ref and ":" not in ref:
            continue
        refs.add(ref)
        for tok in parts[1:]:
            if tok.startswith("sha256:"):
                digests[ref] = tok
                break
    return refs, digests


def status_report(entries, present_refs, digests=None):
    """Compare plan targets with images present on the node."""
    present = set(present_refs or [])
    digests = digests or {}
    rows = []
    for entry in entries or []:
        target = entry.get("target") or entry.get("input") or ""
        rows.append({"target": target, "present": target in present,
                     "digest": digests.get(target, ""),
                     "error": entry.get("error")})
    return {"rows": rows, "present": sum(1 for r in rows if r["present"]),
            "total": len(rows)}
