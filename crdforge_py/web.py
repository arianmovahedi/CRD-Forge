"""Local documentation web server for `crdforge doc --web`.

Serves the interactive docs page and a small JSON API backed by the real
bundled schemas, the YAML emitter, and the Helm template renderer.
"""
from __future__ import annotations

import os
import threading
import webbrowser

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from . import docdata, emit, helm, schema
from . import config as config_mod

_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
_EMIT_LOCK = threading.Lock()


def _kind_json(k, depth=0):
    out = {
        "ty": k.ty,
        "type_name": k.type_name(),
        "pattern": k.pattern,
        "values": k.values,
    }
    if k.ty == "array" and k.item is not None:
        out["item"] = _kind_json(k.item, depth + 1)
        out["item_description"] = k.item_description or ""
    if k.ty == "map" and getattr(k, "value", None) is not None:
        out["item"] = _kind_json(k.value, depth + 1)
    if k.ty == "object" and k.children:
        out["children"] = [_dir_json(c, depth + 1) for c in k.children]
    return out


def _dir_json(d, depth=0):
    desc = d.description or ""
    if len(desc) > 600:
        desc = desc[:597] + "…"
    return {
        "name": d.name,
        "description": desc,
        "kind": _kind_json(d.kind, depth),
        "default": d.default,
        "required": bool(d.required),
    }


def _bundle_json(b):
    return {
        "key": b.key,
        "label": b.label,
        "api_version": b.api_version,
        "blurb": b.blurb,
        "section": schema.section_of(b),
    }


app = FastAPI(title="crdforge docs", docs_url=None, redoc_url=None)


@app.get("/")
def index():
    return FileResponse(os.path.join(_WEB_DIR, "index.html"),
                        media_type="text/html; charset=utf-8")


@app.get("/app.css")
def app_css():
    return FileResponse(os.path.join(_WEB_DIR, "app.css"),
                        media_type="text/css; charset=utf-8")


@app.get("/app.js")
def app_js():
    return FileResponse(os.path.join(_WEB_DIR, "app.js"),
                        media_type="application/javascript; charset=utf-8")


@app.get("/api/pages")
def api_pages():
    return JSONResponse({
        "categories": docdata.CATEGORIES,
        "pages": docdata.PAGES,
        "defaultConfig": dict(config_mod.DEFAULTS),
        "configDocs": {k: {"type": v[0], "min": v[1], "max": v[2],
                           "description": v[3]}
                       for k, v in config_mod.DOCS.items()},
        "configPath": config_mod.config_path(),
    })


@app.get("/api/config")
def api_config():
    cfg = config_mod.load_safe()
    return JSONResponse({
        "path": config_mod.config_path(),
        "config": cfg,
        "toml": config_mod.dump(cfg),
    })


@app.get("/api/kinds")
def api_kinds(q: str = ""):
    needle = q.strip().lower()
    out = []
    for b in schema.BUNDLED:
        if needle:
            hay = " ".join((b.key, b.label, b.api_version, b.blurb,
                            schema.section_of(b))).lower()
            if needle not in hay:
                continue
        out.append(_bundle_json(b))
        if len(out) >= 80:
            break
    sections = []
    for s in docdata_sections():
        sections.append(s)
    return JSONResponse({"kinds": out, "total": len(schema.BUNDLED),
                         "sections": sections})


def docdata_sections():
    return [name for name, _items in schema.sections()]


@app.get("/api/schema/{key}")
def api_schema(key: str):
    known = {b.key: b for b in schema.BUNDLED}
    if key not in known:
        return JSONResponse({"error": "unknown kind"}, status_code=404)
    try:
        crd = schema.load_crd(key)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return JSONResponse({
        "key": key,
        "kind": crd.kind,
        "api_version": crd.api_version,
        "description": crd.description,
        "root": {"name": "", "kind": _kind_json(crd.root.kind)},
    })


class EmitBody(BaseModel):
    key: str
    values: dict = {}
    comments: bool = True
    indent: int = 2
    wrap: int = 78


@app.post("/api/emit")
def api_emit(body: EmitBody):
    try:
        crd = schema.load_crd(body.key)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    indent = min(max(int(body.indent), 1), 16)
    wrap = min(max(int(body.wrap), 20), 500)
    with _EMIT_LOCK:
        old_i, old_w = emit.INDENT, emit.WRAP
        emit.set_format(indent=indent, wrap=wrap)
        try:
            text, warns = emit.render_docs([(crd, body.values)], body.comments)
        finally:
            emit.set_format(indent=old_i, wrap=old_w)
    return JSONResponse({"yaml": text, "warnings": warns})


class RenderBody(BaseModel):
    template: str = ""
    values: str = ""
    release: dict = {}
    chart: str = ""
    tpl_files: dict = {}


@app.post("/api/render-template")
def api_render_template(body: RenderBody):
    try:
        text = helm.expand_helm(body.template, body.values, body.release,
                                body.chart or None, body.tpl_files or None)
    except Exception as e:
        return JSONResponse({"error": str(e), "output": ""}, status_code=200)
    return JSONResponse({"output": text})


class PathBody(BaseModel):
    save_dir: str = "."
    name: str = "db"


@app.post("/api/path")
def api_path(body: PathBody):
    return JSONResponse({"path": emit_path(body.save_dir, body.name)})


def emit_path(save_dir, name):
    base = (save_dir or ".").strip() or "."
    fn = f"{name or 'KIND'}.yaml"
    if base in (".", ""):
        return os.path.normpath(fn)
    return os.path.normpath(os.path.join(base, fn))


def run(port=8999, open_browser=True, host="127.0.0.1"):
    """Start the docs web server with uvicorn."""
    import uvicorn
    shown = "localhost" if host in ("0.0.0.0", "::") else host
    url = f"http://{shown}:{port}/"
    print(f"crdforge docs: {url}", flush=True)
    print("press Ctrl+C to stop", flush=True)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=int(port), log_level="warning")
