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


@cli.group()
def helm():
    """Helm chart helpers."""
    pass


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


def main():
    cli()
