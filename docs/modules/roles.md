# `roles.py`

Defines the five roles and checks access to screens, CRD sections, and CLI
tools.

- `ROLE_ORDER` — `all`, `cluster_admin`, `sre`, `devops`, `developer`.
- `ROLES` — label, description, allowed groups, entries, sections, and tools.
- `SHORTCUT_ENTRIES` — maps root-menu shortcut keys to menu entries.
- `entry_allowed(role, entry)`, `section_allowed(role, name)`,
  `tool_allowed(role, key)`, `group_allowed(role, group)`.

The app uses these helpers in `menu_entries`, shortcut handling, and the web
kinds/schema/emit API. `all` and `cluster_admin` can access everything. SRE
hides RBAC, plugins, and profiles. DevOps and Developer get smaller sets of
screens, CRD sections, and CLI tools.
