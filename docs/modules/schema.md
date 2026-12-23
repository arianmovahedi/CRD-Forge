# `schema.py`

Data model for CRD schemas, the bundled registry, and the schema parser.

## Data model

### `FieldKind`

Represents the value type of a directive. `ty` is one of:

| `ty` | Meaning |
| --- | --- |
| `str` | String, optional regex `pattern`. |
| `int` | Integer. |
| `number` | Floating-point number. |
| `bool` | Boolean. |
| `quantity` | Integer or quantity string (`x-kubernetes-int-or-string`). |
| `enum` | One of `values`. |
| `map` | Dictionary with `value` kind for map values. |
| `array` | List with `item` kind and `item_description`. |
| `object` | Object with `children` directives. |
| `freeform` | Object without known properties. |

Constructor helpers: `Str`, `Integer`, `Number`, `Boolean`, `Quantity`, `Enum`,
`Map`, `Array`, `Object`, `FreeForm`. `type_name()` returns a display name.
`object_children()` returns children for objects or `None`.

### `Directive`

A named schema node: `name`, `description`, `kind`, `default`, `required`.

### `Crd`

A parsed CRD: `key`, `kind`, `api_version`, `description`, `root` (a
`Directive` whose children are the root fields).

### `Bundled`

One registry entry: `key`, `label`, `api_version`, `blurb`, `file`.

## Registry

At import time, `registry.json` is read from the package folder into the
`BUNDLED` list. The file holds 216 entries.

Section helpers:

- `section(api_version)` maps API version text to a section name (for example
  `cnpg` to `CloudNativePG`). Unknown versions go to `Native Kubernetes`.
- `_SECTION_KEYS` overrides section names for Argo Rollouts kinds, because
  their API version also contains `argoproj`.
- `section_of(entry)` and `sections()` return ordered groups of indices for the
  menu.

## Parsing

`load_crd(key)`:

1. Finds the registry entry by key or raises `ValueError`.
2. Reads the CRD YAML from `bundled.tar.gz` (cached per key).
3. Calls `parse_crd`.

`parse_crd(key, source)`:

- Parses YAML. Reads `spec.group`, `spec.names.kind`, and the storage version
  (or first version).
- Reads the root schema description.
- Always creates a `metadata` object directive with `name` (string, required,
  pattern), `namespace`, `labels` (map of strings), and `annotations`.
- Adds `spec` if present, then other root properties except `apiVersion`,
  `kind`, `metadata`, `spec`, and `status`.
- Builds `api_version` as `group/version` or just `version` when no group.

`_kind_of(node)` chooses the field kind:

1. `x-kubernetes-int-or-string: true` → quantity.
2. Non-empty string `enum` list → enum.
3. `type: object` → object children from `properties`, a `map` from
   `additionalProperties`, or free-form.
4. `type: array` → array with item kind and item description.
5. `string`, `integer`, `number`, `boolean`.
6. Anything else → free-form.

`_directive_from_node` reads `description` and `default`. Defaults become
strings for booleans and numbers. Required fields come from the parent's
`required` list.

## Notes

- The parser reads only the first/storage version schema. Other versions in a
  multi-version CRD are ignored.
- `load_crd` returns cached `Crd` objects. The TUI does not mutate schema
  objects, so sharing the cache is safe.
- Missing fields in a schema are free-form, so the editor still accepts them.
