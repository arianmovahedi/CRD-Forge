"""Command-line entry point (Click): crdforge [edit FILE]."""
from __future__ import annotations

import click

from . import tui, refresh as refresh_mod
from . import helm as helmmod
from . import config as config_mod
from . import doc as docmod


@click.group(invoke_without_command=True)
@click.version_option("0.1.0", prog_name="crdforge", message="%(prog)s %(version)s")
@click.pass_context
def cli(ctx):
    """Interactive TUI that builds Kubernetes custom-resource manifests
    from CRD schemas."""
    config_mod.load_safe()
    if ctx.invoked_subcommand is None:
        tui.run()


@cli.command()
@click.argument("file", nargs=-1, type=click.Path(path_type=str))
def edit(file):
    """Edit an existing manifest or Helm chart in the TUI.

    Use 'crdforge edit FILE' for a manifest, or
    'crdforge edit chart DIR' for a Helm chart directory.
    """
    if len(file) == 2 and file[0] == "chart":
        tui.run_with_chart(file[1])
    elif len(file) == 1:
        tui.run_with_file(file[0])
    else:
        raise click.UsageError("usage: crdforge edit FILE | crdforge edit chart CHART_DIR")


@cli.command()
@click.option("--out", default=None,
              help="Target directory for the CRD YAML files (default: refresh_dir from config)")
def refresh(out):
    """Re-download the bundled CRD schemas into a directory."""
    if out is None:
        out = config_mod.load_safe()["refresh_dir"]
    refresh_mod.run(out)


@cli.command()
@click.argument("files", nargs=-1, required=True, type=click.Path(path_type=str))
@click.option("--strict", is_flag=True, default=False,
              help="Exit with an error when warnings are found too")
def lint(files, strict):
    """Lint YAML manifests offline (schema and style checks)."""
    import os
    from . import lint as lintmod
    bad = False
    for path in files:
        if not os.path.exists(path):
            click.echo(f"{path}: file not found", err=True)
            bad = True
            continue
        try:
            res = lintmod.lint_file(path)
        except OSError as exc:
            click.echo(f"{path}: {exc}", err=True)
            bad = True
            continue
        mark = "OK" if res["ok"] else "ERROR"
        click.echo(f"{path}: {mark} — {len(res['errors'])} error(s), {len(res['warnings'])} warning(s)")
        for msg in res["errors"]:
            click.echo(f"  error: {msg}")
        for msg in res["warnings"]:
            click.echo(f"  warning: {msg}")
        for msg in res["notes"]:
            click.echo(f"  note: {msg}")
        if res["errors"] or (strict and res["warnings"]):
            bad = True
    if bad:
        raise SystemExit(1)


@cli.group()
def helm():
    """Helm chart helpers."""
    pass


@helm.command("render")
@click.argument("chart_dir", type=click.Path(path_type=str))
@click.option("--release", default="release", show_default=True, help="Release name")
@click.option("--namespace", default="default", show_default=True, help="Namespace")
@click.option("--values", "values_path", default=None, type=click.Path(path_type=str),
              help="Extra values YAML file")
@click.option("--context", default=None, help="kubeconfig context")
def helm_render(chart_dir, release, namespace, values_path, context):
    """Render a downloaded Helm chart and print the manifest list."""
    res = helmmod.render_chart(chart_dir, release, namespace,
                               values_path=values_path, context=context)
    if not res["ok"]:
        raise click.ClickException(res["error"] or "helm template failed")
    click.echo(f"rendered {len(res['items'])} manifest(s) from {chart_dir}")
    for item in res["items"]:
        click.echo(f"  {item['kind']}/{item['name']}")
    click.echo("")
    click.echo(res["text"])


@helm.command("init")
@click.argument("out", type=click.Path(path_type=str), default=".")
@click.option("--name", default="crdforge-chart", help="Chart name")
def helm_init(out, name):
    """Scaffold a Helm-style chart directory."""
    root = helmmod.init_chart(out, name)
    click.echo(f"created {root}")


@cli.group(invoke_without_command=True)
@click.pass_context
def config(ctx):
    """Show the crdforge configuration (TOML). Use 'crdforge config edit' to change it."""
    if ctx.invoked_subcommand is None:
        path = config_mod.config_path()
        click.echo(f"# config file: {path}")
        if not __import__("os").path.exists(path):
            click.echo("# file does not exist yet — run 'crdforge config edit' to create it")
        try:
            cfg = config_mod.load()
        except config_mod.ConfigError as e:
            click.echo(f"# error in config file: {e}", err=True)
            cfg = dict(config_mod.DEFAULTS)
        click.echo(config_mod.dump(cfg))


@config.command("edit")
def config_edit():
    """Open the configuration file in your editor and validate it."""
    try:
        config_mod.edit()
    except config_mod.ConfigError as e:
        raise click.ClickException(str(e))
    click.echo(f"saved {config_mod.config_path()}")


@cli.command()
@click.option("--web", is_flag=True, default=False,
              help="Start the local docs web page and open it on port web_port")
@click.option("--port", type=int, default=None,
              help="Port for --web (default: web_port from config, 8999)")
@click.option("--host", default="127.0.0.1", show_default=True,
              help="Bind address for --web (use 0.0.0.0 in Docker)")
@click.option("--no-open", is_flag=True, default=False,
              help="With --web, print the URL but do not open a browser")
@click.option("--page", "page_id", default=None,
              help="Open one page by id (or print it as plain text when piped)")
@click.option("--list", "list_pages", is_flag=True, default=False,
              help="List all page ids, categories, and titles")
def doc(web, port, host, no_open, page_id, list_pages):
    """Read the crdforge documentation in the terminal or in a web page."""
    if web:
        from . import web as webmod
        cfg = config_mod.load_safe()
        p = port if port is not None else cfg.get("web_port", 8999)
        webmod.run(port=p, open_browser=not no_open, host=host)
        return
    raise SystemExit(docmod.run(page_id=page_id, list_pages=list_pages))


@cli.command()
@click.option("--format", "fmt", type=click.Choice(["md", "html"]), default="md",
              show_default=True)
@click.option("--out", default=None, type=click.Path(path_type=str),
              help="Write the report to this file (default: report_dir from config)")
@click.option("--context", default=None, help="kubeconfig context")
def report(fmt, out, context):
    """Export a cluster report (resources, health, security, RBAC)."""
    from . import report as reportmod
    data = reportmod.build_report_data(context)
    text = reportmod.html(data) if fmt == "html" else reportmod.markdown(data)
    if out is None:
        directory = config_mod.load_safe().get("report_dir", "reports")
        import os
        import time
        os.makedirs(directory, exist_ok=True)
        out = os.path.join(directory, "cluster-report-" + time.strftime("%Y%m%d-%H%M%S") + "." + fmt)
    import os
    parent = os.path.dirname(os.path.abspath(out))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    click.echo(f"wrote {out}")


@cli.command()
@click.option("--context", default=None, help="kubeconfig context to check")
def doctor(context):
    """Check the local setup: binaries, config, context, and cluster access."""
    from . import doctor as doctormod
    result = doctormod.run_checks(context)
    click.echo(doctormod.format_report(result))
    if not result.get("ok"):
        raise SystemExit(1)


@cli.command()
@click.argument("file", type=click.Path(path_type=str))
@click.option("--out", default=None, type=click.Path(path_type=str),
              help="Write the masked YAML to this file instead of stdout")
def redact(file, out):
    """Print a manifest with Secret data and stringData values masked."""
    import os
    from . import redact as redactmod
    try:
        text = redactmod.redact_file(file)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if out:
        parent = os.path.dirname(os.path.abspath(out))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        click.echo(f"wrote {out}")
    else:
        click.echo(text, nl=False)


@cli.command()
@click.argument("directory", required=False, type=click.Path(path_type=str))
@click.option("--context", default=None, help="kubeconfig context")
def drift(directory, context):
    """Compare saved manifests in a folder with the live cluster."""
    from . import drift as driftmod
    cfg = config_mod.load_safe()
    directory = directory or cfg.get("drift_dir") or cfg.get("save_dir", ".")
    res = driftmod.scan(context, directory)
    rows = res.get("rows") or []
    if not rows:
        click.echo(f"no manifests found in {directory}")
        return
    for row in rows:
        click.echo(f"{row['status']:<8} {row['name']}: {row['detail']}")
    counts = res.get("counts") or {}
    click.echo("")
    click.echo(f"{counts.get('in-sync', 0)} in sync, {counts.get('changed', 0)} changed, "
               f"{counts.get('missing', 0)} missing, {counts.get('error', 0)} error(s)")



@cli.group()
def services():
    """Optional service integrations: Git hosting, object storage, secrets, registry."""
    pass


@services.command("status")
def services_status():
    """Show which service tools and settings are ready."""
    from . import services as servicesmod
    for row in servicesmod.status():
        mark = "READY" if row.get("ready") else "NOT READY"
        click.echo(f"{row.get('label', ''):<20} {mark:<9} {row.get('detail', '')}")


@services.command("git-export")
@click.argument("directory", required=False, type=click.Path(path_type=str))
@click.option("--out", default=None, type=click.Path(path_type=str),
              help="Output folder (default: DIRECTORY/gitops)")
@click.option("--name", default="crdforge-app", show_default=True,
              help="Argo CD Application name")
def services_git_export(directory, out, name):
    """Write saved manifests, kustomization.yaml, and an Argo CD Application."""
    from . import services as servicesmod
    cfg = config_mod.load_safe()
    directory = directory or cfg.get("save_dir", ".")
    res = servicesmod.gitops_bundle(directory, out_dir=out, app_name=name, config=cfg)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "GitOps export failed")
    click.echo(f"wrote GitOps bundle to {res['directory']} ({len(res.get('files') or [])} files)")
    for path in res.get("files") or []:
        click.echo(f"  {path}")
    click.echo("Secret values masked: " + ("yes" if res.get("redacted") else "no"))


@services.command("git-push")
@click.argument("directory", required=False, default=".", type=click.Path(path_type=str))
@click.option("--message", default=None, help="Commit message")
@click.option("--remote", default="origin", show_default=True, help="Git remote")
@click.option("--branch", default=None, help="Branch to push")
def services_git_push(directory, message, remote, branch):
    """Commit and push a Git repository folder."""
    from . import services as servicesmod
    res = servicesmod.git_push(directory, message=message, remote=remote, branch=branch)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "git push failed")
    click.echo(res.get("output") or "pushed")


@services.command("upload")
@click.argument("file", type=click.Path(path_type=str))
@click.option("--dest", default=None, help="Destination URL or bucket path")
@click.option("--tool", default=None, help="Storage CLI to use: aws, mc, rclone, gsutil, azcopy")
def services_upload(file, dest, tool):
    """Upload one file to object storage with an installed CLI."""
    from . import services as servicesmod
    res = servicesmod.upload_file(file, dest=dest, tool=tool)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "upload failed")
    click.echo(res.get("output") or res.get("command") or "uploaded")


@services.command("import-secret")
@click.argument("provider", type=click.Choice(["vault", "aws", "azure", "onepassword"]))
@click.argument("ref")
@click.option("--name", default=None, help="Kubernetes Secret name")
@click.option("--namespace", default=None, help="Kubernetes namespace")
@click.option("--type", "secret_type", default="Opaque", show_default=True,
              help="Kubernetes Secret type")
@click.option("--out", default=None, type=click.Path(path_type=str),
              help="Write YAML to this file instead of stdout")
def services_import_secret(provider, ref, name, namespace, secret_type, out):
    """Read a secret from a manager and write a Kubernetes Secret manifest."""
    from . import services as servicesmod
    import os
    res = servicesmod.import_secret(provider, ref, name=name, namespace=namespace,
                                    secret_type=secret_type)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "secret import failed")
    if out:
        parent = os.path.dirname(os.path.abspath(out))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(res["manifest"])
        click.echo(f"wrote {out}")
    else:
        click.echo(res["manifest"], nl=False)


@services.command("check-image")
@click.argument("image")
@click.option("--tool", default=None, help="Registry CLI to use: skopeo, crane, docker")
def services_check_image(image, tool):
    """Check that an image exists in its registry."""
    from . import services as servicesmod
    res = servicesmod.check_image(image, tool=tool)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "registry check failed")
    click.echo(f"OK {image}")
    if res.get("digest"):
        click.echo(f"digest: {res['digest']}")


def main():
    cli()
