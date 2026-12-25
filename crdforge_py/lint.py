"""Offline YAML lint helper for Kubernetes manifests."""
from __future__ import annotations

import re

from . import validate

DEPRECATED_API = {
    "extensions/v1beta1": "use networking.k8s.io/v1, apps/v1, or policy/v1",
    "apps/v1beta1": "use apps/v1",
    "apps/v1beta2": "use apps/v1",
    "networking.k8s.io/v1beta1": "use networking.k8s.io/v1",
    "policy/v1beta1": "use policy/v1 or Pod Security Admission",
    "batch/v1beta1": "use batch/v1",
    "rbac.authorization.k8s.io/v1beta1": "use rbac.authorization.k8s.io/v1",
    "storage.k8s.io/v1beta1": "use storage.k8s.io/v1",
    "apiextensions.k8s.io/v1beta1": "use apiextensions.k8s.io/v1",
    "admissionregistration.k8s.io/v1beta1": "use admissionregistration.k8s.io/v1",
}

MAX_LINE = 140


def _line_checks(text):
    errors, warnings, notes = [], [], []
    if "\r" in text:
        warnings.append("file uses CRLF line endings — use LF")
    lines = text.splitlines()
    for i, line in enumerate(lines, 1):
        if "\t" in line:
            errors.append(f"line {i}: tab character used for indentation — use spaces")
        if line.rstrip() != line:
            warnings.append(f"line {i}: trailing whitespace")
        if len(line) > MAX_LINE:
            warnings.append(f"line {i}: line is {len(line)} characters (longer than {MAX_LINE})")
        if re.match(r"^\s*\? ", line):
            notes.append(f"line {i}: YAML complex key syntax — check this is intended")
    return errors, warnings, notes


def _deprecated_api_checks(text):
    warnings = []
    for line_no, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^\s*apiVersion:\s*['\"]?([^'\"#\s]+)", line)
        if m and m.group(1) in DEPRECATED_API:
            warnings.append(
                f"line {line_no}: apiVersion {m.group(1)} is deprecated — {DEPRECATED_API[m.group(1)]}")
    return warnings


def lint_text(text):
    """Run offline schema and YAML style checks.

    Returns {'ok', 'errors', 'warnings', 'notes', 'validation'}.
    """
    raw = str(text or "")
    style_errors, style_warnings, notes = _line_checks(raw)
    api_warnings = _deprecated_api_checks(raw)
    res = validate.check_text(raw)
    errors = list(style_errors) + list(res.get("errors") or [])
    warnings = list(style_warnings) + list(api_warnings) + list(res.get("warnings") or [])
    if not raw.strip():
        errors.append("file is empty")
    # De-duplicate while keeping order.
    def uniq(items):
        out = []
        for x in items:
            if x not in out:
                out.append(x)
        return out
    errors, warnings, notes = uniq(errors), uniq(warnings), uniq(notes)
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "notes": notes, "validation": res}


def lint_file(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    res = lint_text(text)
    res["path"] = path
    return res
