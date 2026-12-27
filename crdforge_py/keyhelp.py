"""Key binding catalogue for the scrollable key help overlay.

Each screen lists its bindings as groups of ``(key, label, description)``
rows.  A row whose ``key`` is None is only a hint; rows with a key run that
key on the screen when the user presses Enter in the overlay.
"""
from __future__ import annotations

from .keys import (BACKSPACE, CTRL_C, CTRL_S, CTRL_SPACE, DELETE, DOWN, END, ENTER, ESC,
                   F1, HOME, LEFT, PAGEDOWN, PAGEUP, RIGHT, TAB, UP)

SCREEN_TITLES = {
    "menu": "Menu",
    "role": "Choose role",
    "browser": "CRD editor",
    "generate": "Generate",
    "done": "Result",
    "kubectl": "CLI builder",
    "helm": "Helm chart builder",
    "contexts": "Cluster contexts",
    "cluster": "Cluster dashboard",
    "logs": "Log reader",
    "library": "Saved manifest library",
    "resources": "Cluster resources",
    "events": "Cluster events",
    "secretview": "Secret view",
    "history": "Command history",
    "backups": "Backups",
    "diagram": "Deployment diagram",
    "imagepull": "Image puller",
    "security": "Security check",
    "nodes": "Node health",
    "ingress": "Ingress and certificates",
    "storage": "PVC and storage",
    "rbac": "RBAC visualizer",
    "helmdiff": "Helm diff and rollback",
    "applyplan": "Apply plan preview",
    "versions": "Manifest versions",
    "clusterdiff": "Cluster diff",
    "plugins": "Plugins",
    "profiles": "Config profiles",
    "netpol": "NetworkPolicy builder",
    "changelog": "Local change log",
    "finalizers": "Finalizer manager",
    "waitready": "Wait for ready",
    "stacks": "Saved stacks",
    "quota": "Namespace quotas",
    "drift": "Folder drift",
    "deleteimpact": "Delete impact",
    "portforwards": "Port-forward manager",
    "services": "Services",
    "keys": "Key bindings",
}


def screen_title(screen):
    return SCREEN_TITLES.get(screen, screen)


def _common(question=True):
    rows = [(F1, "F1", "open this key help")]
    if question:
        rows.append(("?", "?", "open this key help"))
    rows.append((CTRL_C, "Ctrl+C", "quit crdforge"))
    return [("Everywhere", rows)]


def bindings(screen, helm_mode=False, secret=False, question=True):
    """Return ``[(group, [(key, display, description), ...]), ...]``."""
    groups = _common(question)
    if screen == "role":
        groups.append(("Choose role", [
            (UP, "↑", "select previous role"),
            (DOWN, "↓", "select next role"),
            (ENTER, "Enter", "use the selected role"),
            ("1", "1-5", "quick pick a role by number"),
            ("q", "q", "quit"),
        ]))
    elif screen == "menu":
        groups.append(("Navigate", [
            (UP, "↑", "select previous entry"),
            (DOWN, "↓", "select next entry"),
            (ENTER, "Enter", "open the selected area, group, kind or action"),
            (ESC, "Esc", "go back one level; on the root page, quit"),
        ]))
        groups.append(("Actions", [
            ("/", "/", "search CRDs, tools and actions"),
            ("s", "s", "open the docs picker"),
            ("x", "x", "cluster contexts"),
            ("l", "l", "log reader"),
            ("i", "i", "import a live object"),
            ("h", "h", "command history"),
            ("b", "b", "backups"),
            ("e", "e", "cluster events"),
            ("d", "d", "deployment diagram"),
            ("p", "p", "image puller (mirrors)"),
            ("k", "k", "cluster security check"),
            ("n", "n", "node health, cordon, drain"),
            ("t", "t", "ingress and certificates"),
            ("v", "v", "PVC and storage"),
            ("r", "r", "RBAC visualizer"),
            ("y", "y", "NetworkPolicy builder"),
            ("u", "u", "plugins"),
            ("m", "m", "config profiles"),
            ("c", "c", "local change log of applies"),
            ("j", "j", "stuck finalizer manager"),
            ("Q", "Q", "namespace quota view"),
            ("a", "a", "saved stacks and bundles"),
            ("g", "g", "folder drift view"),
            ("P", "P", "port-forward manager"),
            ("S", "S", "services: Git, object storage, secrets, registry"),
            ("R", "R", "change role"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "quit"),
        ]))
    elif screen == "browser":
        new_group = "Edit" if not helm_mode else "Edit (Helm)"
        groups.append(("Navigate", [
            (UP, "↑", "move to the previous row"),
            (DOWN, "↓", "move to the next row"),
            (LEFT, "←", "collapse the current branch"),
            (RIGHT, "→", "expand or edit the selected row"),
            (ENTER, "Enter", "expand, add an item or edit the value"),
            (PAGEUP, "PgUp", "scroll documentation up"),
            (PAGEDOWN, "PgDn", "scroll documentation down"),
        ]))
        edit = [
            ("g", "g", "generate manifest" if not helm_mode else "generate the Helm chart (ask dir)"),
            ("o", "o", "stage document / add to chart"),
            ("x", "x", "clear the selected value"),
            ("d", "d", "delete the selected item"),
            ("u", "u", "undo"),
            ("U", "U", "redo"),
            ("y", "y", "copy the selected value"),
            ("Y", "Y", "copy the manifest in other formats (or with secrets masked)"),
            ("E", "E / e", "save and edit the current manifest in the external editor"),
            ("T", "T", "save and upload the manifest to object storage"),
            ("G", "G", "save and commit/push the manifest with Git"),
            ("p", "p", "paste the copied value"),
            ("i", "i", "import a live object from the cluster"),
            ("c", "c", "toggle documentation comments"),
            ("v", "v", "cycle docs / YAML render / hover / hidden"),
            ("s", "s", "open the docs picker"),
            ("/", "/", "search fields in this resource"),
            ("n", "n", "jump to the next search match"),
            (TAB, "Tab", "scroll the YAML render (when render is shown)"),
            (ESC, "Esc", "close search or render focus"),
        ]
        if secret:
            edit.extend([
                ("k", "k", "Secret helper (base64 entries)"),
                ("V", "V", "Secret decode view (data, stringData, type keys)"),
            ])
        edit.append(("S", "S", "manifest security scan"))
        edit.append(("M", "M", "deployment diagram (boxes + Mermaid)"))
        edit.extend([
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "quit"),
        ])
        groups.append((new_group, edit))
        if helm_mode:
            groups.append(("Helm", [
                ("H", "H", "edit values.yaml"),
                ("C", "C", "edit Chart.yaml"),
                ("R", "R", "edit the release info"),
                ("t", "t", "edit the raw template of this document"),
                ("[", "[", "previous Helm view"),
                ("]", "]", "next Helm view"),
                ("b", "b", "save the document back to the chart and return"),
                (ESC, "Esc", "save the document back to the chart and return"),
                ("g", "g", "write the chart to helm_dir"),
            ]))
    elif screen == "generate":
        groups.append(("Actions", [
            (ENTER, "Enter", "save the generated file"),
            ("A", "A", "apply (server dry-run first; press A again on the result to apply)"),
            ("D", "D", "diff against the cluster"),
            ("V", "V", "offline schema check against bundled CRDs"),
            ("S", "S", "manifest security scan"),
            ("P", "P", "apply plan preview"),
            ("M", "M", "deployment diagram"),
            ("Y", "Y", "copy the manifest in other formats (or with secrets masked)"),
            ("E", "E", "save and edit the file in the external editor"),
            ("T", "T", "save and upload the manifest to object storage"),
            ("G", "G", "save and commit/push the manifest with Git"),
            (ESC, "Esc", "back to the editor"),
        ]))
        groups.append(("File path", [
            (LEFT, "←", "move cursor left in the path"),
            (RIGHT, "→", "move cursor right in the path"),
            (HOME, "Home", "move to the start of the path"),
            (END, "End", "move to the end of the path"),
            (BACKSPACE, "Backspace", "delete the character before the cursor"),
            (DELETE, "Delete", "delete the character under the cursor"),
            (UP, "↑", "scroll the preview up"),
            (DOWN, "↓", "scroll the preview down"),
        ]))
    elif screen == "done":
        groups.append(("Actions", [
            ("A", "A", "apply now (after a dry-run result)"),
            ("w", "w", "wait for the applied resources to become Ready"),
            ("r", "r", "go back / reload"),
            ("g", "g", "back to the generate screen"),
            (UP, "↑", "scroll output up"),
            (DOWN, "↓", "scroll output down"),
            (PAGEUP, "PgUp", "scroll output up 10 lines"),
            (PAGEDOWN, "PgDn", "scroll output down 10 lines"),
            ("q", "q", "quit"),
            (ESC, "Esc", "quit"),
        ]))
    elif screen == "helm":
        groups.append(("Navigate", [
            (UP, "↑", "select previous entry"),
            (DOWN, "↓", "select next entry"),
            (ENTER, "Enter", "edit or open the selected entry"),
        ]))
        groups.append(("Actions", [
            ("a", "a", "pick a CRD to add to the chart"),
            (CTRL_SPACE, "Ctrl+Space", "show annotation/label or template suggestions in editors"),
            ("n", "n", "new template file"),
            ("d", "d", "delete the selected template or document"),
            ("g", "g", "write the chart to helm_dir"),
            ("A", "A", "apply the chart (server dry-run first)"),
            ("V", "V", "live values diff and revision history"),
            ("L", "L", "rendered manifest list"),
            ("U", "U", "write chart and upload its folder to object storage"),
            ("T", "T", "write chart and upload it as a tar.gz archive"),
            ("G", "G", "write chart and commit/push the folder with Git"),
            ("M", "M", "deployment diagram"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "menu"),
            (ESC, "Esc", "menu"),
        ]))
    elif screen == "contexts":
        groups.append(("Actions", [
            (UP, "↑", "select previous context"),
            (DOWN, "↓", "select next context"),
            (ENTER, "Enter", "use the selected context"),
            ("r", "r", "reload the context list"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "menu"),
            (ESC, "Esc", "menu"),
        ]))
    elif screen == "cluster":
        groups.append(("Actions", [
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "scroll up 10 lines"),
            (PAGEDOWN, "PgDn", "scroll down 10 lines"),
            ("W", "W", "toggle auto-refresh watch mode"),
            ("r", "r", "refresh the dashboard"),
            ("c", "c", "cluster contexts"),
            ("l", "l", "log reader"),
            ("e", "e", "cluster events"),
            ("R", "R", "cluster resources"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "menu"),
            (ESC, "Esc", "menu"),
        ]))
    elif screen == "logs":
        groups.append(("Pod list", [
            (UP, "↑", "select previous pod"),
            (DOWN, "↓", "select next pod"),
            (PAGEUP, "PgUp", "previous page of pods"),
            (PAGEDOWN, "PgDn", "next page of pods"),
            (ENTER, "Enter", "load logs for the selected pod"),
            ("r", "r", "reload the pod list"),
            ("f", "f", "toggle full/centered layout"),
            (ESC, "Esc", "back"),
            ("q", "q", "quit"),
        ]))
        groups.append(("Log view", [
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "scroll up 10 lines"),
            (PAGEDOWN, "PgDn", "scroll down 10 lines"),
            (ENTER, "Enter", "reload logs for this pod"),
            ("/", "/", "search the log text"),
            ("n", "n", "jump to the next search match"),
            ("N", "N", "jump to the previous search match"),
            ("c", "c", "clear the search"),
            ("r", "r", "reload logs"),
            ("b", "b", "back to the pod list"),
            (ESC, "Esc", "clear search, then back to the pod list"),
            ("q", "q", "quit"),
        ]))
    elif screen == "library":
        groups.append(("Actions", [
            (UP, "↑", "select previous file"),
            (DOWN, "↓", "select next file"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            (ENTER, "Enter", "open the file in the editor"),
            ("D", "D", "diff against the cluster"),
            ("A", "A", "apply (server dry-run first)"),
            ("d", "d", "delete the file (press d twice)"),
            ("v", "v", "saved versions of the selected manifest"),
            ("C", "C", "compare saved manifest with the live object (choose side)"),
            ("s", "s", "add the selected manifest to a saved stack"),
            ("e", "e", "open the selected manifest in the external editor"),
            ("r", "r", "reload the library"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "resources":
        groups.append(("Navigate", [
            (UP, "↑", "select previous row"),
            (DOWN, "↓", "select next row"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            ("k", "k", "previous resource kind"),
            (LEFT, "←", "previous resource kind"),
            (RIGHT, "→", "next resource kind"),
            ("n", "n", "cycle namespace"),
            ("W", "W", "toggle auto-refresh watch mode"),
            ("r", "r", "refresh the list"),
        ]))
        groups.append(("Actions", [
            (ENTER, "Enter", "logs / view for the selected resource"),
            ("l", "l", "logs / view for the selected resource"),
            (" ", "Space", "mark/unmark the current row for multi-select"),
            ("X", "X", "delete marked rows (press X twice)"),
            ("T", "T", "restart marked workloads"),
            ("L", "L", "label marked rows (or current row)"),
            ("d", "d", "delete the selected resource (press d twice)"),
            ("I", "I", "delete impact check (show what depends on the selected resource)"),
            ("R", "R", "restart the selected workload"),
            ("s", "s", "scale the selected workload"),
            ("p", "p", "port-forward the selected pod or service"),
            ("P", "P", "open the port-forward manager"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "events":
        groups.append(("Actions", [
            (UP, "↑", "select previous event"),
            (DOWN, "↓", "select next event"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            ("/", "/", "search events (type, reason, object, namespace, message)"),
            ("c", "c", "clear the event search"),
            ("n", "n", "cycle namespace"),
            ("W", "W", "toggle auto-refresh watch mode"),
            ("r", "r", "refresh events"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "secretview":
        groups.append(("Actions", [
            (UP, "↑", "select previous entry"),
            (DOWN, "↓", "select next entry"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            ("v", "v", "reveal or hide the decoded value"),
            (ENTER, "Enter", "reveal or hide the decoded value"),
            ("c", "c", "copy the decoded value"),
            ("y", "y", "copy the decoded value"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "history":
        groups.append(("Actions", [
            (UP, "↑", "select previous command"),
            (DOWN, "↓", "select next command"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            (ENTER, "Enter", "copy the selected command"),
            ("c", "c", "copy the selected command"),
            ("R", "R", "run the selected command"),
            ("x", "x", "remove the selected command"),
            ("r", "r", "reload history"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "backups":
        groups.append(("Actions", [
            (UP, "↑", "select previous backup"),
            (DOWN, "↓", "select next backup"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            ("b", "b", "create a backup of manifests, charts, node configs and diagrams"),
            ("x", "x", "restore the selected backup into a new folder"),
            ("d", "d", "delete the selected backup (press d twice)"),
            ("r", "r", "reload the backup list"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "diagram":
        groups.append(("Navigate", [
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "scroll up 10 lines"),
            (PAGEDOWN, "PgDn", "scroll down 10 lines"),
        ]))
        groups.append(("Actions", [
            ("m", "m", "switch between boxes view and Mermaid text"),
            ("p", "p", "save PNG and .mmd into diagram_dir"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "kubectl":
        groups.append(("Navigate", [
            (UP, "↑", "select previous option"),
            (DOWN, "↓", "select next option"),
            (ENTER, "Enter", "confirm the stage / copy the command on the review stage"),
        ]))
        groups.append(("Actions", [
            ("c", "c", "copy the command to the clipboard"),
            ("r", "r", "run the command"),
            ("e", "e", "edit options"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "menu"),
            (ESC, "Esc", "back one stage / menu"),
        ]))
        groups.append(("Text stages", [
            (TAB, "Tab", "save / continue"),
            (BACKSPACE, "Backspace", "delete the previous character"),
            (DELETE, "Delete", "delete the character under the cursor"),
        ]))
    elif screen == "imagepull":
        groups.append(("Images", [
            (UP, "↑", "select previous image"),
            (DOWN, "↓", "select next image"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            ("a", "a", "add an image to pull and re-tag"),
            ("d", "d", "delete the selected image (press d twice)"),
            ("m", "m", "edit the mirror registries (saved to config)"),
            ("r", "r", "reload the list and mirrors from config"),
            ("L", "L", "edit mirror login credentials"),
            ("N", "N", "edit nodes for SSH pulls"),
            ("t", "t", "pull status report for this node"),
            ("g", "g", "toggle digest pinning for pulled images"),
            ("C", "C", "copy the SSH pull script"),
            ("S", "S", "run the pull script on nodes over SSH"),
        ]))
        groups.append(("Pull", [
            ("P", "P", "pull all images from the mirrors and re-tag them"),
            ("p", "p", "pull the selected image and re-tag it"),
            ("c", "c", "copy the pull script (run it on each node)"),
            ("y", "y", "copy the commands for the selected image"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "security":
        groups.append(("Actions", [
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "page up"),
            (PAGEDOWN, "PgDn", "page down"),
            ("m", "m", "switch cluster/manifest scan"),
            ("e", "e", "export Markdown cluster report"),
            ("H", "H", "export HTML cluster report"),
            ("r", "r", "run the check again"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "nodes":
        groups.append(("Nodes", [
            (UP, "↑", "select previous node"),
            (DOWN, "↓", "select next node"),
            ("c", "c", "cordon or uncordon the selected node"),
            ("D", "D", "drain the selected node (press D twice)"),
            ("r", "r", "refresh node health"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen in ("ingress", "storage"):
        groups.append(("Actions", [
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "page up"),
            (PAGEDOWN, "PgDn", "page down"),
            ("r", "r", "refresh data"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "rbac":
        groups.append(("Actions", [
            ("i", "i", "kubectl auth can-i check (verb resource [name] [-n ns])"),
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "page up"),
            (PAGEDOWN, "PgDn", "page down"),
            ("r", "r", "refresh data"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "helmdiff":
        groups.append(("Helm diff and rollback", [
            (UP, "↑", "select previous revision"),
            (DOWN, "↓", "select next revision"),
            ("B", "B", "roll back to the selected revision (press B twice)"),
            ("r", "r", "refresh history and values diff"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "applyplan":
        groups.append(("Actions", [
            (UP, "↑", "scroll up"), (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "page up"), (PAGEDOWN, "PgDn", "page down"),
            ("r", "r", "refresh the plan"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"), (ESC, "Esc", "back"),
        ]))
    elif screen == "versions":
        groups.append(("Saved versions", [
            (UP, "↑", "select previous version"), (DOWN, "↓", "select next version"),
            (ENTER, "Enter", "restore the selected version"),
            ("d", "d", "delete the selected version (press d twice)"),
            ("r", "r", "reload versions"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"), (ESC, "Esc", "back"),
        ]))
    elif screen == "clusterdiff":
        groups.append(("Cluster diff", [
            (UP, "↑", "scroll up"), (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "page up"), (PAGEDOWN, "PgDn", "page down"),
            ("a", "a", "apply the saved manifest to the cluster"),
            ("i", "i", "import the live object(s) into the local file"),
            ("r", "r", "refresh the diff"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"), (ESC, "Esc", "back"),
        ]))
    elif screen == "plugins":
        groups.append(("Plugins", [
            (UP, "↑", "select previous action"), (DOWN, "↓", "select next action"),
            (ENTER, "Enter", "run or copy the selected action"),
            ("r", "r", "reload plugins"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"), (ESC, "Esc", "back"),
        ]))
    elif screen == "profiles":
        groups.append(("Profiles", [
            (UP, "↑", "select previous profile"), (DOWN, "↓", "select next profile"),
            (ENTER, "Enter", "load the selected profile"),
            ("s", "s", "save the current config as a profile"),
            ("d", "d", "delete the selected profile (press d twice)"),
            ("r", "r", "reload profiles"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"), (ESC, "Esc", "back"),
        ]))
    elif screen == "netpol":
        groups.append(("NetworkPolicy builder", [
            (UP, "↑", "select previous field"), (DOWN, "↓", "select next field"),
            (ENTER, "Enter", "edit the selected field"),
            ("c", "c", "copy the NetworkPolicy YAML"),
            ("w", "w", "save the NetworkPolicy YAML to save_dir"),
            ("g", "g", "save the NetworkPolicy YAML to save_dir"),
            ("r", "r", "reset the form"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"), (ESC, "Esc", "back"),
        ]))
    elif screen == "changelog":
        groups.append(("Local change log", [
            (UP, "↑", "select previous entry"),
            (DOWN, "↓", "select next entry"),
            (PAGEUP, "PgUp", "jump up 10 entries"),
            (PAGEDOWN, "PgDn", "jump down 10 entries"),
            (ENTER, "Enter", "expand or collapse the selected entry"),
            ("v", "v", "expand or collapse the selected entry"),
            ("d", "d", "delete the selected entry (press d twice)"),
            ("x", "x", "clear the whole log (press x twice)"),
            ("r", "r", "reload the log"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "finalizers":
        groups.append(("Finalizer manager", [
            (UP, "↑", "select previous object"),
            (DOWN, "↓", "select next object"),
            ("d", "d", "remove all finalizers from the selected object (press d twice)"),
            ("k", "k", "change the resource kind"),
            ("r", "r", "refresh the list"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "waitready":
        groups.append(("Wait for ready", [
            ("r", "r", "check the Ready state once"),
            ("w", "w", "poll until all resources are Ready or the timeout ends"),
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "page up"),
            (PAGEDOWN, "PgDn", "page down"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "stacks":
        groups.append(("Saved stacks", [
            (UP, "↑", "select previous stack"),
            (DOWN, "↓", "select next stack"),
            (ENTER, "Enter", "expand or collapse the stack"),
            ("a", "a", "apply the stack manifests in saved order"),
            ("s", "s", "add a manifest path to the selected stack"),
            ("n", "n", "create a new stack"),
            ("x", "x", "remove the last manifest from the stack (press x twice)"),
            ("d", "d", "delete the selected stack (press d twice)"),
            ("r", "r", "reload the stacks"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "quota":
        groups.append(("Namespace quotas", [
            (UP, "↑", "select previous quota"),
            (DOWN, "↓", "select next quota"),
            ("n", "n", "cycle namespace filter"),
            ("W", "W", "toggle auto-refresh watch mode"),
            ("r", "r", "refresh quotas"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "drift":
        groups.append(("Folder drift", [
            (UP, "↑", "select previous manifest"),
            (DOWN, "↓", "select next manifest"),
            (ENTER, "Enter", "view the diff for the selected manifest"),
            ("v", "v", "view the diff for the selected manifest"),
            ("r", "r", "rescan the folder"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "deleteimpact":
        groups.append(("Delete impact", [
            (UP, "↑", "scroll up"),
            (DOWN, "↓", "scroll down"),
            (PAGEUP, "PgUp", "scroll up 10 lines"),
            (PAGEDOWN, "PgDn", "scroll down 10 lines"),
            ("r", "r", "run the impact check again"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back to the resource list"),
            (ESC, "Esc", "back to the resource list"),
        ]))
    elif screen == "portforwards":
        groups.append(("Port-forward manager", [
            (UP, "↑", "select previous port-forward"),
            (DOWN, "↓", "select next port-forward"),
            ("d", "d", "stop the selected port-forward"),
            ("x", "x", "stop the selected port-forward"),
            ("c", "c", "copy the kubectl port-forward command"),
            ("C", "C", "clear stopped entries from the list"),
            ("r", "r", "reload the list"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "services":
        groups.append(("Services", [
            (UP, "↑", "select previous service"),
            (DOWN, "↓", "select next service"),
            ("g", "g", "write a GitOps bundle (manifests, kustomization, Argo CD Application)"),
            ("u", "u", "upload a file to object storage"),
            ("o", "o", "upload a folder recursively to object storage"),
            ("t", "t", "upload a folder as a tar.gz archive"),
            ("v", "v", "commit and push the folder with Git"),
            ("i", "i", "import a Secret from a secret manager"),
            ("c", "c", "check an image in its registry"),
            ("r", "r", "refresh service status"),
            ("f", "f", "toggle full/centered layout"),
            ("q", "q", "back"),
            (ESC, "Esc", "back"),
        ]))
    elif screen == "keys":
        groups.append(("Key help", [
            (UP, "↑", "select previous binding"),
            (DOWN, "↓", "select next binding"),
            (PAGEUP, "PgUp", "previous page"),
            (PAGEDOWN, "PgDn", "next page"),
            (HOME, "Home", "first binding"),
            (END, "End", "last binding"),
            (ENTER, "Enter", "run the selected binding"),
            (ESC, "Esc", "close key help"),
            ("q", "q", "close key help"),
            ("?", "?", "close key help"),
        ]))
    return groups


def flatten(screen, helm_mode=False, secret=False, question=True):
    """Return flat rows: ``{"header": str}`` or ``{"key", "display", "desc"}``."""
    rows = []
    for group, items in bindings(screen, helm_mode, secret, question):
        rows.append({"header": group})
        for key, display, desc in items:
            rows.append({"key": key, "display": display, "desc": desc})
    return rows
