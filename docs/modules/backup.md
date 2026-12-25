# `backup.py`

Backup archives for manifests, Helm charts, node configuration files, and
diagrams.

## Functions

- `collect_saved_files(directory)` — list manifest and node-config files saved
  directly in a directory.
- `create_backup(backup_dir, sources=(), extra_files=None, meta=None)` — write
  `crdforge-backup-<timestamp>.tar.gz` with a `backup.json` metadata file.
  Files inside `backup_dir` are skipped.
- `list_backups(backup_dir)` — archive rows, newest first.
- `restore_backup(archive, dest_dir)` — extract into a destination folder and
  reject unsafe paths (`..` or absolute paths).

## Related

Used by the Backups screen in `app.py`. See
[`../configuration.md`](../configuration.md) for `backup_dir`.
