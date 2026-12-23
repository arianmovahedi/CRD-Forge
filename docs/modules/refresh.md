# `refresh.py`

Maintainer tool that downloads CRD schemas from the network.

## Data

- `SWAGGER_URL` — Kubernetes OpenAPI swagger JSON for release 1.32.
- `FILES` — list of `(url, filename)` pairs for external CRDs (CloudNativePG,
  Vault, Gateway API, Capsule, KEDA, cert-manager, Prometheus Operator, etc.).
- `BUNDLES` — URLs that contain multiple CRDs in one YAML file (Rook).
- `NATIVE` — definitions of native Kubernetes kinds to extract from the
  swagger file (keys, kinds, API versions, definition names, blurbs).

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
- `run(out)` — creates `out`, downloads and writes all `FILES`, downloads and
  splits each `BUNDLES` entry, downloads the swagger file, and runs `extract`.
  Prints `Done. Rebuild the package to pick up the refreshed schemas.`

## Command line

Called by `crdforge refresh [--out DIR]`. The default output comes from
`refresh_dir` in config (`src/bundled`). The module also has a small
`argparse` entry for direct use in development.

## Notes

- Refresh only writes plain CRD files into the output folder. It does not
  update `registry.json` or `bundled.tar.gz`.
- It needs network access and can take time because it downloads many files.
- After refreshing, review changes, update the registry if needed, rebuild the
  archive, reinstall, and check the menu.
