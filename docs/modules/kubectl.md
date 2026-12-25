# `kubectl.py`

Shared state machine and command assembly for the interactive CLI command
builders (`kubectl`, `cilium`, `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, and `helm`). The UI is drawn by
`render.py` and keys are sent by `app.kubectl_key`. Non-kubectl tools provide a
`ToolSpec` from `clitools.py`; a state without a spec uses kubectl defaults.

## `ToolSpec`, `ActionDef`, `FlagDef`

- `ActionDef(action, label, blurb, word, binary="")` — one action. `binary`
  overrides the tool binary per action (for example `argocd` for Argo CD
  actions and `kubectl` for Rollouts actions); an empty binary uses the spec
  binary or `kubectl`.
- `ToolSpec(key, title, binary, actions, flags_by_action, pipeline_for,
  kinds_for=None, name_required_for=None, warnings_for=None, summary="",
  blurb="", command="")` — describes a tool plugged into the shared wizard.
- `FlagDef(id, label, help, kind, equals=False, positional=False,
  default_on=False, required=False, tokens=False)` — one option. `required`
  drives warnings; `tokens` splits positional values into shell-quoted words.
- `FlagKind(ty, multiline=False, values=None)` — `toggle`, `text`, or
  `choice`. `FlagValue(ty, value)` holds `off`, `bool`, `text`, `choice`, or
  `jsonpath`.

## Actions

`ACTIONS` lists each kubectl action with id, label, blurb, and command word
(`ActionDef.binary` is empty, meaning `kubectl`):

`get`, `describe`, `logs`, `exec`, `apply`, `delete`, `edit`, `top`,
`port-forward`, `scale`, `rollout status`, `rollout restart`,
`rollout history`, `patch`, and `custom`.

`ACTION_WORD` maps id to the command words. `ACTION_BY_LABEL` maps id to the
`ActionDef`.

## Kinds

`kinds_for(action)` returns the resource kinds offered for an action:

- `get`, `describe`, `delete`, `edit`, `patch`: common kinds plus `other…`.
- `logs`, `exec`: pods.
- `top`: pods or nodes.
- `port-forward`: pods, services.
- `scale`: deployments, statefulsets, replicasets.
- `rollout *`: deployments, statefulsets, daemonsets.

`name_required(action)` says which actions require a resource name. Deleting or
getting can omit the name to list all.

## Flags

Flags are `FlagDef(id, label, help, kind, equals, positional, default_on,
required, tokens)`. Kinds are `toggle`, `text`, and `choice`; `text` can be
multi-line. `required` drives tool warnings and `tokens` splits positional
values into shell-quoted words.

Per-action lists: `GET_FLAGS`, `DESCRIBE_FLAGS`, `LOGS_FLAGS`, `EXEC_FLAGS`,
`APPLY_FLAGS`, `DELETE_FLAGS`, `EDIT_FLAGS`, `TOP_FLAGS`,
`PORT_FORWARD_FLAGS`, `SCALE_FLAGS`, `ROLLOUT_STATUS_FLAGS`,
`ROLLOUT_RESTART_FLAGS`, `ROLLOUT_HISTORY_FLAGS`, `PATCH_FLAGS`.
`flags_for(action)` selects the list.

Flag values are `FlagValue(ty, value)` where `ty` is `off`, `bool`, `text`,
`choice`, or `jsonpath`.

## Pipelines and stages

`pipeline(action)` gives the stage order:

- `custom`: action, custom, review.
- `apply`: action, flags, extra, review.
- `exec`: action, kind, name, flags, exec, review.
- others: action, kind, name, flags, extra, review.

`stage_base(stage)` maps tuple sub-stages (`flag_value`, `flag_enum`,
`jsonpath`) and `kind_other` back to their base stage for progress display.

## `KubectlState`

Fields: `stage`, `action`, `kind`, `name`, `exec_cmd`, `extra_args`,
`custom_tail`, `flag_values`, `flag_sel`, `sub_sel`, `input`, `cursor`,
`multiline`, `review_scroll`, `apply_file_hint`, `context`, `context_checked`,
`kubectl_missing`, `error`, and the optional `spec` (`ToolSpec`).

Constructors: `blank()` and `with_action(a)`.

Key methods:

- `pick_action(a)` — sets the action, initializes flag values, checks the
  current kubectl context, and moves to the next stage.
- `next_stage()` / `prev_stage()` / `enter_stage()` — stage navigation.
- `on_key(key)` — handles keys for the current stage and returns an outcome
  tuple: `("none",)`, `("copy", command)`, `("run", command)`, or
  `("menu",)`.
- `flags_key`, `edit_text`, `stage_hint` — flag editing, text input, and footer
  hints.

Text editing supports cursor movement, Backspace, Delete, Home, End, and
multi-line mode. Typing `|` in an empty field of a multi-line-capable stage
switches to multi-line input (exec command or `patch -p`).

The JSONPath helper (`jsonpath` stage) offers `JSONPATH_TEMPLATES`; `t` or
Enter inserts a template. `JSONPATH_CHEATSHEET` lists common fields.

## Command assembly

- `command_text(state)` builds the final command.
  - `binary_for(action)` resolves the binary: the action's `binary`, else the
    spec binary, else `kubectl`; `action_word(action)` returns the action words.
  - For custom actions (`"custom"` in the action's pipeline), the command is
    `<binary> <action word> <custom tail>`.
  - Otherwise: `<binary> <action words> <kind> <name>`, then positional flags,
    then flags. `-A` suppresses `-n`. Choices use `--flag=value` where
    `equals=True`. Text flags with values are quoted only when required.
    `tokens=True` splits positional values into separate quoted words.
  - Multi-line text becomes shell-quoted single-line text.
- `command_text_live(state)` builds a partial command while typing for display.
- `split_words(s)` tokenizes shell-like words.
- `flag_text_set`, `flag_plain_value`, `quote`, `escape_single` handle flag
  output and quoting.
- `warnings(state)` reports missing names, missing apply files, missing exec
  commands, and similar issues for kubectl. For a spec state it calls
  `spec.warnings_for(state)` (in `clitools.py` this reports each required flag
  as `"<label> is required — <help>"`).
- `copy_to_clipboard(text)` tries platform clipboard commands (macOS `pbcopy`,
  Linux `wl-copy`/`xclip`/`xsel`, Windows `clip`). Returns `(ok, error)`.
