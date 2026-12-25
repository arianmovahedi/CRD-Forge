# `imagepull.py`

Image puller helpers. Builds mirror candidates for blocked source registries,
then produces `ctr` pull and re-tag commands so images keep their original
names.

## Functions

- `parse_ref(ref, default_registry="registry.k8s.io")` — split an image
  reference into registry, path, name, tag, digest, and target. Short names
  get the source registry. Raises `ValueError` on empty or invalid input.
- `mirror_candidates(ref, mirrors, default_registry=...)` — ordered mirror
  references. For each mirror it tries `<mirror>/<full path>:<tag>`, then the
  flattened `<mirror>/<name>:<tag>` when the path has a slash. Mirrors with
  `{registry}`, `{path}`, `{name}`, or `{tag}` placeholders are formatted
  directly.
- `ctr_pull(ref, namespace="k8s.io")` — `ctr -n <ns> images pull <ref>`.
- `ctr_tag(source, target, namespace="k8s.io")` — `ctr -n <ns> images tag`.
- `build_plan(images, mirrors, namespace="k8s.io", default_registry=...)` —
  one entry per image with `input`, `target`, `candidates`, and `error`.
- `entry_commands(entry, namespace="k8s.io")` — flat `(action, command)` pairs.
- `parse_credentials(entries)`, `credential_for(ref, entries)`, and
  `redact_credentials(entries)` — handle `registry=user:password` logins.
- `parse_ctr_images(output)` and `status_report(entries, present)` — check
  which targets are present via `ctr images ls -q`.
- `ssh_script(nodes, entries, ...)` — runs the pull script on nodes via SSH.
- `script(entries, namespace="k8s.io", mirrors=None, credentials=None)` — Bash script with a
  `pull_retag` helper that tries each mirror and tags the first working pull
  back to the original reference.

## Configuration

- `image_mirrors` — ordered mirror list, default
  `["registry.aliyuncs.com/google_containers"]`.
- `image_pull_images` — image list, defaults to the kubeadm v1.32.13 images
  plus `registry.k8s.io/metrics-server/metrics-server:v0.7.2`.
- `image_namespace` — containerd namespace, default `k8s.io`.
- `image_source_registry` — default source registry, default `registry.k8s.io`.

## TUI

Root menu shortcut `p`, or **Tools → Image puller**. Keys: `a` add image,
`d` delete (press twice), `m` edit mirrors, `L` credentials, `N` SSH nodes,
`t` pull status, `c`/`C` copy local/SSH script, `y` copy selected commands,
`p`/`P` run selected/all locally, `S` run over SSH, `r` reload config. Adding, deleting, and
mirror edits are saved to `config.toml` with `config.set_values`.
