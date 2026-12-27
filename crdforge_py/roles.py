"""Role-based access to menu screens, CRD sections, and CLI tools."""
from __future__ import annotations

ROLE_ORDER = ["all", "cluster_admin", "sre", "devops", "developer"]

# Section names from schema.sections() that each restricted role may open.
_DEVOPS_SECTIONS = {
    "CloudNativePG", "HashiCorp Vault", "Native Kubernetes", "Gateway API",
    "Capsule (multi-tenant Kubernetes)", "KEDA (event-driven autoscaler)",
    "cert-manager", "ArgoCD", "Argo Rollouts", "Kyverno",
    "Prometheus Operator", "Jaeger", "Velero", "Elastic (ECK)",
    "Grafana Operator", "Loki Operator", "OpenTelemetry", "Traefik", "Istio",
    "Strimzi Kafka", "External Secrets Operator", "Keycloak Operator",
    "Sealed Secrets", "Percona Operators", "Redis Operator",
    "ClickHouse Operator", "Opstree Redis Operator",
}

_DEVELOPER_SECTIONS = {
    "CloudNativePG", "Native Kubernetes", "Gateway API",
    "KEDA (event-driven autoscaler)", "cert-manager", "ArgoCD",
    "Argo Rollouts", "Prometheus Operator", "Jaeger",
    "Grafana Operator", "OpenTelemetry", "Traefik", "Istio",
    "Strimzi Kafka", "External Secrets Operator", "Keycloak Operator",
    "Sealed Secrets", "Percona Operators", "Redis Operator",
    "ClickHouse Operator", "Opstree Redis Operator",
}

_ALL_TOOLS = {
    "kubectl", "cilium", "vault", "cnpg", "argo", "longhorn", "velero",
    "ctr", "crictl", "etcdctl", "helm", "kind", "jq", "yq", "kubeadm",
}
_DEVOPS_TOOLS = {
    "kubectl", "vault", "cnpg", "argo", "velero", "helm", "kind", "jq",
    "yq", "kubeadm",
}
_DEVELOPER_TOOLS = {"kubectl", "helm", "kind", "jq", "yq"}

_ALL_ENTRIES = {
    ("area", "crds"), ("helm",), ("library",), ("import",),
    ("cluster",), ("resources",), ("events",), ("logs",), ("security",),
    ("nodes",), ("ingress",), ("storage",), ("rbac",), ("netpol",),
    ("finalizers",), ("quota",),
    ("area", "cli"), ("contexts",), ("portforwards",), ("history",),
    ("changelog",), ("imagepull",), ("stacks",), ("drift",),
    ("backups",), ("diagram",), ("plugins",), ("profiles",), ("services",),
}
_DEVOPS_ENTRIES = {
    ("area", "crds"), ("helm",), ("library",), ("import",),
    ("area", "cli"), ("contexts",), ("portforwards",), ("history",),
    ("changelog",), ("imagepull",), ("stacks",), ("drift",),
    ("backups",), ("diagram",), ("profiles",), ("services",),
}
_DEVELOPER_ENTRIES = {
    ("area", "crds"), ("helm",), ("library",), ("import",),
    ("area", "cli"), ("history",), ("stacks",), ("drift",),
}
_SRE_ENTRIES = _ALL_ENTRIES - {("rbac",), ("plugins",), ("profiles",)}

ROLES = {
    "all": {
        "label": "All",
        "description": "All screens, CRD sections, and CLI tools.",
        "groups": None,
        "entries": None,
        "sections": None,
        "tools": None,
    },
    "cluster_admin": {
        "label": "Cluster Admin",
        "description": "Full cluster and system control. All sections and tools.",
        "groups": None,
        "entries": None,
        "sections": None,
        "tools": None,
    },
    "sre": {
        "label": "SRE",
        "description": "Cluster operations, storage, monitoring, and all sections.",
        "groups": None,
        "entries": _SRE_ENTRIES,
        "sections": None,
        "tools": None,
    },
    "devops": {
        "label": "DevOps",
        "description": "Manifests, delivery, services, and platform tools.",
        "groups": {"manifests", "tools", "system"},
        "entries": _DEVOPS_ENTRIES,
        "sections": _DEVOPS_SECTIONS,
        "tools": _DEVOPS_TOOLS,
    },
    "developer": {
        "label": "Developer",
        "description": "Manifests, app sections, and basic kubectl tools.",
        "groups": {"manifests", "tools"},
        "entries": _DEVELOPER_ENTRIES,
        "sections": _DEVELOPER_SECTIONS,
        "tools": _DEVELOPER_TOOLS,
    },
}

# Root-menu shortcut key -> menu entry tuple.
SHORTCUT_ENTRIES = {
    "x": ("contexts",),
    "l": ("logs",),
    "i": ("import",),
    "h": ("history",),
    "b": ("backups",),
    "e": ("events",),
    "d": ("diagram",),
    "p": ("imagepull",),
    "k": ("security",),
    "n": ("nodes",),
    "t": ("ingress",),
    "v": ("storage",),
    "r": ("rbac",),
    "y": ("netpol",),
    "u": ("plugins",),
    "m": ("profiles",),
    "c": ("changelog",),
    "j": ("finalizers",),
    "Q": ("quota",),
    "a": ("stacks",),
    "g": ("drift",),
    "P": ("portforwards",),
    "S": ("services",),
}


def role_info(role):
    return ROLES.get(role) or ROLES["all"]


def role_label(role):
    return role_info(role)["label"]


def options():
    """Return ``[(role_key, label, description), ...]`` for the picker."""
    return [(key, ROLES[key]["label"], ROLES[key]["description"])
            for key in ROLE_ORDER]


def group_allowed(role, group):
    info = role_info(role)
    groups = info.get("groups")
    return groups is None or group in groups


def entry_allowed(role, entry):
    entry = (entry,) if isinstance(entry, str) else tuple(entry)
    info = role_info(role)
    if entry and entry[0] == "group":
        return group_allowed(role, entry[1])
    entries = info.get("entries")
    return entries is None or entry in entries


def section_allowed(role, name):
    sections = role_info(role).get("sections")
    return sections is None or name in sections


def tool_allowed(role, key):
    tools = role_info(role).get("tools")
    return tools is None or key in tools


def allowed_tools(role):
    tools = role_info(role).get("tools")
    return list(_ALL_TOOLS) if tools is None else list(tools)
