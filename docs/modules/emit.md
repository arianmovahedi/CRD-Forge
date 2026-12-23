# `emit.py`

Turns the value store into YAML manifests and validates the result.

## Formatting settings

- `WRAP = 78` — default comment wrap width.
- `INDENT = 2` — default spaces per indentation level.
- `set_format(indent=2, wrap=78)` — updates both globals. Called by
  `config.load()`.
- `_pad(n)` — returns `" " * (INDENT * n)`.

## Public functions

### `wrap(s, width)`

Wraps paragraphs on whitespace. Splits paragraphs on blank lines. Returns a
list of lines; always returns at least one line.

### `emit_manifest(crd, values)` / `emit_manifest_opts(crd, values, comments)`

Builds one document. With `comments=False`, strips comment lines and repeated
blank lines, and trims leading blank lines.

### `render_docs(docs, comments)`

Renders a list of `(crd, values)` pairs. Inserts `---` between documents.
Returns `(text, warnings)`. Warnings get a `doc N:` prefix for multi-document
output.

### `emit_manifest_full(crd, values)`

Writes a header comment, the wrapped CRD description, `apiVersion`, `kind`, and
each top-level field present in `values`. Empty containers are skipped.

## Emitter internals

- `_emit_entry` — emits objects, maps, arrays, and scalars. Object headers
  print `{}` when empty. Map entries use `key:` lines. Arrays of objects call
  `_emit_map_item`; scalar arrays use `- value`.
- `_emit_obj_children` — emits schema children in schema order, then unknown
  keys.
- `_emit_unknown` and `_emit_unknown_in_item` — write extra values not present
  in the schema with a note comment.
- `_emit_map_item` — writes an array item. The first key starts after `- `;
  other keys align under it. Nested object children get extra indent.
- `_write_scalar_line` — writes multi-line strings as `|` (trailing newline) or
  `|-` block scalars; otherwise writes `head + " " + scalar(value)`.
- `_comment` — wraps descriptions and prefixes each line with the pad and `#`.

## Scalars and quoting

`scalar(v)` handles booleans, strings, ints, floats, `None`, and other values
(fallback to compact YAML).

`quote_if_needed(s)` quotes a string when it is empty, looks like a number or
boolean/null/YAML boolean word, starts with an unsafe character, has leading or
trailing spaces, contains `: `, ends with `:`, contains ` #`, contains a
newline or control character. It escapes characters for a YAML double-quoted
string.

`scalar_key(k)` quotes map keys with the same rule.

## Validation

`validate(crd, values)` returns sorted unique warnings:

- `metadata.name is required` when missing.
- Walks required fields in active objects (`_validate_dir`). A required field
  without a default must be present when its parent object has data.
- Array items check required child fields for each item.

Validation is advisory. Warnings appear in the Generate screen; saving is still
allowed.
