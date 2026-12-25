# `nodeconfig.py`

Native exports for the node configuration builders. `EXPORT_KEYS` lists the
kinds that save native text instead of YAML: containerd TOML, CRI-O TOML, CNI
JSON, kernel modules, sysctl, systemd unit, chrony, etcd YAML, and HAProxy.

## Functions

- `export_text(crd_key, values)` — return native text, or `None` when the kind
  is not a node configuration export.
- `suggested_filename(crd_key, values=None)` — default file name such as
  `containerd.toml` or `kubelet.service`.

## Related

Used by the Generate screen in `app.py`. Node config exports save directly and
do not run `kubectl apply`.
