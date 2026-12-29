"""Command-line entry point (Click): crdforge [edit FILE]."""
from __future__ import annotations

import click

from . import tui, refresh as refresh_mod
from . import helm as helmmod
from . import config as config_mod
from . import doc as docmod


@click.group(invoke_without_command=True)
@click.version_option("0.1.0", prog_name="crdforge", message="%(prog)s %(version)s")
@click.option("--role", "role_opt", default=None,
              help="Preset role for this run: all, cluster_admin, sre, devops, developer")
@click.pass_context
def cli(ctx, role_opt):
    """Interactive TUI that builds Kubernetes custom-resource manifests
    from CRD schemas."""
    config_mod.load_safe()
    if ctx.invoked_subcommand is None:
        tui.run(role=role_opt)


@cli.command()
@click.argument("file", nargs=-1, type=click.Path(path_type=str))
def edit(file):
    """Edit an existing manifest or Helm chart in the TUI.

    Use 'crdforge edit FILE' for a manifest, or
    'crdforge edit chart DIR' (also 'crdforge edit helm DIR' or
    'crdforge helm edit DIR') for a Helm chart directory.
    """
    if len(file) == 2 and file[0] in ("chart", "helm"):
        tui.run_with_chart(file[1])
    elif len(file) == 1:
        tui.run_with_file(file[0])
    else:
        raise click.UsageError(
            "usage: crdforge edit FILE | crdforge edit chart CHART_DIR | "
            "crdforge edit helm CHART_DIR")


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


@helm.command("edit")
@click.argument("chart_dir", type=click.Path(path_type=str))
def helm_edit(chart_dir):
    """Load an existing Helm chart in the TUI (alias for 'crdforge edit chart')."""
    tui.run_with_chart(chart_dir)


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
@click.option("--remote", default=None, help="Git remote (default: git_remote_name)")
@click.option("--branch", default=None, help="Branch to push (default: git_branch)")
@click.option("--no-push", is_flag=True, default=False,
              help="Commit only; do not push")
def services_git_push(directory, message, remote, branch, no_push):
    """Commit and push a folder with configured Git credentials."""
    from . import services as servicesmod
    cfg = config_mod.load_safe()
    if no_push:
        res = servicesmod.git_version_path(directory, message=message,
                                           config=cfg, push=False)
    else:
        res = servicesmod.git_push(directory, message=message, remote=remote,
                                   branch=branch, config=cfg)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "git push failed")
    click.echo(res.get("output") or "pushed")


@services.command("upload")
@click.argument("path", type=click.Path(path_type=str))
@click.option("--dest", default=None, help="Destination URL or bucket path")
@click.option("--tool", default=None, help="Storage CLI to use: aws, mc, rclone, gsutil, azcopy")
@click.option("--tar", is_flag=True, default=False,
              help="Archive a folder as tar.gz before upload")
@click.option("--archive-out", default=None, type=click.Path(path_type=str),
              help="Keep the tar.gz archive at this path")
@click.option("--git", "git_commit", is_flag=True, default=False,
              help="Also commit and push the folder after upload")
def services_upload(path, dest, tool, tar, archive_out, git_commit):
    """Upload a file or folder to object storage (folder or tar.gz)."""
    from . import services as servicesmod
    cfg = config_mod.load_safe()
    res = servicesmod.upload_path(path, dest=dest, tar=tar, tool=tool,
                                  config=cfg, archive_path=archive_out)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "upload failed")
    if git_commit:
        gres = servicesmod.git_version_path(path, config=cfg)
        if not gres.get("ok"):
            raise click.ClickException(gres.get("error") or "git commit failed")
    click.echo(res.get("output") or res.get("command") or "uploaded")
    if res.get("archive"):
        click.echo(f"archive: {res['archive']}")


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


@cli.command("role")
@click.argument("role", required=False)
def role_cmd(role):
    """Show or set the preset role for the CLI and TUI."""
    from . import auth, roles
    cfg = config_mod.load_safe()
    if role is None:
        current = str(cfg.get("role") or "").strip()
        click.echo("preset role: " + (current or "(ask at startup)"))
        click.echo("roles: " + ", ".join(roles.ROLE_ORDER))
        return
    if role.lower() in ("", "ask", "none", "off"):
        config_mod.set_values({"role": ""})
        click.echo("preset role cleared; startup will ask")
        return
    try:
        key = auth.normalize_role(role)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    config_mod.set_values({"role": key})
    click.echo(f"preset role set to {key}")


@cli.group()
def user():
    """Manage web login users, roles, homes, and per-user configs."""
    pass


@user.command("add")
@click.argument("username")
@click.option("--password", default=None, help="Password (prompted when omitted)")
@click.option("--role", default="developer", show_default=True,
              help="Role: all, cluster_admin, sre, devops, developer")
@click.option("--address", "--email", "address", default="",
              help="User address (email or note)")
@click.option("--group", "groups_opt", multiple=True,
              help="Add the user to this team group (repeatable)")
@click.option("--update", is_flag=True, default=False,
              help="Update an existing user")
def user_add(username, password, role, address, groups_opt, update):
    """Add a user and create their private home folder."""
    from . import auth, workspaces
    if password is None:
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    try:
        row = auth.add_user(username, password, role=role, address=address,
                            update=update)
        for group in groups_opt:
            workspaces.add_member(group, username)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"user {row['username']} added · role {row['role']} · home {row['home']}")


@user.command("list")
def user_list():
    """List login users."""
    from . import auth
    rows = auth.list_users()
    if not rows:
        click.echo("no users")
        return
    for row in rows:
        click.echo(f"{row['username']:<20} {row['role']:<14} "
                   f"{row['address']:<24} {row['home']}")


@user.command("show")
@click.argument("username")
def user_show(username):
    """Show one user."""
    from . import auth
    row = auth.get_user(username)
    if row is None:
        raise click.ClickException(f"user not found: {username}")
    for key in ("username", "role", "address", "home", "created_at", "updated_at"):
        click.echo(f"{key}: {row.get(key, '')}")


@user.command("delete")
@click.argument("username")
def user_delete(username):
    """Delete a user and their config row."""
    from . import auth
    if not auth.remove_user(username):
        raise click.ClickException(f"user not found: {username}")
    click.echo(f"deleted user {username}")


@user.command("passwd")
@click.argument("username")
@click.option("--password", default=None, help="New password")
def user_passwd(username, password):
    """Change a user password (stored as SHA-512)."""
    from . import auth
    if password is None:
        password = click.prompt("New password", hide_input=True, confirmation_prompt=True)
    try:
        ok = auth.set_password(username, password)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if not ok:
        raise click.ClickException(f"user not found: {username}")
    click.echo(f"password updated for {username}")


@user.command("set-role")
@click.argument("username")
@click.argument("role")
def user_set_role(username, role):
    """Change a user role."""
    from . import auth
    try:
        ok = auth.set_role(username, role)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if not ok:
        raise click.ClickException(f"user not found: {username}")
    click.echo(f"role updated for {username}")


@user.command("set-address")
@click.argument("username")
@click.argument("address")
def user_set_address(username, address):
    """Change a user address."""
    from . import auth
    if not auth.set_address(username, address):
        raise click.ClickException(f"user not found: {username}")
    click.echo(f"address updated for {username}")


@user.command("home")
@click.argument("username")
def user_home_cmd(username):
    """Show (and create) the private home folder for a user."""
    from . import auth
    try:
        home = auth.ensure_user_home(username)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(home)


@user.command("config")
@click.argument("username")
@click.option("--file", "file_path", default=None, type=click.Path(path_type=str),
              help="Load config TOML from this file")
@click.option("--set", "settings", multiple=True,
              help="Set KEY=VALUE in this user's config (repeatable)")
@click.option("--edit", is_flag=True, default=False,
              help="Open the user's config in the external editor")
@click.option("--out", default=None, type=click.Path(path_type=str),
              help="Write the user's config TOML to this file")
def user_config_cmd(username, file_path, settings, edit, out):
    """Show or edit one user's persisted config."""
    from . import auth
    import os
    import tempfile
    row = auth.get_user(username)
    if row is None:
        raise click.ClickException(f"user not found: {username}")
    changed = False
    cfg = auth.load_user_config(username)
    if file_path:
        with open(file_path, encoding="utf-8") as fh:
            text = fh.read()
        try:
            cfg = auth.save_user_config(username, text)
        except ValueError as exc:
            raise click.ClickException(str(exc))
        changed = True
    if settings:
        for item in settings:
            if "=" not in item:
                raise click.ClickException("use KEY=VALUE for --set")
            key, val = item.split("=", 1)
            key = key.strip()
            val = val.strip()
            if val.lower() in ("true", "false"):
                parsed = val.lower() == "true"
            else:
                try:
                    parsed = int(val)
                except ValueError:
                    parsed = val.strip('"').strip("'")
            cfg[key] = parsed
        cfg = auth.save_user_config(username, cfg)
        changed = True
    if edit:
        text = auth.user_config_text(username) or config_mod.dump(cfg)
        fd, tmp = tempfile.mkstemp(prefix="crdforge-user-config-", suffix=".toml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            import subprocess
            cmd = config_mod.editor_command() + [tmp]
            subprocess.call(cmd)
            with open(tmp, encoding="utf-8") as fh:
                new_text = fh.read()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        try:
            cfg = auth.save_user_config(username, new_text)
        except ValueError as exc:
            raise click.ClickException(str(exc))
        changed = True
    if out:
        text = auth.user_config_text(username) or config_mod.dump(cfg)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        click.echo(f"wrote {out}")
        return
    if changed:
        click.echo(f"saved config for {username}")
    click.echo(auth.user_config_text(username) or config_mod.dump(cfg))



# ---- team workspaces and groups -------------------------------------------

@cli.group()
def group():
    """Manage team workspaces, groups, members, and group sections."""
    pass


@group.command("add")
@click.argument("name")
@click.option("--description", default="", help="Group description")
@click.option("--sections", default="", help="Comma-separated CRD sections ('' or * = all)")
@click.option("--tools", default="", help="Comma-separated CLI tools ('' or * = all)")
@click.option("--workspace", default="", help="Workspace folder (default under workspaces_home)")
@click.option("--update", is_flag=True, default=False, help="Update an existing group")
def group_add(name, description, sections, tools, workspace, update):
    """Create a team group and its workspace folder."""
    from . import workspaces
    try:
        info = workspaces.add_group(name, description=description, sections=sections,
                                    tools=tools, workspace=workspace, update=update)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"group {info['name']} · workspace {info['workspace']}")


@group.command("list")
def group_list():
    """List groups with member counts."""
    from . import workspaces
    rows = workspaces.list_groups()
    if not rows:
        click.echo("no groups")
        return
    for row in rows:
        click.echo(f"{row['name']:<20} members={len(row['members']):<4} "
                   f"sections={','.join(row['sections']) or '*'} "
                   f"workspace={row['workspace']}")


@group.command("show")
@click.argument("name")
def group_show(name):
    """Show one group."""
    from . import workspaces
    info = workspaces.get_group(name)
    if info is None:
        raise click.ClickException(f"group not found: {name}")
    for key in ("name", "description", "sections", "tools", "workspace"):
        value = info.get(key)
        if isinstance(value, list):
            value = ",".join(value)
        click.echo(f"{key}: {value}")
    click.echo("members: " + (", ".join(info.get("members") or []) or "none"))


@group.command("delete")
@click.argument("name")
@click.option("--files", is_flag=True, default=False, help="Also delete workspace files")
def group_delete(name, files):
    """Delete a group and its memberships."""
    from . import workspaces
    if not workspaces.delete_group(name, delete_files=files):
        raise click.ClickException(f"group not found: {name}")
    click.echo(f"deleted group {name}")


@group.command("add-user")
@click.argument("group_name")
@click.argument("username")
def group_add_user(group_name, username):
    """Add a user to a group."""
    from . import workspaces
    try:
        workspaces.add_member(group_name, username)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"user {username} added to group {group_name}")


@group.command("remove-user")
@click.argument("group_name")
@click.argument("username")
def group_remove_user(group_name, username):
    """Remove a user from a group."""
    from . import workspaces
    if not workspaces.remove_member(group_name, username):
        raise click.ClickException("membership not found")
    click.echo(f"user {username} removed from group {group_name}")


@group.command("members")
@click.argument("name")
def group_members(name):
    """List group members."""
    from . import workspaces
    info = workspaces.get_group(name)
    if info is None:
        raise click.ClickException(f"group not found: {name}")
    for username in info.get("members") or []:
        click.echo(username)


@group.command("files")
@click.argument("name")
def group_files(name):
    """List files in a group workspace."""
    from . import workspaces
    for item in workspaces.list_group_files(name):
        click.echo(f"{item['name']}  {item['size']} bytes  {item['path']}")


@group.command("save")
@click.argument("group_name")
@click.argument("filename")
@click.option("--file", "source", default=None, type=click.Path(path_type=str),
              help="Read content from this file (default: stdin)")
def group_save(group_name, filename, source):
    """Save a file into a group workspace."""
    from . import workspaces
    import sys
    if source:
        with open(source, encoding="utf-8") as fh:
            content = fh.read()
    else:
        content = sys.stdin.read()
    try:
        path = workspaces.save_group_file(group_name, filename, content)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"saved {path}")


# ---- template library -----------------------------------------------------

@cli.group()
def template():
    """Manage reusable manifest templates."""
    pass


@template.command("save")
@click.argument("name")
@click.option("--file", "source", default=None, type=click.Path(path_type=str),
              help="Template file (default: stdin)")
@click.option("--description", default="", help="Template description")
@click.option("--group", "group_name", default="", help="Owner group ('' = shared)")
@click.option("--update", is_flag=True, default=False, help="Replace an existing template")
def template_save(name, source, description, group_name, update):
    """Save a template from a file or stdin."""
    from . import templates as templates_mod
    import sys
    if source:
        with open(source, encoding="utf-8") as fh:
            body = fh.read()
    else:
        body = sys.stdin.read()
    try:
        tpl = templates_mod.save_template(name, body, description=description,
                                          group=group_name, update=update)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"saved template {tpl['name']}")


@template.command("list")
@click.option("--group", "group_name", default=None, help="Filter by group")
def template_list(group_name):
    """List templates."""
    from . import templates as templates_mod
    rows = templates_mod.list_templates(group=group_name)
    if not rows:
        click.echo("no templates")
        return
    for row in rows:
        click.echo(f"{row['name']:<24} group={row['group'] or '-':<14} {row['description']}")


@template.command("show")
@click.argument("name")
def template_show(name):
    """Print a template body."""
    from . import templates as templates_mod
    tpl = templates_mod.get_template(name)
    if tpl is None:
        raise click.ClickException(f"template not found: {name}")
    click.echo(tpl["body"])


@template.command("render")
@click.argument("name")
@click.option("--var", "variables", multiple=True, help="Variable as KEY=VALUE (repeatable)")
@click.option("--out", default=None, type=click.Path(path_type=str), help="Write rendered YAML here")
@click.option("--strict", is_flag=True, default=False, help="Fail on missing variables")
def template_render(name, variables, out, strict):
    """Render a template with variables."""
    from . import templates as templates_mod
    mapping = {}
    for item in variables:
        if "=" not in item:
            raise click.ClickException("use KEY=VALUE for --var")
        key, value = item.split("=", 1)
        mapping[key.strip()] = value.strip()
    try:
        text = templates_mod.render_template(name, mapping, strict=strict)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        click.echo(f"wrote {out}")
    else:
        click.echo(text, nl=not text.endswith("\n"))


@template.command("delete")
@click.argument("name")
def template_delete(name):
    """Delete a template."""
    from . import templates as templates_mod
    if not templates_mod.delete_template(name):
        raise click.ClickException(f"template not found: {name}")
    click.echo(f"deleted template {name}")


# ---- policy checks --------------------------------------------------------

@cli.command("policy")
@click.argument("files", nargs=-1, required=True, type=click.Path(path_type=str))
@click.option("--policy", "policy_file", default=None, type=click.Path(path_type=str),
              help="JSON policy rules file")
@click.option("--strict", is_flag=True, default=False, help="Treat warnings as failures")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON output")
def policy_cmd(files, policy_file, strict, as_json):
    """Run policy checks against manifests."""
    from . import policy as policymod
    import json as jsonmod
    rules = policymod.load_policy(policy_file)
    findings = []
    for path in files:
        findings.extend(policymod.check_path(path, rules))
    if as_json:
        click.echo(jsonmod.dumps(findings, indent=2))
    elif not findings:
        click.echo("policy checks passed")
    else:
        for f in findings:
            click.echo(f"{f.get('file', '')}: {f['severity']}: {f['rule']}: "
                       f"{f['target']}: {f['message']}")
        click.echo(f"{len(findings)} policy finding(s)")
    if any(f["severity"] == "error" for f in findings) or (strict and findings):
        raise SystemExit(1)


# ---- approval workflow ----------------------------------------------------

@cli.group()
def approval():
    """Submit, review, and approve manifest changes."""
    pass


@approval.command("submit")
@click.argument("file", type=click.Path(path_type=str))
@click.option("--message", default="", help="Change summary")
@click.option("--group", "group_name", default="", help="Team group")
@click.option("--requester", default="", help="Requester name")
def approval_submit(file, message, group_name, requester):
    """Submit a manifest for approval."""
    from . import approvals
    try:
        req = approvals.submit(path=file, message=message, group=group_name,
                               requester=requester, actor=requester or "cli")
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{req['id']}  {req['status']}  {req['path']}  {req['message']}")


@approval.command("list")
@click.option("--status", default=None, help="Filter by status")
@click.option("--requester", default=None, help="Filter by requester")
@click.option("--group", "group_name", default=None, help="Filter by group")
def approval_list(status, requester, group_name):
    """List approval requests."""
    from . import approvals
    rows = approvals.list_requests(status=status, requester=requester, group=group_name)
    if not rows:
        click.echo("no approval requests")
        return
    for row in rows:
        click.echo(f"{row['id']:<18} {row['status']:<10} {row['requester']:<14} "
                   f"{row['path']}  {row['message']}")


@approval.command("show")
@click.argument("req_id")
def approval_show(req_id):
    """Show one approval request."""
    from . import approvals
    req = approvals.get_request(req_id)
    if req is None:
        raise click.ClickException(f"approval request not found: {req_id}")
    for key in ("id", "status", "path", "requester", "group", "message",
                "reviewer", "review_note", "created_at", "updated_at"):
        click.echo(f"{key}: {req.get(key, '')}")


@approval.command("approve")
@click.argument("req_id")
@click.option("--reviewer", default="", help="Reviewer name")
@click.option("--note", default="", help="Review note")
def approval_approve(req_id, reviewer, note):
    """Approve a pending request."""
    from . import approvals
    try:
        req = approvals.decide(req_id, True, reviewer=reviewer, note=note,
                               actor=reviewer or "cli")
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{req['id']} {req['status']}")


@approval.command("reject")
@click.argument("req_id")
@click.option("--reviewer", default="", help="Reviewer name")
@click.option("--note", default="", help="Rejection note")
def approval_reject(req_id, reviewer, note):
    """Reject a pending request."""
    from . import approvals
    try:
        req = approvals.decide(req_id, False, reviewer=reviewer, note=note,
                               actor=reviewer or "cli")
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{req['id']} {req['status']}")


@approval.command("cancel")
@click.argument("req_id")
def approval_cancel(req_id):
    """Cancel a pending request."""
    from . import approvals
    try:
        req = approvals.cancel(req_id)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{req['id']} {req['status']}")


@approval.command("note")
@click.argument("req_id")
@click.argument("note")
@click.option("--actor", default="cli", help="Author")
def approval_note(req_id, note, actor):
    """Add a note to an approval request."""
    from . import approvals
    try:
        approvals.add_note(req_id, note, actor=actor)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"note added to {req_id}")


# ---- manifest notes -------------------------------------------------------

@cli.group()
def note():
    """Add and read comments on saved manifests."""
    pass


@note.command("add")
@click.argument("path")
@click.argument("text")
@click.option("--author", default="cli", help="Note author")
def note_add(path, text, author):
    """Add a note to a saved manifest path."""
    from . import notes
    try:
        row = notes.add_note(path, text, author=author)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{row['id']}  {row['path']}: {row['note']}")


@note.command("list")
@click.argument("path", required=False)
@click.option("--author", default=None, help="Filter by author")
def note_list(path, author):
    """List notes, optionally for one manifest."""
    from . import notes
    rows = notes.list_notes(path=path, author=author)
    if not rows:
        click.echo("no notes")
        return
    for row in rows:
        click.echo(f"{row['id']}  {row['author']}  {row['path']}: {row['note']}")


@note.command("update")
@click.argument("note_id")
@click.argument("text")
def note_update(note_id, text):
    """Update one note."""
    from . import notes
    try:
        notes.update_note(note_id, text)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"updated {note_id}")


@note.command("delete")
@click.argument("note_id")
def note_delete(note_id):
    """Delete one note."""
    from . import notes
    if not notes.delete_note(note_id):
        raise click.ClickException(f"note not found: {note_id}")
    click.echo(f"deleted {note_id}")


# ---- audit log ------------------------------------------------------------

@cli.group()
def audit():
    """Read the audit log."""
    pass


@audit.command("list")
@click.option("--limit", default=100, show_default=True, help="Maximum rows")
@click.option("--actor", default=None, help="Filter by actor")
@click.option("--action", default=None, help="Filter by action")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def audit_list(limit, actor, action, as_json):
    """List recent audit entries."""
    from . import audit as auditmod
    import json as jsonmod
    rows = auditmod.list_entries(limit=limit, actor=actor, action=action)
    if as_json:
        click.echo(jsonmod.dumps(rows, indent=2))
        return
    if not rows:
        click.echo("no audit entries")
        return
    for row in rows:
        click.echo(f"{row['id']}  {row['actor']}  {row['action']}  "
                   f"{row['target']}  {row['detail']}")


# ---- team role presets ----------------------------------------------------

@cli.group("preset")
def preset_group():
    """Manage custom team role presets."""
    pass


@preset_group.command("save")
@click.argument("name")
@click.option("--label", default="", help="Display label")
@click.option("--description", default="", help="Preset description")
@click.option("--sections", default="", help="Comma-separated allowed CRD sections ('' or * = all)")
@click.option("--tools", default="", help="Comma-separated allowed CLI tools ('' or * = all)")
@click.option("--groups", "groups_opt", default="", help="Comma-separated menu groups")
@click.option("--update", is_flag=True, default=False, help="Update an existing preset")
def preset_save(name, label, description, sections, tools, groups_opt, update):
    """Create or update a team role preset."""
    from . import presets
    try:
        row = presets.save_preset(name, label=label, description=description,
                                  sections=sections, tools=tools, groups=groups_opt,
                                  update=update)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"preset {row['name']} · sections={','.join(row['sections']) or '*'} "
               f"tools={','.join(row['tools']) or '*'}")


@preset_group.command("list")
def preset_list():
    """List custom role presets."""
    from . import presets
    rows = presets.list_presets()
    if not rows:
        click.echo("no custom presets")
        return
    for row in rows:
        click.echo(f"{row['name']:<20} {row['label']:<24} "
                   f"sections={','.join(row['sections']) or '*'} "
                   f"tools={','.join(row['tools']) or '*'}")


@preset_group.command("show")
@click.argument("name")
def preset_show(name):
    """Show one preset."""
    from . import presets
    row = presets.get_preset(name)
    if row is None:
        raise click.ClickException(f"preset not found: {name}")
    for key in ("name", "label", "description", "sections", "tools", "groups"):
        value = row.get(key)
        if isinstance(value, list):
            value = ",".join(value)
        click.echo(f"{key}: {value}")


@preset_group.command("delete")
@click.argument("name")
def preset_delete(name):
    """Delete a preset."""
    from . import presets
    if not presets.delete_preset(name):
        raise click.ClickException(f"preset not found: {name}")
    click.echo(f"deleted preset {name}")


# ---- multi-cluster dashboard ----------------------------------------------

@cli.command("clusters")
@click.option("--context", "contexts", multiple=True, help="Context to include (repeatable)")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def clusters_cmd(contexts, as_json):
    """Show a summary dashboard for all kubeconfig contexts."""
    from . import multicluster
    import json as jsonmod
    data = multicluster.dashboard(list(contexts) or None)
    if as_json:
        click.echo(jsonmod.dumps(data, indent=2))
    else:
        click.echo(multicluster.format_dashboard(data))


# ---- Helm chart registry commands -----------------------------------------

@helm.command("push")
@click.argument("chart_dir", type=click.Path(path_type=str))
@click.option("--registry", default=None, help="OCI registry URL (default: helm_registry)")
def helm_push(chart_dir, registry):
    """Push a Helm chart folder to an OCI registry."""
    from . import services
    res = services.helm_chart_push(chart_dir, registry=registry)
    if res.get("ok"):
        click.echo(f"pushed {res.get('ref', '')}")
    else:
        raise click.ClickException(res.get("error") or "helm push failed")


@helm.command("pull")
@click.argument("chart_ref")
@click.option("--registry", default=None, help="OCI registry base URL (default: helm_registry)")
@click.option("--out", "out_dir", default=None, type=click.Path(path_type=str),
              help="Destination directory")
@click.option("--untar", is_flag=True, default=False, help="Untar the chart")
def helm_pull(chart_ref, registry, out_dir, untar):
    """Pull a Helm chart from an OCI registry."""
    from . import services
    res = services.helm_chart_pull(chart_ref, out_dir=out_dir, untar=untar,
                                   registry=registry)
    if res.get("ok"):
        click.echo(f"pulled {res.get('ref', '')}")
    else:
        raise click.ClickException(res.get("error") or "helm pull failed")


# ---- Jira and Confluence export -------------------------------------------

@services.command("jira")
@click.argument("file", type=click.Path(path_type=str))
@click.option("--project", default=None, help="Jira project key (default: jira_project)")
@click.option("--summary", default=None, help="Issue summary")
@click.option("--description", default=None, help="Issue description")
@click.option("--type", "issue_type", default=None, help="Issue type")
def services_jira(file, project, summary, description, issue_type):
    """Create a Jira issue from a saved manifest."""
    from . import services
    res = services.jira_export_manifest(file, summary=summary, description=description,
                                        project=project, issue_type=issue_type)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "Jira export failed")
    click.echo(f"Jira issue: {res.get('key', '')}  {res.get('url', '')}")


@services.command("confluence")
@click.argument("file", type=click.Path(path_type=str))
@click.option("--space", default=None, help="Confluence space key (default: confluence_space)")
@click.option("--title", default=None, help="Page title")
@click.option("--body", default=None, help="Page body")
@click.option("--parent-id", default=None, help="Parent page ID")
def services_confluence(file, space, title, body, parent_id):
    """Create a Confluence page from a saved manifest."""
    from . import services
    res = services.confluence_export_manifest(file, title=title, body=body,
                                              space=space, parent_id=parent_id)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "Confluence export failed")
    click.echo(f"Confluence page: {res.get('id', '')}  {res.get('url', '')}")


# ---- admin panel and root token -------------------------------------------

@cli.group()
def admin():
    """Monitor the system and manage the admin panel root token."""
    pass


@admin.command("token")
@click.option("--rotate", is_flag=True, default=False,
              help="Generate a new root token and invalidate admin sessions")
@click.option("--set", "new_token", default=None, help="Set a specific root token")
def admin_token_cmd(rotate, new_token):
    """Show or rotate the admin panel root token."""
    from . import admin_token
    if rotate or new_token:
        token = admin_token.rotate_token(new_token)
        click.echo(token)
    else:
        click.echo(admin_token.show_token())


@admin.command("panel")
@click.option("--host", default=None, help="Bind address (default: admin_host)")
@click.option("--port", type=int, default=None, help="Port (default: admin_port / 8090)")
@click.option("--no-token", is_flag=True, default=False, help="Do not print the token")
def admin_panel_cmd(host, port, no_token):
    """Run the monitoring admin panel on its own port."""
    from . import admin_panel
    admin_panel.run(host=host, port=port, print_token=not no_token)


@cli.command("admin-panel")
@click.option("--host", default=None, help="Bind address (default: admin_host)")
@click.option("--port", type=int, default=None, help="Port (default: admin_port / 8090)")
@click.option("--no-token", is_flag=True, default=False, help="Do not print the token")
def admin_panel_alias(host, port, no_token):
    """Run the monitoring admin panel (alias for 'crdforge admin panel')."""
    from . import admin_panel
    admin_panel.run(host=host, port=port, print_token=not no_token)


@user.command("disable")
@click.argument("username")
def user_disable(username):
    """Disable a user and end their web sessions."""
    from . import auth
    if not auth.set_disabled(username, True):
        raise click.ClickException(f"user not found: {username}")
    click.echo(f"disabled user {username}")


@user.command("enable")
@click.argument("username")
def user_enable(username):
    """Enable a disabled user."""
    from . import auth
    if not auth.set_disabled(username, False):
        raise click.ClickException(f"user not found: {username}")
    click.echo(f"enabled user {username}")


@user.command("set-workspace")
@click.argument("username")
@click.argument("path", type=click.Path(path_type=str))
def user_set_workspace(username, path):
    """Move a user home folder to a new path and save it."""
    from . import auth
    try:
        target = auth.reassign_workspace(username, path)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"workspace for {username} is now {target}")


@group.command("set-workspace")
@click.argument("group_name")
@click.argument("path", type=click.Path(path_type=str))
def group_set_workspace(group_name, path):
    """Move a group workspace folder to a new path and save it."""
    from . import workspaces
    try:
        target = workspaces.reassign_workspace(group_name, path)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"workspace for group {group_name} is now {target}")


@group.command("move-users")
@click.argument("from_group")
@click.argument("to_group")
@click.option("--users", "usernames", default="",
              help="Comma-separated usernames (default: all members of FROM)")
def group_move_users(from_group, to_group, usernames):
    """Move users from one group to another."""
    from . import workspaces
    names = [u.strip() for u in str(usernames or "").split(",") if u.strip()]
    try:
        results = workspaces.move_users(from_group, to_group, names or None)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    moved = [r["username"] for r in results if r.get("ok")]
    failed = [f"{r['username']} ({r.get('error', 'failed')})" for r in results if not r.get("ok")]
    click.echo(f"moved {len(moved)} user(s) from {from_group} to {to_group}"
               + ((": " + ", ".join(moved)) if moved else ""))
    if failed:
        raise click.ClickException("not moved: " + ", ".join(failed))


# ---- API tokens for CI jobs ------------------------------------------------

@cli.group()
def token():
    """Create and revoke scoped API tokens for CI jobs."""
    pass


@token.command("create")
@click.argument("name")
@click.option("--user", "username", required=True, help="Owner username")
@click.option("--scopes", default="read", show_default=True,
              help="Comma-separated scopes: read, write, apply, approve, admin")
@click.option("--expires-days", type=int, default=90, show_default=True,
              help="Days before the token expires (1..3650)")
def token_create(name, username, scopes, expires_days):
    """Create an API token. The raw token is printed once."""
    from . import api_tokens
    try:
        row = api_tokens.create_token(name, username, scopes=scopes,
                                      expires_days=expires_days)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"id: {row['id']}")
    click.echo(f"scopes: {','.join(row['scopes'])}")
    click.echo(f"expires_at: {row['expires_at']}")
    click.echo(f"token: {row['token']}")


@token.command("list")
@click.option("--user", "username", default=None, help="Filter by user")
@click.option("--all", "include_revoked", is_flag=True, default=False,
              help="Include revoked tokens")
def token_list(username, include_revoked):
    """List API tokens (without token values)."""
    from . import api_tokens
    rows = api_tokens.list_tokens(username=username, include_revoked=include_revoked)
    if not rows:
        click.echo("no API tokens")
        return
    for row in rows:
        state = "active" if row["active"] else ("revoked" if row["revoked"] else "expired")
        click.echo(f"{row['id']:<18} {row['name']:<20} {row['username']:<14} "
                   f"scopes={','.join(row['scopes']):<24} {state}")


@token.command("show")
@click.argument("token_id")
def token_show(token_id):
    """Show one API token."""
    from . import api_tokens
    row = api_tokens.get_token(token_id)
    if row is None:
        raise click.ClickException(f"token not found: {token_id}")
    for key in ("id", "name", "username", "scopes", "created_at", "expires_at",
                "last_used_at", "revoked", "expired", "active"):
        value = row.get(key)
        if isinstance(value, list):
            value = ",".join(value)
        click.echo(f"{key}: {value}")


@token.command("revoke")
@click.argument("token_id")
def token_revoke(token_id):
    """Revoke an API token."""
    from . import api_tokens
    if not api_tokens.revoke_token(token_id):
        raise click.ClickException(f"token not found or already revoked: {token_id}")
    click.echo(f"revoked {token_id}")


# ---- per-team quotas -------------------------------------------------------

@cli.group()
def quota():
    """Set and check per-team CPU, memory, storage, and namespace quotas."""
    pass


@quota.command("set")
@click.argument("group_name")
@click.option("--cpu", default="", help="CPU limit, for example 8")
@click.option("--memory", default="", help="Memory limit, for example 32Gi")
@click.option("--storage", default="", help="Storage limit, for example 1Ti")
@click.option("--namespaces", type=int, default=0, show_default=True,
              help="Maximum number of namespaces (0 = no limit)")
def quota_set(group_name, cpu, memory, storage, namespaces):
    """Set the quota for one team group."""
    from . import teamquota
    try:
        row = teamquota.set_quota(group_name, cpu=cpu, memory=memory,
                                  storage=storage, namespaces=namespaces)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo("quota {group}: cpu={cpu} memory={memory} storage={storage} namespaces={namespaces}".format(**row))


@quota.command("list")
def quota_list():
    """List team quotas."""
    from . import teamquota
    rows = teamquota.list_quotas()
    if not rows:
        click.echo("no team quotas")
        return
    for row in rows:
        click.echo(f"{row['group']:<18} cpu={row['cpu'] or '-':<8} memory={row['memory'] or '-':<10} "
                   f"storage={row['storage'] or '-':<10} namespaces={row['namespaces']}")


@quota.command("show")
@click.argument("group_name")
def quota_show(group_name):
    """Show one team quota."""
    from . import teamquota
    row = teamquota.get_quota(group_name)
    if row is None:
        raise click.ClickException(f"quota not found: {group_name}")
    for key in ("group", "cpu", "memory", "storage", "namespaces", "updated_at"):
        click.echo(f"{key}: {row.get(key, '')}")


@quota.command("remove")
@click.argument("group_name")
def quota_remove(group_name):
    """Delete a team quota."""
    from . import teamquota
    if not teamquota.delete_quota(group_name):
        raise click.ClickException(f"quota not found: {group_name}")
    click.echo(f"removed quota for {group_name}")


@quota.command("check")
@click.argument("group_name")
@click.option("--dir", "directory", default=None, type=click.Path(path_type=str),
              help="Folder of manifests (default: the group workspace)")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def quota_check(group_name, directory, as_json):
    """Check team manifest usage against the team quota."""
    from . import teamquota
    import json as jsonmod
    try:
        result = teamquota.check_quota(group_name, paths=[directory] if directory else None)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if as_json:
        click.echo(jsonmod.dumps(result, indent=2))
    else:
        click.echo(teamquota.format_check(result))
    if not result.get("ok"):
        raise SystemExit(1)


@quota.command("manifest")
@click.argument("group_name")
@click.argument("namespace")
@click.option("--name", default="crdforge-team-quota", show_default=True,
              help="ResourceQuota object name")
@click.option("--cpu", default="", help="Override CPU limit")
@click.option("--memory", default="", help="Override memory limit")
@click.option("--storage", default="", help="Override storage limit")
@click.option("--out", default=None, type=click.Path(path_type=str),
              help="Write the manifest to this file")
def quota_manifest(group_name, namespace, name, cpu, memory, storage, out):
    """Print the linked Kubernetes ResourceQuota YAML for one namespace."""
    from . import teamquota
    try:
        text = teamquota.resource_quota_manifest(
            group_name, namespace, name=name, cpu=cpu, memory=memory,
            storage=storage)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        click.echo(f"wrote {out}")
    else:
        click.echo(text, nl=False)


@quota.command("cluster")
@click.argument("group_name")
@click.option("--context", default=None, help="kubeconfig context")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def quota_cluster(group_name, context, as_json):
    """Show live ResourceQuota rows linked to a team by label."""
    from . import teamquota
    import json as jsonmod
    try:
        result = teamquota.cluster_usage(group_name, context=context)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if as_json:
        click.echo(jsonmod.dumps(result, indent=2))
        return
    if result.get("error"):
        raise click.ClickException(result["error"])
    rows = result.get("rows") or []
    if not rows:
        click.echo("no cluster ResourceQuota rows with label crdforge.io/team=" + result["group"])
        return
    for row in rows:
        click.echo(f"{row['namespace']}/{row['name']}  worst={row.get('worst')}%  level={row.get('level')}")
        for entry in row.get("entries") or []:
            click.echo(f"  {entry['resource']}: {entry['used']} / {entry['hard']} ({entry['percent']}%)")


# ---- global search ---------------------------------------------------------

@cli.command("search")
@click.argument("query")
@click.option("--type", "types", default="",
              help="Comma-separated types: manifest, template, note, audit")
@click.option("--group", "group_name", default="", help="Limit manifests and templates to one group")
@click.option("--limit", default=50, show_default=True, help="Maximum results")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def search_cmd(query, types, group_name, limit, as_json):
    """Search templates, manifests, notes, and audit entries."""
    from . import search as searchmod
    import json as jsonmod
    rows = searchmod.search(query, types=types or None, group=group_name or None,
                            limit=limit)
    if as_json:
        click.echo(jsonmod.dumps(rows, indent=2))
    else:
        click.echo(searchmod.format_results(rows))


# ---- applied manifest versions --------------------------------------------

@cli.group("version")
def version_group():
    """List applied manifest versions and diff who changed what."""
    pass


@version_group.command("list")
@click.argument("manifest_path", required=False, type=click.Path(path_type=str))
@click.option("--limit", default=20, show_default=True, help="Maximum versions")
def version_list(manifest_path, limit):
    """List applied versions, newest first."""
    from . import versions
    rows = versions.list_versions(manifest_path=manifest_path, limit=limit)
    if not rows:
        click.echo("no applied versions")
        return
    for row in rows:
        click.echo(f"{row['id']:<18} {row['actor']:<14} {row['context']:<14} {row['path']}")


@version_group.command("show")
@click.argument("version_id")
def version_show(version_id):
    """Print the manifest text for one applied version."""
    from . import versions
    row = versions.get_version(version_id)
    if row is None:
        raise click.ClickException(f"version not found: {version_id}")
    click.echo(f"# {row['id']} actor={row['actor']} context={row['context']} path={row['path']}")
    click.echo(row["manifest"], nl=False)


@version_group.command("diff")
@click.argument("old_id")
@click.argument("new_id")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def version_diff(old_id, new_id, as_json):
    """Show who changed what between two applied versions."""
    from . import versions
    import json as jsonmod
    try:
        result = versions.diff_versions(old_id, new_id)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if as_json:
        click.echo(jsonmod.dumps({"old": result["old"]["id"], "new": result["new"]["id"],
                                  "changed_lines": result["changed_lines"],
                                  "diff": result["diff"]}, indent=2))
    else:
        click.echo(result["text"])


@cli.group("sso", invoke_without_command=True)
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
@click.pass_context
def sso_cmd(ctx, as_json):
    """Show SSO status, or manage SSO group mapping rules."""
    if ctx.invoked_subcommand is not None:
        return
    from . import sso
    import json as jsonmod
    cfg = config_mod.load_safe()
    status = sso.sso_status(cfg)
    status["oidc_redirect_uri"] = sso.redirect_uri("oidc", cfg) if status.get("oidc") else ""
    status["saml_acs_url"] = sso.redirect_uri("saml", cfg) if status.get("saml") else ""
    if as_json:
        click.echo(jsonmod.dumps(status, indent=2))
    else:
        click.echo("oidc: " + ("enabled" if status.get("oidc") else "disabled"))
        click.echo("saml: " + ("enabled" if status.get("saml") else "disabled"))
        if status.get("oidc_redirect_uri"):
            click.echo("oidc callback: " + status["oidc_redirect_uri"])
        if status.get("saml_acs_url"):
            click.echo("saml ACS: " + status["saml_acs_url"])


@sso_cmd.group("group-map")
def sso_group_map():
    """Manage SSO claim to local group mapping rules."""
    pass


@sso_group_map.command("add")
@click.argument("claim")
@click.argument("group_name")
@click.option("--auto-create", is_flag=True, default=False,
              help="Create the local group when it does not exist")
@click.option("--disabled", is_flag=True, default=False, help="Save rule as disabled")
def sso_group_map_add(claim, group_name, auto_create, disabled):
    """Add or update one SSO group mapping rule."""
    from . import groupmap
    try:
        row = groupmap.add_rule(claim, group_name, auto_create=auto_create,
                                enabled=not disabled)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{row['id']}  {row['claim']} -> {row['group']} "
               f"auto_create={row['auto_create']} enabled={row['enabled']}")


@sso_group_map.command("list")
def sso_group_map_list():
    """List SSO group mapping rules."""
    from . import groupmap
    rows = groupmap.list_rules()
    if not rows:
        click.echo("no SSO group mapping rules")
        return
    for row in rows:
        click.echo(f"{row['id']}  {row['claim']} -> {row['group']} "
                   f"auto_create={row['auto_create']} enabled={row['enabled']}")


@sso_group_map.command("remove")
@click.argument("rule_id")
def sso_group_map_remove(rule_id):
    """Remove one SSO group mapping rule."""
    from . import groupmap
    if not groupmap.remove_rule(rule_id):
        raise click.ClickException(f"rule not found: {rule_id}")
    click.echo(f"removed {rule_id}")


# ---- MFA for local accounts ------------------------------------------------

@user.command("mfa-setup")
@click.argument("username")
def user_mfa_setup(username):
    """Start MFA setup for a local user and print the secret and recovery codes."""
    from . import mfa
    try:
        row = mfa.setup_mfa(username)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"secret: {row['secret']}")
    click.echo(f"uri: {row['uri']}")
    click.echo("recovery codes: " + ", ".join(row["recovery_codes"]))
    click.echo(f"confirm with: crdforge user mfa-confirm {username} CODE")


@user.command("mfa-confirm")
@click.argument("username")
@click.argument("code")
def user_mfa_confirm(username, code):
    """Confirm one TOTP code and enable MFA."""
    from . import mfa
    try:
        mfa.confirm_mfa(username, code)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"MFA enabled for {username}")


@user.command("mfa-disable")
@click.argument("username")
def user_mfa_disable(username):
    """Disable and remove MFA for a user."""
    from . import mfa
    if not mfa.disable_mfa(username):
        raise click.ClickException(f"MFA is not configured for {username}")
    click.echo(f"MFA disabled for {username}")


@user.command("mfa-status")
@click.argument("username")
def user_mfa_status(username):
    """Show MFA status for a user."""
    from . import mfa
    row = mfa.status(username)
    click.echo(f"configured: {row['configured']}")
    click.echo(f"enabled: {row['enabled']}")
    click.echo(f"recovery codes left: {row['recovery_codes_left']}")


@user.command("mfa-reset")
@click.argument("username")
def user_mfa_reset(username):
    """Reset MFA for a user (same as mfa-disable)."""
    from . import mfa
    if not mfa.reset_mfa(username, actor="admin-cli"):
        raise click.ClickException(f"MFA is not configured for {username}")
    click.echo(f"MFA reset for {username}")


# ---- namespace requests ----------------------------------------------------

@cli.group("namespace")
def namespace_group():
    """Request, approve, and provision team namespaces."""
    pass


@namespace_group.command("request")
@click.argument("group_name")
@click.argument("namespace")
@click.option("--cluster", default="", help="Target cluster context")
@click.option("--requester", default="cli", help="Requester username")
@click.option("--reason", default="", help="Request reason")
@click.option("--cpu", default="", help="CPU limit for this namespace")
@click.option("--memory", default="", help="Memory limit for this namespace")
@click.option("--storage", default="", help="Storage limit for this namespace")
def namespace_request(group_name, namespace, cluster, requester, reason,
                      cpu, memory, storage):
    """Submit a namespace request for a team."""
    from . import namespaces
    try:
        row = namespaces.request_namespace(
            group_name, namespace, cluster_name=cluster, requester=requester,
            reason=reason, cpu=cpu, memory=memory, storage=storage)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(namespaces.format_request(row))


@namespace_group.command("list")
@click.option("--status", default=None, help="Filter by status")
@click.option("--group", "group_name", default=None, help="Filter by group")
def namespace_list(status, group_name):
    """List namespace requests."""
    from . import namespaces
    rows = namespaces.list_requests(status=status, group=group_name)
    if not rows:
        click.echo("no namespace requests")
        return
    for row in rows:
        click.echo(namespaces.format_request(row))


@namespace_group.command("show")
@click.argument("req_id")
def namespace_show(req_id):
    """Show one namespace request."""
    from . import namespaces
    row = namespaces.get_request(req_id)
    if row is None:
        raise click.ClickException(f"namespace request not found: {req_id}")
    for key in ("id", "status", "group", "namespace", "cluster", "requester",
                "reviewer", "reason", "note", "cpu", "memory", "storage",
                "manifest_path"):
        click.echo(f"{key}: {row.get(key, '')}")


@namespace_group.command("approve")
@click.argument("req_id")
@click.option("--reviewer", default="cli", help="Reviewer name")
@click.option("--note", default="", help="Review note")
def namespace_approve(req_id, reviewer, note):
    """Approve a namespace request."""
    from . import namespaces
    try:
        row = namespaces.approve_request(req_id, reviewer=reviewer, note=note)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(namespaces.format_request(row))


@namespace_group.command("reject")
@click.argument("req_id")
@click.option("--reviewer", default="cli", help="Reviewer name")
@click.option("--note", default="", help="Reason")
def namespace_reject(req_id, reviewer, note):
    """Reject a namespace request."""
    from . import namespaces
    try:
        row = namespaces.reject_request(req_id, reviewer=reviewer, note=note)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(namespaces.format_request(row))


@namespace_group.command("provision")
@click.argument("req_id")
@click.option("--context", default=None, help="kubeconfig context for apply")
@click.option("--apply", is_flag=True, default=False,
              help="Run kubectl apply after writing the manifest")
def namespace_provision(req_id, context, apply):
    """Write the Namespace and ResourceQuota manifest for an approved request."""
    from . import namespaces
    try:
        row = namespaces.provision_request(req_id, context=context, apply=apply)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{row['id']} provisioned {row['group']}/{row['namespace']}")
    click.echo(f"manifest: {row['manifest_path']}")
    if row.get("applied") is not None:
        click.echo(f"applied: {row['applied']}")


# ---- team dashboard --------------------------------------------------------

@cli.command("dashboard")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
@click.option("--scan", is_flag=True, default=False,
              help="Run a fresh drift scan for each team workspace")
@click.option("--context", default=None, help="kubeconfig context for drift scans")
def dashboard_cmd(as_json, scan, context):
    """Show team quota use, pending approvals, and drift."""
    from . import dashboard
    import json as jsonmod
    if scan:
        from . import workspaces
        for group in workspaces.list_groups():
            try:
                dashboard.scan_team_drift(group["name"], context=context)
            except ValueError:
                pass
    data = dashboard.team_dashboard()
    if as_json:
        click.echo(jsonmod.dumps(data, indent=2))
    else:
        click.echo(dashboard.format_dashboard(data))


# ---- cluster and namespace permissions ------------------------------------

@cli.group()
def permission():
    """Set cluster and namespace access rules for users and groups."""
    pass


@permission.command("set")
@click.option("--user", "subject", default=None, help="Username")
@click.option("--group", "group_subject", default=None, help="Group name")
@click.option("--cluster", default="*", show_default=True, help="Cluster context or *")
@click.option("--namespace", default="*", show_default=True, help="Namespace or *")
@click.option("--access", type=click.Choice(["read", "write", "apply", "approve", "admin"]),
              default="read", show_default=True)
def permission_set(subject, group_subject, cluster, namespace, access):
    """Create or update one cluster/namespace permission rule."""
    from . import permissions
    if bool(subject) == bool(group_subject):
        raise click.ClickException("use exactly one of --user or --group")
    kind = "user" if subject else "group"
    name = subject or group_subject
    try:
        row = permissions.set_permission(name, cluster=cluster, namespace=namespace,
                                         access=access, subject_type=kind)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"{row['id']}  {row['subject_type']}:{row['subject']} "
               f"cluster={row['cluster']} namespace={row['namespace']} access={row['access']}")


@permission.command("list")
@click.option("--user", "subject", default=None, help="Filter by username")
@click.option("--group", "group_subject", default=None, help="Filter by group")
def permission_list(subject, group_subject):
    """List cluster/namespace permission rules."""
    from . import permissions
    rows = permissions.list_permissions(subject=subject, subject_type="user" if subject else None)
    if group_subject:
        rows = permissions.list_permissions(subject=group_subject, subject_type="group")
    click.echo(permissions.format_rules(rows))


@permission.command("remove")
@click.argument("permission_id")
def permission_remove(permission_id):
    """Remove one permission rule."""
    from . import permissions
    if not permissions.remove_permission(permission_id):
        raise click.ClickException(f"permission not found: {permission_id}")
    click.echo(f"removed {permission_id}")


@permission.command("check")
@click.argument("username")
@click.option("--cluster", default=None, help="Cluster context")
@click.option("--namespace", default=None, help="Namespace")
@click.option("--access", default="read", help="Needed access level")
def permission_check(username, cluster, namespace, access):
    """Check whether a user can access a cluster/namespace."""
    from . import permissions
    try:
        ok = permissions.check(username, cluster=cluster, namespace=namespace,
                               access=access)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    if ok:
        click.echo("allowed")
    else:
        click.echo("denied")
        raise SystemExit(1)


# ---- database migrations and backups --------------------------------------

@cli.group("db")
def db_group():
    """Run database migrations and backup or restore the database."""
    pass


@db_group.command("upgrade")
@click.option("--revision", default="head", show_default=True, help="Target revision")
def db_upgrade(revision):
    """Upgrade database tables with Alembic."""
    from . import migrationlib
    try:
        click.echo(migrationlib.upgrade(revision=revision))
    except Exception as exc:
        raise click.ClickException(str(exc))


@db_group.command("current")
@click.option("--history", "show_history", is_flag=True, default=False,
              help="Show migration history instead")
def db_current(show_history):
    """Show the current Alembic revision."""
    from . import migrationlib
    try:
        text = migrationlib.history() if show_history else migrationlib.current()
    except Exception as exc:
        raise click.ClickException(str(exc))
    click.echo(text or "no revision")


@db_group.command("backup")
@click.option("--dir", "backup_dir", default=None, type=click.Path(path_type=str),
              help="Backup folder (default: backup_dir)")
def db_backup_cmd(backup_dir):
    """Back up the SQLite or PostgreSQL database."""
    from . import dbbackup
    res = dbbackup.backup_database(backup_dir=backup_dir)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "backup failed")
    click.echo(f"{res['backend']} backup: {res['path']} ({res['bytes']} bytes)")


@db_group.command("backups")
@click.option("--dir", "backup_dir", default=None, type=click.Path(path_type=str))
def db_backups_cmd(backup_dir):
    """List database backups."""
    from . import dbbackup
    rows = dbbackup.list_database_backups(backup_dir=backup_dir)
    if not rows:
        click.echo("no database backups")
        return
    for row in rows:
        click.echo(f"{row['name']}  {row['size']} bytes  {row['path']}")


@db_group.command("restore")
@click.argument("archive", type=click.Path(path_type=str))
@click.option("--target", default=None, help="Target database path or name")
def db_restore(archive, target):
    """Restore a database backup. A safety copy is made first."""
    from . import dbbackup
    res = dbbackup.restore_database(archive, target=target)
    if not res.get("ok"):
        raise click.ClickException(res.get("error") or "restore failed")
    click.echo(f"restored {res['backend']} database: {res['path']}")
    if res.get("safety_backup"):
        click.echo(f"safety backup: {res['safety_backup']}")


@db_group.command("restore-test")
@click.argument("archive", type=click.Path(path_type=str))
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def db_restore_test(archive, as_json):
    """Restore a backup into a temp folder and check it."""
    from . import dbbackup
    import json as jsonmod
    res = dbbackup.test_restore_database(archive)
    if as_json:
        click.echo(jsonmod.dumps(res, indent=2))
    elif res.get("ok"):
        click.echo(f"restore test ok: {res.get('bytes', 0)} bytes, "
                   f"users={res.get('users', 0)} groups={res.get('groups', 0)}")
    else:
        click.echo(f"restore test failed: {res.get('error')}")
    if not res.get("ok"):
        raise SystemExit(1)


@cli.group("backup")
def backup_group():
    """Run or inspect scheduled database and file backups."""
    pass


@backup_group.command("run")
@click.option("--scheduled-only", is_flag=True, default=False,
              help="Run only when the schedule is due")
def backup_run(scheduled_only):
    """Run one database and file backup now."""
    from . import backupsched
    res = backupsched.run_scheduled(force=not scheduled_only)
    if res.get("skipped"):
        click.echo(f"skipped: {res.get('reason')}")
        return
    if not res.get("ok"):
        raise click.ClickException("; ".join(res.get("errors") or ["backup failed"]))
    click.echo(f"database: {(res.get('database') or {}).get('path')}")
    click.echo(f"files: {(res.get('files') or {}).get('path')}")


@backup_group.command("status")
@click.option("--json", "as_json", is_flag=True, default=False, help="Print JSON")
def backup_status(as_json):
    """Show scheduled backup settings and the last run."""
    from . import backupsched
    import json as jsonmod
    data = backupsched.status()
    if as_json:
        click.echo(jsonmod.dumps(data, indent=2))
    else:
        click.echo(backupsched.format_status(data))


@backup_group.command("list")
def backup_list():
    """List file backup archives."""
    from . import backup as backupmod
    from . import config as cfgmod
    directory = str(cfgmod.load_safe().get("backup_dir") or "backups")
    rows = backupmod.list_backups(directory)
    if not rows:
        click.echo("no file backups")
        return
    for row in rows:
        click.echo(f"{row['name']}  {row['size']} bytes  {row['path']}")


def main():
    cli()
