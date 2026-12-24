# `refresh.py`

Maintainer tool that downloads CRD schemas from the network.

## Data

- `SWAGGER_URL` — Kubernetes OpenAPI swagger JSON for release 1.32.
- `FILES` — 201 unique `(url, filename)` pairs for external CRDs
  (CloudNativePG, Vault, Gateway API, Capsule, KEDA, cert-manager, Prometheus
  Operator, Cilium, Strimzi Kafka, MetalLB, External Secrets Operator, Loki
  config, OpenTelemetry, and gaps in existing sources).
- `BUNDLES` — multi-CRD YAML URLs: Rook Ceph, Traefik
  (`kubernetes-crd-definition-v1.yml`), and Istio (`crd-all.gen.yaml`).
- `NATIVE` — definitions of native Kubernetes kinds to extract from the
  swagger file (keys, kinds, API versions, definition names, blurbs).

KubeVirt/CDI and Kubeadm schemas are not downloaded: KubeVirt/CDI files come
from their generated CRD bundles, and Kubeadm configuration schemas are
authored manually in the same CRD-like YAML format.

## Functions

- `_fetch(url)` — downloads a URL with `urllib.request` and prints it.
- `split_bundle(text, out)` — splits a multi-document YAML file on `---`.
  Keeps only `CustomResourceDefinition` docs, derives the file name from
  `metadata.name` (`<group>_<plural>.yaml`), writes one file per CRD, and
  returns the count.
- `bundled_filename(key)` — returns `native_<key>.yaml`.
- `_inline(v, defs, stack)` — expands `$ref` references recursively and cuts
  reference cycles by returning `{}`.
- `extract(swagger, out)` — reads swagger `definitions`, expands each native
  definition, keeps root `properties` except `apiVersion`, `kind`, `metadata`,
  and `status`, and writes a minimal `CustomResourceDefinition` YAML per kind.
- `run(out)` — creates `out`, downloads and writes all `FILES` (201 files),
  downloads and splits each of the 3 `BUNDLES` entries, downloads the swagger
  file, and runs `extract`. Prints `Done. Rebuild the package to pick up the
  refreshed schemas.`

## Command line

Called by `crdforge refresh [--out DIR]`. The default output comes from
`refresh_dir` in config (`src/bundled`). The module also has a small
`argparse` entry for direct use in development.

## Notes

- Refresh only writes plain CRD files into the output folder. It does not
  update `registry.json` or `bundled.tar.gz`, and it does not produce the
  KubeVirt/CDI or manual Kubeadm files, so a refreshed output folder needs
  those added separately before it matches the packaged 356-schema archive.
- It needs network access and can take time because it downloads many files.
- After refreshing, review changes, update the registry if needed, rebuild the
  archive, reinstall, and check the menu.
