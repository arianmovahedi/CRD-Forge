# `plan.py`

Apply plan preview helpers.

- `diff_objects(old, new)` — added, changed, and removed fields.
- `build_plan(docs, live_lookup)` — action per document: create, update, no change, or unknown.
- `plan_lines(entries)` — display lines for the TUI.
