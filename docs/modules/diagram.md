# `diagram.py`

Deployment view for one or more documents: a boxes model, Mermaid flowchart
text, ASCII boxes for the TUI, and a pure-Python PNG writer (standard library
only).

## Functions

- `build_model(docs, context="")` — group resources by namespace and link
  Services to matching workloads, Ingresses to Services, and workloads to
  ConfigMaps/Secrets they use.
- `mermaid_text(model)` — coloured Mermaid `flowchart LR` text: init theme and
  themeCSS, `classDef` colors, rounded/stadium/hexagon/cylinder shapes, nested
  Network / Workloads / Config & Secrets sections in each namespace subgraph,
  styled links, and animated dashed arrows.
- `boxes_text(model, width=64)` — ASCII boxes for the TUI screen.
- `render_png(model, path, context="")` — draw and write a PNG file.
- `save_diagram(model, directory, context="", prefix="deploy")` — save
  `<prefix>-<timestamp>.png` and `.mmd` and return both paths.

## Related

Opened with `M` in the browser, Generate, or Helm screen, or `d` on the root
menu. `diagram_dir` sets the output folder. See
[`../features.md`](../features.md).
