# `services.py`

Optional service integrations. Each helper returns plain data and does not
raise when a CLI is missing.

## Git hosting

- `gitops_bundle(directory, out_dir=None, app_name=None, namespace=None, config=None)`
  copies saved manifests, writes `kustomization.yaml`, and writes an Argo CD
  `application.yaml`. It uses `argocd_repo_url`, `argocd_project`, and
  `argocd_path`. When `redact_on_export` is true it masks Secret values.
- `git_push(directory, message=None, remote="origin", branch=None)` runs
  `git add -A`, commits when there are changes, and pushes.

## Object storage

- `storage_command(path, dest, tool=None)` builds an upload command for `aws`,
  `mc`, `rclone`, `gsutil`, or `azcopy`.
- `default_storage_dest()` reads `CRDFORGE_STORAGE_DEST`, then
  `CRDFORGE_UPLOAD_DEST`, then `CRDFORGE_STORAGE_BUCKET` or `S3_BUCKET`.
- `upload_file(path, dest=None, tool=None)` runs the upload.

## Secret managers

- `secret_fetch_command(provider, ref, name=None)` builds the read command.
- `parse_secret_output(provider, text)` turns JSON or plain text into a flat
  key/value map.
- `fetch_secret(provider, ref, name=None)` runs the read command.
- `secret_manifest(name, data, namespace="", secret_type="Opaque")` renders a
  Kubernetes Secret with base64 `data`.
- `import_secret(provider, ref, name=None, namespace=None, secret_type="Opaque")`
  fetches and renders one Secret.

Providers: `vault`, `aws` (Secrets Manager), `azure` (Key Vault, use
`VAULT/SECRET`), and `onepassword` (`op`).

## Container registry

`registry_command(image, tool=None)` and `check_image(image, tool=None)` use
`skopeo inspect`, `crane digest`, or `docker manifest inspect` to confirm an
image exists and show its digest.

## Notifications

`notify(title, detail="", config=None)` POSTs JSON to `notify_webhook`.
Slack, Teams, and Discord webhook URLs accept the `text`/`content` fields.
The app calls it when apply, stack apply, Helm apply, or wait-for-ready fails.
