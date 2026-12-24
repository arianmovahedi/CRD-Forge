# `docpages.py`

Contains the documentation content for `crdforge doc` and `crdforge doc --web`.

## Structure

`RAW_PAGES` is a list of tuples in this order:

```text
(id, category, title, summary, body, demo, widget)
```

`docdata.page` turns each tuple into a page dictionary. `docdata.PAGES` and
`docdata.CATEGORIES` are built from this list. Both the terminal browser and
the web server read that list, so one entry updates both.

## Categories

| Category | Pages |
| --- | --- |
| Start here | Overview, Installation, Docker, TUI tour, first manifest workflow, Kubeadm configurations |
| CLI commands | `crdforge`, `edit`, `refresh`, `helm init`, `config`, `config edit`, `doc`, `doc --web`, help/version |
| TUI screens | Menu (CRDs/Helm/CLI Tools levels), Browser, Generate, Done, CLI builder, Helm |
| Browser keys | Movement, Enter/edit, search/next, unset, delete, queue, docs picker, comments, views, layout, generate, quit |
| Editors | Text editor, enum/boolean picker, list/map editor, CEL snippets |
| Kubectl builder | Wizard steps, keys and review, output formats and JSONPath |
| CLI Tools | Shared CLI builder overview, cilium, vault, cnpg, Argo CD/Rollouts builders |
| Helm builder | Overview, raw template (`t`), files (`H`/`C`/`R`), view cycle (`[`/`]`), add/create/delete, write chart (`g`), autocomplete, auto-close blocks, live render |
| Configuration | Overview and one page per config key: `indent`, `save_dir`, `helm_dir`, `comments`, `wrap`, `refresh_dir`, `web_port` |
| Modify crdforge | Architecture, module map, schemas/registry, emitter, Helm engine, screens/keys/render, adding docs pages, running the tests, develop/test/package |

Every page has Markdown content, an animated demo, and optionally an
interactive widget. The terminal docs use the body and the last demo frame.
The web page renders all frames, the body, and mounts the widget.

## Writing a page

```python
(
    "cmd-example", "CLI commands", "crdforge example",
    "Short summary.",
    """
    ## Usage

    ```sh
    crdforge example
    ```

    ## Notes

    - One idea per bullet.
    """,
    demo("Running it", [("$ ", ["$ crdforge example", "done"])]),
    None,
)
```

Rules:

- `id` must be unique (asserted by tests; also used as the URL hash).
- Keep body Markdown to the supported subset: headings, paragraphs, bullets,
  fenced code, tables, inline code, bold, links, and `>` notes.
- Demo lines should stay under about 66 characters so they fit the terminal
  pane and the web terminal window.
- Use widget helpers from `docdata.py` (`tui`, `config_widget`,
  `kubectl_widget`, `helm_widget`, `search_widget`).

## Related

- `docdata.py` defines the helpers and renderers.
- `web/app.js` renders the Markdown and widgets on the web page.
- `docs/modules/docdata.md` and `docs/modules/web.md` describe the consumers.
