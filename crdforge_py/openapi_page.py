"""Small offline OpenAPI overview page for the web and admin APIs."""
from __future__ import annotations

import html
import json


def openapi_html(fastapi_app, title="crdforge API", login_url="/login"):
    schema = {}
    try:
        schema = fastapi_app.openapi() or {}
    except Exception:
        schema = {}
    paths = schema.get("paths") or {}
    parts = [
        "<!doctype html><meta charset=\"utf-8\">",
        f"<title>{html.escape(title)}</title>",
        "<style>body{background:#080b10;color:#c8e6ff;font:13px/1.5 monospace;"
        "padding:20px}a{color:#7fd6ff}table{border-collapse:collapse;width:100%}"
        "th,td{border:1px solid #17324a;padding:5px 8px;text-align:left;"
        "vertical-align:top}th{color:#7fd6ff;background:#0d1824}"
        "code{color:#5fe3a1}.bar{color:#667;margin-bottom:14px}</style>",
        f"<h1>{html.escape(title)}</h1>",
        "<div class=\"bar\">OpenAPI page · "
        "<a href=\"/openapi.json\">/openapi.json</a> · "
        f"<a href=\"{html.escape(login_url)}\">login</a></div>",
        "<p>Use an API token as <code>Authorization: Bearer crdforge-api-...</code> "
        "or <code>X-API-Key</code>. Admin endpoints need the admin scope or the "
        "root token.</p>",
        "<table><tr><th>method</th><th>path</th><th>summary</th>"
        "<th>operation ID</th></tr>",
    ]
    for path in sorted(paths):
        methods = paths.get(path) or {}
        for method in sorted(methods):
            info = methods.get(method) or {}
            parts.append(
                "<tr><td><code>{}</code></td><td><code>{}</code></td>"
                "<td>{}</td><td>{}</td></tr>".format(
                    html.escape(str(method).upper()),
                    html.escape(str(path)),
                    html.escape(str(info.get("summary") or "")),
                    html.escape(str(info.get("operationId") or ""))))
    parts.append("</table>")
    parts.append(
        "<h2>Schema</h2><pre>" +
        html.escape(json.dumps(schema.get("components", {}).get("schemas", {}),
                               indent=2)[:12000]) + "</pre>")
    return "\n".join(parts)
