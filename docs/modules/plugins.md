# `plugins.py`

Local plugin loader.

- `load_plugins(directory)` — reads `.yaml`, `.yml`, `.json` action files and trusted `.py` files with an `actions()` function. Each action has `name`, `command`, optional `description`.
- Python plugins execute code: only install trusted files in `plugin_dir`.
