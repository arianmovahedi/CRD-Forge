"""Data model for a parsed CRD schema plus the registry of bundled CRDs.

Python port of src/schema/mod.rs and src/schema/parse.rs.
"""
from __future__ import annotations

import json
import os
import tarfile
from dataclasses import dataclass, field
from typing import List, Optional

import yaml


class _SchemaLoader(yaml.SafeLoader):
    """SafeLoader that accepts YAML's bare ``=`` value indicator as text."""


def _construct_value(loader, node):
    return loader.construct_scalar(node)


_SchemaLoader.add_constructor("tag:yaml.org,2002:value", _construct_value)

# ---- data model -----------------------------------------------------------


class FieldKind:
    """The type of value a directive accepts."""

    def __init__(self, ty, pattern=None, values=None, value=None, item=None,
                 item_description="", children=None):
        self.ty = ty
        self.pattern = pattern
        self.values = values
        self.value = value
        self.item = item
        self.item_description = item_description
        self.children = children

    def type_name(self):
        return {
            "str": "string",
            "int": "integer",
            "number": "number",
            "bool": "boolean",
            "quantity": "int-or-string",
            "enum": "string (enum)",
            "map": "map",
            "array": "array",
            "object": "object",
            "freeform": "object (free-form)",
        }[self.ty]

    def object_children(self):
        if self.ty == "object":
            return self.children or []
        return None

    # constructors matching FieldKind::* variants
    @staticmethod
    def Str(pattern=None):
        return FieldKind("str", pattern=pattern)

    @staticmethod
    def Integer():
        return FieldKind("int")

    @staticmethod
    def Number():
        return FieldKind("number")

    @staticmethod
    def Boolean():
        return FieldKind("bool")

    @staticmethod
    def Quantity():
        return FieldKind("quantity")

    @staticmethod
    def Enum(values):
        return FieldKind("enum", values=values)

    @staticmethod
    def Map(value):
        return FieldKind("map", value=value)

    @staticmethod
    def Array(item, item_description=""):
        return FieldKind("array", item=item, item_description=item_description)

    @staticmethod
    def Object(children):
        return FieldKind("object", children=children)

    @staticmethod
    def FreeForm():
        return FieldKind("freeform")


@dataclass
class Directive:
    name: str
    description: str
    kind: FieldKind
    default: Optional[str]
    required: bool


@dataclass
class Crd:
    key: str
    kind: str
    api_version: str
    description: str
    root: Directive
    scope: str = "Namespaced"


def _kind_for_value(value):
    if isinstance(value, dict):
        return FieldKind.Object([
            Directive(str(k), "", _kind_for_value(v), None, False)
            for k, v in value.items()
        ])
    if isinstance(value, list):
        item = _kind_for_value(value[0]) if value else FieldKind.FreeForm()
        return FieldKind.Array(item)
    if isinstance(value, bool):
        return FieldKind.Boolean()
    if isinstance(value, int):
        return FieldKind.Integer()
    if isinstance(value, float):
        return FieldKind.Number()
    if isinstance(value, str):
        return FieldKind.Str()
    return FieldKind.FreeForm()


def generic_crd(api_version, kind, values=None):
    """Build a simple schema for an unknown Kubernetes resource."""
    children = [
        Directive(str(k), "", _kind_for_value(v), None, False)
        for k, v in (values or {}).items()
    ]
    root = Directive("", "Raw Kubernetes resource (no bundled schema).",
                     FieldKind.Object(children), None, False)
    return Crd(
        key=f"generic:{api_version}:{kind}", kind=str(kind or "Resource"),
        api_version=str(api_version or "v1"),
        description="Raw Kubernetes resource (no bundled schema).", root=root)


@dataclass
class Bundled:
    key: str
    label: str
    api_version: str
    blurb: str
    file: str


_HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_HERE, "registry.json"), encoding="utf-8") as _fh:
    BUNDLED = [Bundled(**e) for e in json.load(_fh)]


# ---- registry helpers -----------------------------------------------------

_SECTION_KEYS = {
    "rollout": "Argo Rollouts",
    "analysisrun": "Argo Rollouts",
    "analysistemplate": "Argo Rollouts",
    "clusteranalysistemplate": "Argo Rollouts",
    "experiment": "Argo Rollouts",
    "rolloutplugin": "Argo Rollouts",
}


def section(api_version):
    if "cnpg" in api_version:
        return "CloudNativePG"
    if "vault" in api_version or "hashicorp" in api_version:
        return "HashiCorp Vault"
    if "argoproj" in api_version or "argocd" in api_version:
        return "ArgoCD"
    if "kyverno" in api_version or "wgpolicyk8s" in api_version:
        return "Kyverno"
    if "gateway.networking" in api_version:
        return "Gateway API"
    if "traefik.io" in api_version:
        return "Traefik"
    if "istio.io" in api_version:
        return "Istio"
    if "strimzi.io" in api_version:
        return "Strimzi Kafka"
    if "kubevirt.io" in api_version:
        return "KubeVirt"
    if "metallb.io" in api_version:
        return "MetalLB"
    if "external-secrets.io" in api_version:
        return "External Secrets Operator"
    if ("kubeadm.k8s.io" in api_version
            or "kubeproxy.config.k8s.io" in api_version
            or "kubescheduler.config.k8s.io" in api_version
            or "kubecontrollermanager.config.k8s.io" in api_version
            or "kind.x-k8s.io" in api_version):
        return "Kubeadm"
    if ("kubelet.config.k8s.io" in api_version
            or "containerd.config.k8s.io" in api_version
            or "crio.config.k8s.io" in api_version
            or "cni.config.k8s.io" in api_version
            or "nodeconfig.k8s.io" in api_version
            or "systemd.config.k8s.io" in api_version
            or "chrony.config.k8s.io" in api_version
            or "etcd.config.k8s.io" in api_version
            or "haproxy.config.k8s.io" in api_version
            or "bind9.config.k8s.io" in api_version):
        return "Node Configurations"
    if "capsule" in api_version:
        return "Capsule (multi-tenant Kubernetes)"
    if "keda" in api_version:
        return "KEDA (event-driven autoscaler)"
    if "keycloak.org" in api_version:
        return "Keycloak Operator"
    if "bitnami.com" in api_version:
        return "Sealed Secrets"
    if "pxc.percona.com" in api_version or "psmdb.percona.com" in api_version or "pgv2.percona.com" in api_version:
        return "Percona Operators"
    if "databases.spotahome.com" in api_version:
        return "Redis Operator"
    if "redis.redis.opstreelabs.in" in api_version:
        return "Opstree Redis Operator"
    if "clickhouse.altinity.com" in api_version or "clickhouse-keeper.altinity.com" in api_version or "clickhouse.com" in api_version:
        return "ClickHouse Operator"
    if "cert-manager" in api_version:
        return "cert-manager"
    if "monitoring.coreos.com" in api_version:
        return "Prometheus Operator"
    if "jaegertracing" in api_version:
        return "Jaeger"
    if "velero.io" in api_version:
        return "Velero"
    if "ceph.rook.io" in api_version or "objectbucket.io" in api_version:
        return "Rook Ceph"
    if "elastic.co" in api_version:
        return "Elastic (ECK)"
    if "grafana.integreatly" in api_version:
        return "Grafana Operator"
    if "loki.grafana" in api_version or "config.grafana.com" in api_version:
        return "Loki Operator"
    if "opentelemetry.io" in api_version:
        return "OpenTelemetry"
    if "cilium.io" in api_version:
        return "Cilium"
    if "longhorn.io" in api_version:
        return "Longhorn"
    return "Native Kubernetes"


def section_of(b):
    if b.key in _SECTION_KEYS:
        return _SECTION_KEYS[b.key]
    return section(b.api_version)


def sections():
    out = []
    for i, b in enumerate(BUNDLED):
        s = section_of(b)
        for name, items in out:
            if name == s:
                items.append(i)
                break
        else:
            out.append((s, [i]))
    return out


# ---- parsing --------------------------------------------------------------

_cache = {}


def _read_bundled(filename):
    with tarfile.open(os.path.join(_HERE, "bundled.tar.gz"), "r:gz") as tf:
        f = tf.extractfile(filename)
        return f.read().decode("utf-8")


def _str_at(v):
    return v if isinstance(v, str) else None


def _is_required(node, key):
    req = node.get("required")
    return isinstance(req, list) and any(x == key for x in req)


def _default_str(node):
    if "default" not in node:
        return None
    d = node.get("default")
    if d is None:
        return None
    if isinstance(d, bool):
        return "true" if d else "false"
    if isinstance(d, (int, float)):
        return str(d)
    if isinstance(d, str):
        return d
    return None


def _kind_of(node):
    if node.get("x-kubernetes-int-or-string") is True:
        return FieldKind.Quantity()

    enum = node.get("enum")
    if isinstance(enum, list):
        values = [v for v in enum if isinstance(v, str)]
        if values:
            return FieldKind.Enum(values)

    ty = node.get("type")
    if ty == "object":
        props = node.get("properties")
        if isinstance(props, dict) and props:
            children = [
                _directive_from_node(str(k), v, _is_required(node, k))
                for k, v in props.items()
            ]
            return FieldKind.Object(children)
        ap = node.get("additionalProperties")
        if isinstance(ap, dict):
            return FieldKind.Map(_kind_of(ap))
        return FieldKind.FreeForm()
    if ty == "array":
        items = node.get("items") or {}
        item_description = _str_at(items.get("description")) or ""
        return FieldKind.Array(_kind_of(items), item_description)
    if ty == "string":
        return FieldKind.Str(node.get("pattern") if isinstance(node.get("pattern"), str) else None)
    if ty == "integer":
        return FieldKind.Integer()
    if ty == "number":
        return FieldKind.Number()
    if ty == "boolean":
        return FieldKind.Boolean()
    return FieldKind.FreeForm()


def _directive_from_node(name, node, required):
    if not isinstance(node, dict):
        node = {}
    return Directive(
        name=name,
        description=_str_at(node.get("description")) or "",
        kind=_kind_of(node),
        default=_default_str(node),
        required=required,
    )


def _metadata_directive():
    return Directive(
        name="metadata",
        description="Standard Kubernetes object metadata.",
        kind=FieldKind.Object([
            Directive(
                name="name",
                description=(
                    "Name of the resource. Must be a lowercase alphanumeric "
                    "label ('a-z', '0-9', '-'), starting and ending with an "
                    "alphanumeric character."
                ),
                kind=FieldKind.Str(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$"),
                default=None,
                required=True,
            ),
            Directive(
                name="namespace",
                description=(
                    "Namespace the resource lives in. When omitted, the "
                    "manifest is applied in the current namespace."
                ),
                kind=FieldKind.Str(),
                default=None,
                required=False,
            ),
            Directive(
                name="labels",
                description="Key/value labels attached to the resource.",
                kind=FieldKind.Map(FieldKind.Str()),
                default=None,
                required=False,
            ),
            Directive(
                name="annotations",
                description="Key/value annotations attached to the resource.",
                kind=FieldKind.Map(FieldKind.Str()),
                default=None,
                required=False,
            ),
        ]),
        default=None,
        required=True,
    )


def parse_crd(key, source):
    doc = yaml.load(source, Loader=_SchemaLoader)
    if not isinstance(doc, dict):
        raise ValueError("CRD is not a mapping")
    spec = doc.get("spec") or {}
    group = _str_at(spec.get("group")) or ""
    versions = spec.get("versions")
    if not isinstance(versions, list):
        raise ValueError("CRD has no versions")
    version_node = next((v for v in versions if isinstance(v, dict) and v.get("storage") is True), versions[0])
    version = _str_at(version_node.get("name")) or ""
    names = spec.get("names") or {}
    kind = _str_at(names.get("kind")) or ""
    schema = version_node.get("schema") or {}
    root_schema = schema.get("openAPIV3Schema") or {}
    description = _str_at(root_schema.get("description")) or ""

    children = [_metadata_directive()]
    props = root_schema.get("properties") or {}
    spec_node = props.get("spec")
    if spec_node is not None:
        children.append(_directive_from_node("spec", spec_node, _is_required(root_schema, "spec")))
    if isinstance(props, dict):
        for name, node in props.items():
            if name in ("apiVersion", "kind", "metadata", "spec", "status"):
                continue
            children.append(_directive_from_node(str(name), node, _is_required(root_schema, name)))

    api_version = version if not group else f"{group}/{version}"
    scope = _str_at(spec.get("scope")) or "Namespaced"
    return Crd(
        key=key,
        kind=kind,
        api_version=api_version,
        description=description,
        scope=scope,
        root=Directive(
            name="",
            description=description,
            kind=FieldKind.Object(children),
            default=None,
            required=True,
        ),
    )


def load_crd(key):
    b = next((b for b in BUNDLED if b.key == key), None)
    if b is None:
        raise ValueError(f"unknown CRD: {key}")
    if key not in _cache:
        _cache[key] = parse_crd(b.key, _read_bundled(b.file))
    return _cache[key]
