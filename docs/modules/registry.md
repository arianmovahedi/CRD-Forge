# Bundled data: `registry.json` and `bundled.tar.gz`

These two files inside `crdforge_py/` supply the built-in schemas. They are
listed as package data in `pyproject.toml`, so they are installed with the
package.

## `registry.json`

A JSON list of 381 entries. Each entry has:

| Field | Meaning |
| --- | --- |
| `key` | Unique editor key, for example `cluster` or `deployment`. |
| `label` | Kubernetes kind, for example `Cluster` or `Deployment`. |
| `api_version` | API version string, for example `postgresql.cnpg.io/v1`. |
| `blurb` | One-line description shown in search and menus. |
| `file` | Name of the CRD YAML file inside `bundled.tar.gz`. |

The order in the file controls the order inside each menu section. Sections
are derived in `schema.py` from API version text, so adding an entry in a
known group puts it in the right section.

Coverage includes 34 sections: CloudNativePG, HashiCorp Vault, Native
Kubernetes, Gateway API, Capsule, KEDA, cert-manager, ArgoCD, Argo Rollouts,
Kyverno, Prometheus Operator, Jaeger, Velero, Rook Ceph, Elastic (ECK), Grafana
Operator, Loki Operator, OpenTelemetry, Cilium, Traefik, Istio, Strimzi Kafka,
KubeVirt, MetalLB, External Secrets Operator, Kubeadm, Longhorn, Node Configurations, Keycloak Operator, Sealed Secrets, Percona Operators, Redis Operator, ClickHouse Operator, and Opstree Redis Operator.

## `bundled.tar.gz`

A gzip-compressed tar archive of CRD YAML files. `schema._read_bundled` opens
it and reads one file by name on demand. `load_crd` caches the parsed `Crd`
for each key, so each file is read and parsed once per process.

A CRD file is a normal Kubernetes `CustomResourceDefinition` with
`spec.versions[].schema.openAPIV3Schema`. `schema.parse_crd` reads the storage
version (or first version) and builds the directive tree.

## Updating the data

1. Run `crdforge refresh --out <dir>` to download new CRD YAML files.
2. Check the downloaded files. KubeVirt/CDI schemas come from their generated
   CRD bundles, and Kubeadm configuration schemas are authored manually in the
   same CRD-like YAML format (`spec.group`, `spec.versions` with
   `openAPIV3Schema`, `spec.names.kind`).
3. Update `registry.json` when kinds are added, removed, or renamed.
4. Rebuild `bundled.tar.gz` so file names match the `file` fields.
5. Reinstall and test the menu and a few kinds.

There is no build script in this tree for rebuilding the archive; use any tar
tool that produces a `.tar.gz` with the CRD YAML files at the archive root.
