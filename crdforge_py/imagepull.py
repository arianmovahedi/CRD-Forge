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


def ctr_pull(ref, namespace="k8s.io"):
    return f"ctr -n {shlex.quote(namespace)} images pull {shlex.quote(ref)}"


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


def entry_commands(entry, namespace="k8s.io"):
    """Flat list of (action, command) pairs for one plan entry."""
    target = entry.get("target") or ""
    commands = []
    for cand in entry.get("candidates") or []:
        commands.append(("pull", ctr_pull(cand, namespace)))
        commands.append(("tag", ctr_tag(cand, target, namespace)))
    return commands


def script(entries, namespace="k8s.io", mirrors=None):
    """Bash script that pulls each image from the first working mirror and tags it."""
    lines = ["#!/bin/bash", "set -euo pipefail", "",
             f"CTR_NS={shlex.quote(namespace)}", ""]
    if mirrors is not None:
        lines.append("# mirrors: " + ", ".join(str(m) for m in mirrors))
        lines.append("")
    lines += [
        "pull_retag() {",
        '  target="$1"; shift',
        '  for cand in "$@"; do',
        '    echo "Pulling $cand ..."',
        '    if ctr -n "$CTR_NS" images pull "$cand"; then',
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
        args = " ".join(shlex.quote(c) for c in cands)
        lines.append(f"pull_retag {shlex.quote(entry['target'])} {args}")
    lines += ["", 'echo "=== Verify ==="',
              'ctr -n "$CTR_NS" images list']
    return "\n".join(lines) + "\n"
