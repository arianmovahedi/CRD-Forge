"""User configuration for crdforge: reading, writing and editing config.toml."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys

from . import emit
from .imagepull import DEFAULT_IMAGES, DEFAULT_MIRRORS

APP_NAME = "crdforge"
FILE_NAME = "config.toml"

DEFAULTS = {
    "indent": 2,
    "save_dir": ".",
    "helm_dir": "helm-chart",
    "comments": True,
    "line_numbers": True,
    "wrap": 78,
    "refresh_dir": "src/bundled",
    "web_port": 8999,
    "kube_context": "",
    "helm_namespace": "default",
    "log_tail": 200,
    "server_dry_run": True,
    "backup_dir": "backups",
    "diagram_dir": "diagrams",
    "history_size": 200,
    "image_mirrors": list(DEFAULT_MIRRORS),
    "image_pull_images": list(DEFAULT_IMAGES),
    "image_namespace": "k8s.io",
    "image_source_registry": "registry.k8s.io",
    "image_registry_credentials": [],
    "image_pull_nodes": [],
    "image_pin_digest": False,
    "plugin_dir": "plugins",
    "profile_dir": "profiles",
    "report_dir": "reports",
    "changelog_size": 200,
    "wait_timeout": 60,
    "default_namespace": "",
    "editor": "",
    "auto_wait_ready": False,
    "drift_dir": "",
    "command_timeout": 30,
    "notify_webhook": "",
    "backup_keep": 20,
    "backup_schedule_hours": 0,
    "backup_include_db": True,
    "backup_include_files": True,
    "redact_on_export": True,
    "kubeconfig": "",
    "argocd_repo_url": "",
    "argocd_project": "default",
    "role": "",
    "users_db": "",
    "users_home": "",
    "auth_required": False,
    "storage_endpoint": "",
    "storage_region": "",
    "storage_bucket": "",
    "storage_prefix": "",
    "storage_access_key": "",
    "storage_secret_key": "",
    "storage_tool": "",
    "git_repo_url": "",
    "git_remote_name": "origin",
    "git_branch": "",
    "git_username": "",
    "git_token": "",
    "git_author_name": "",
    "git_author_email": "",
    "git_ssh_key_file": "",
    "git_auto_commit": False,
    "argocd_path": ".",
    "database_url": "",
    "workspaces_home": "",
    "policy_file": "",
    "policy_required_labels": "",
    "policy_allowed_registries": "",
    "policy_require_limits": False,
    "policy_deny_latest": False,
    "policy_require_non_root": False,
    "require_approval": False,
    "helm_registry": "",
    "helm_registry_username": "",
    "helm_registry_password": "",
    "jira_url": "",
    "jira_email": "",
    "jira_token": "",
    "jira_project": "",
    "jira_issue_type": "Task",
    "confluence_url": "",
    "confluence_email": "",
    "confluence_token": "",
    "confluence_space": "",
    "confluence_parent_id": "",
    "admin_host": "0.0.0.0",
    "admin_port": 8090,
    "admin_token_file": "",
    "separation_of_duties": True,
    "oidc_enabled": False,
    "oidc_issuer": "",
    "oidc_client_id": "",
    "oidc_client_secret": "",
    "oidc_scopes": "openid profile email groups",
    "oidc_username_claim": "preferred_username",
    "oidc_groups_claim": "groups",
    "oidc_redirect_uri": "",
    "oidc_auto_create": True,
    "oidc_verify_signature": True,
    "saml_enabled": False,
    "saml_idp_entity_id": "",
    "saml_sso_url": "",
    "saml_cert_file": "",
    "saml_sp_entity_id": "crdforge",
    "saml_acs_url": "",
    "saml_username_attr": "",
    "saml_groups_attr": "groups",
    "saml_auto_create": True,
    "saml_verify_signature": True,
    "sso_public_url": "",
    "sso_default_role": "developer",
    "sso_allowed_domains": "",
    "sso_sync_groups": True,
    "sso_group_auto_create": False,
    "sso_group_map": "",
    "mfa_issuer": "crdforge",
}

# key -> (type, min, max, description)
DOCS = {
    "indent": ("int", 1, 16, "spaces per indentation level (YAML output and editor Tab)"),
    "save_dir": ("str", None, None,
                 "directory for generated manifests ('.' = current directory)"),
    "helm_dir": ("str", None, None,
                 "directory/name of the generated Helm chart"),
    "comments": ("bool", None, None,
                 "include CRD documentation comments in generated manifests"),
    "line_numbers": ("bool", None, None,
                     "show line numbers in the TUI and web editors"),
    "wrap": ("int", 20, 500, "wrap width for comment and description text"),
    "refresh_dir": ("str", None, None,
                    "default output directory for 'crdforge refresh'"),
    "web_port": ("int", 1024, 65535,
                 "port for 'crdforge doc --web' (the local docs web page)"),
    "kube_context": ("str", None, None,
                     "kubeconfig context to use by default ('' = current context)"),
    "helm_namespace": ("str", None, None,
                       "namespace for helm apply when the release has none"),
    "log_tail": ("int", 10, 5000,
                 "number of log lines the log reader fetches per pod"),
    "server_dry_run": ("bool", None, None,
                       "run kubectl/helm server-side dry-run before apply"),
    "backup_dir": ("str", None, None,
                  "directory for backup archives (manifests, charts, node configs)"),
    "diagram_dir": ("str", None, None,
                    "directory for saved deployment diagrams (.png and .mmd)"),
    "history_size": ("int", 10, 5000,
                     "number of CLI commands kept in the command history"),
    "image_mirrors": ("list", None, None,
                     "mirror registries/repositories tried in order when pulling images"),
    "image_pull_images": ("list", None, None,
                         "image references the image puller pulls from mirrors and re-tags"),
    "image_namespace": ("str", None, None,
                       "containerd namespace for image pulls and tags (default k8s.io)"),
    "image_source_registry": ("str", None, None,
                             "source registry used for image names without a registry"),
    "image_registry_credentials": ("list", None, None,
                                  "mirror login entries as registry=user:password (kept in config.toml)"),
    "image_pull_nodes": ("list", None, None,
                        "nodes used for per-node image pulls over SSH"),
    "image_pin_digest": ("bool", None, None,
                         "also tag pulled images by digest when ctr reports one"),
    "plugin_dir": ("str", None, None,
                   "local folder for YAML/JSON/Python plugin actions"),
    "profile_dir": ("str", None, None,
                    "local folder for shareable config profiles"),
    "report_dir": ("str", None, None,
                   "folder for exported cluster reports"),
    "changelog_size": ("int", 10, 5000,
                      "number of apply entries kept in the local change log"),
    "wait_timeout": ("int", 1, 3600,
                     "seconds to wait for resources to become Ready after apply"),
    "default_namespace": ("str", None, None,
                          "namespace filled into metadata.namespace for new namespaced objects ('' = none)"),
    "editor": ("str", None, None,
               "command used to open a saved file in an external editor ('' = VISUAL/EDITOR)"),
    "auto_wait_ready": ("bool", None, None,
                        "open the Wait for ready screen automatically after a successful apply"),
    "drift_dir": ("str", None, None,
                  "folder used by the drift view ('' = save_dir)"),
    "command_timeout": ("int", 1, 3600,
                        "default timeout in seconds for kubectl and helm calls"),
    "notify_webhook": ("str", None, None,
                       "webhook URL for failure notices (Slack, Teams, Discord, or generic JSON)"),
    "backup_keep": ("int", 1, 1000,
                    "number of backup archives to keep in backup_dir"),
    "backup_schedule_hours": ("int", 0, 8760,
                              "hours between scheduled database and file backups (0 = off)"),
    "backup_include_db": ("bool", None, None,
                          "include a database backup in scheduled backups"),
    "backup_include_files": ("bool", None, None,
                             "include manifest and chart file archives in scheduled backups"),
    "redact_on_export": ("bool", None, None,
                         "mask Secret values in exported bundles and reports"),
    "kubeconfig": ("str", None, None,
                   "path to a kubeconfig file ('' = default KUBECONFIG)"),
    "argocd_repo_url": ("str", None, None,
                        "default Git repository URL for Argo CD export"),
    "argocd_project": ("str", None, None,
                       "default Argo CD project for exported Applications"),
    "role": ("str", None, None,
             "preset role: all, cluster_admin, sre, devops, or developer ('' = ask at startup)"),
    "users_db": ("str", None, None,
                 "SQLite user database path ('' = users.db next to config.toml)"),
    "users_home": ("str", None, None,
                   "base folder for private per-user homes ('' = users folder next to config.toml)"),
    "auth_required": ("bool", None, None,
                      "require web login for the editor and config pages"),
    "storage_endpoint": ("str", None, None,
                         "S3-compatible object storage endpoint URL"),
    "storage_region": ("str", None, None,
                       "object storage region (for example us-east-1)"),
    "storage_bucket": ("str", None, None,
                       "default object storage bucket or container"),
    "storage_prefix": ("str", None, None,
                       "default key prefix/folder inside the bucket"),
    "storage_access_key": ("str", None, None,
                           "object storage access key ID"),
    "storage_secret_key": ("str", None, None,
                           "object storage secret access key (kept in config.toml)"),
    "storage_tool": ("str", None, None,
                     "storage CLI to use: aws, mc, rclone, gsutil, or azcopy ('' = auto)"),
    "git_repo_url": ("str", None, None,
                     "Git repository URL used for manifest and chart versioning"),
    "git_remote_name": ("str", None, None,
                        "Git remote name for push (default origin)"),
    "git_branch": ("str", None, None,
                   "Git branch for commit/push ('' = current branch)"),
    "git_username": ("str", None, None,
                     "Git username or token user for HTTPS authentication"),
    "git_token": ("str", None, None,
                  "Git password or access token (kept in config.toml)"),
    "git_author_name": ("str", None, None,
                        "Git author name for automatic commits"),
    "git_author_email": ("str", None, None,
                         "Git author email for automatic commits"),
    "git_ssh_key_file": ("str", None, None,
                         "private SSH key path for Git remotes"),
    "git_auto_commit": ("bool", None, None,
                        "automatically commit and push after storage/upload saves"),
    "argocd_path": ("str", None, None,
                    "default path inside the Git repository for Argo CD export"),
    "database_url": ("str", None, None,
                     "database URL for SQLite or PostgreSQL ('' = users_db or users.db)"),
    "workspaces_home": ("str", None, None,
                        "base folder for team workspace folders"),
    "policy_file": ("str", None, None,
                    "JSON policy file used by 'crdforge policy'"),
    "policy_required_labels": ("str", None, None,
                               "comma-separated labels required by policy checks"),
    "policy_allowed_registries": ("str", None, None,
                                  "comma-separated allowed image registry prefixes"),
    "policy_require_limits": ("bool", None, None,
                              "require CPU and memory limits for every container"),
    "policy_deny_latest": ("bool", None, None,
                           "deny images with no tag or the latest tag"),
    "policy_require_non_root": ("bool", None, None,
                                "require runAsNonRoot for workloads"),
    "require_approval": ("bool", None, None,
                         "require an approved request before applying a manifest"),
    "helm_registry": ("str", None, None,
                      "OCI Helm chart registry, for example oci://registry.example.com/charts"),
    "helm_registry_username": ("str", None, None,
                               "username for Helm chart registry login"),
    "helm_registry_password": ("str", None, None,
                               "password or token for Helm chart registry login"),
    "jira_url": ("str", None, None,
                 "Jira base URL, for example https://company.atlassian.net"),
    "jira_email": ("str", None, None,
                   "Jira account email for REST API basic auth"),
    "jira_token": ("str", None, None,
                   "Jira API token (kept in config.toml and chart secrets)"),
    "jira_project": ("str", None, None,
                     "default Jira project key for exports"),
    "jira_issue_type": ("str", None, None,
                        "default Jira issue type for exports"),
    "confluence_url": ("str", None, None,
                       "Confluence base URL, for example https://company.atlassian.net/wiki"),
    "confluence_email": ("str", None, None,
                         "Confluence account email for REST API basic auth"),
    "confluence_token": ("str", None, None,
                         "Confluence API token (kept in config.toml and chart secrets)"),
    "confluence_space": ("str", None, None,
                         "default Confluence space key for exports"),
    "confluence_parent_id": ("str", None, None,
                             "optional parent page ID for exported Confluence pages"),
    "admin_host": ("str", None, None,
                   "bind address for the monitoring admin panel"),
    "admin_port": ("int", 1024, 65535,
                   "port for the monitoring admin panel"),
    "admin_token_file": ("str", None, None,
                         "file for the admin root token ('' = .admin_token next to the database)"),
    "separation_of_duties": ("bool", None, None,
                             "block a requester from approving their own change request"),
    "oidc_enabled": ("bool", None, None,
                     "enable OIDC login on the web login page"),
    "oidc_issuer": ("str", None, None,
                    "OIDC issuer URL, for example https://login.example.com/realms/main"),
    "oidc_client_id": ("str", None, None,
                       "OIDC client ID for the crdforge web app"),
    "oidc_client_secret": ("str", None, None,
                           "OIDC client secret (kept in config.toml or chart secrets)"),
    "oidc_scopes": ("str", None, None,
                    "space-separated OIDC scopes"),
    "oidc_username_claim": ("str", None, None,
                            "OIDC claim for the local username"),
    "oidc_groups_claim": ("str", None, None,
                          "OIDC claim with a list of group names"),
    "oidc_redirect_uri": ("str", None, None,
                          "OIDC callback URL ('' = sso_public_url + /auth/oidc/callback)"),
    "oidc_auto_create": ("bool", None, None,
                         "create a local user on the first OIDC login"),
    "oidc_verify_signature": ("bool", None, None,
                              "verify OIDC ID token signatures with the provider JWKS"),
    "saml_enabled": ("bool", None, None,
                     "enable SAML login on the web login page"),
    "saml_idp_entity_id": ("str", None, None,
                           "SAML identity provider entity ID"),
    "saml_sso_url": ("str", None, None,
                     "SAML identity provider SSO URL (HTTP-Redirect)"),
    "saml_cert_file": ("str", None, None,
                       "identity provider X.509 certificate file for SAML response checks"),
    "saml_sp_entity_id": ("str", None, None,
                          "SAML service provider entity ID (Issuer)"),
    "saml_acs_url": ("str", None, None,
                     "SAML assertion consumer URL ('' = sso_public_url + /auth/saml/acs)"),
    "saml_username_attr": ("str", None, None,
                           "SAML attribute for the local username ('' = NameID)"),
    "saml_groups_attr": ("str", None, None,
                         "SAML attribute with group names"),
    "saml_auto_create": ("bool", None, None,
                         "create a local user on the first SAML login"),
    "saml_verify_signature": ("bool", None, None,
                              "verify the SAML response signature when saml_cert_file is set"),
    "sso_public_url": ("str", None, None,
                       "public base URL for SSO callbacks ('' = request host)"),
    "sso_default_role": ("str", None, None,
                         "role for a user created by SSO login"),
    "sso_allowed_domains": ("str", None, None,
                            "comma-separated email domains allowed for SSO login"),
    "sso_sync_groups": ("bool", None, None,
                        "add SSO users to local groups that match their SSO groups"),
    "sso_group_auto_create": ("bool", None, None,
                              "create missing local groups from SSO claims"),
    "sso_group_map": ("str", None, None,
                      "SSO group mapping rules as claim=group pairs separated by commas"),
    "mfa_issuer": ("str", None, None,
                   "issuer label shown in authenticator apps for local MFA"),
}

_current = dict(DEFAULTS)


class ConfigError(Exception):
    pass


def config_path() -> str:
    override = os.environ.get("CRDFORGE_CONFIG")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".config", APP_NAME, FILE_NAME)


def _toml_str(s: str) -> str:
    import json
    return json.dumps(s)


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        import json
        return json.dumps([str(x) for x in v])
    return _toml_str(str(v))


def dump(cfg: dict | None = None) -> str:
    """Render the configuration as TOML, with comments."""
    if cfg is None:
        cfg = dict(_current)
    lines = ["# crdforge configuration file", ""]
    for key, (kind, lo, hi, desc) in DOCS.items():
        val = cfg.get(key, DEFAULTS[key])
        lines.append(f"# {desc}")
        if kind == "int" and lo is not None:
            lines.append(f"# range: {lo}..{hi}")
        lines.append(f"{key} = {_toml_value(val)}")
        lines.append("")
    return "\n".join(lines)


def _parse(text: str) -> dict:
    try:
        import tomllib
    except ImportError:  # Python < 3.11
        return _mini_parse(text)
    try:
        return tomllib.loads(text)
    except Exception as e:
        raise ConfigError(str(e))


def _mini_parse(text: str) -> dict:
    """Small fallback parser for flat scalar TOML values."""
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().strip('"')
        val = val.strip()
        if val.startswith("["):
            try:
                import json
                parsed = json.loads(val)
                if isinstance(parsed, list):
                    out[key] = [str(x) for x in parsed]
                    continue
            except Exception:
                pass
        if val.startswith(('"', "'")) and val.endswith(('"', "'")) and len(val) >= 2:
            out[key] = val[1:-1]
        elif val in ("true", "false"):
            out[key] = val == "true"
        else:
            try:
                out[key] = int(val)
            except ValueError:
                out[key] = val
    return out


def _clean(raw: dict) -> dict:
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    for key, (kind, lo, hi, _desc) in DOCS.items():
        if key not in raw:
            continue
        val = raw[key]
        if kind == "list":
            if isinstance(val, (list, tuple)):
                cfg[key] = [str(x).strip() for x in val if str(x).strip()]
            continue
        if kind == "bool":
            if isinstance(val, bool):
                cfg[key] = val
        elif kind == "int":
            if isinstance(val, int) and not isinstance(val, bool):
                if lo is not None and (val < lo or val > hi):
                    val = min(max(val, lo), hi)
                cfg[key] = val
        else:
            if isinstance(val, str) and val != "":
                cfg[key] = val
    return cfg


_ENV_MAP = {
    "CRDFORGE_LINE_NUMBERS": "line_numbers",
    "CRDFORGE_DATABASE_URL": "database_url",
    "CRDFORGE_DB": "users_db",
    "CRDFORGE_GIT_USERNAME": "git_username",
    "CRDFORGE_GIT_TOKEN": "git_token",
    "CRDFORGE_GIT_AUTHOR_NAME": "git_author_name",
    "CRDFORGE_GIT_AUTHOR_EMAIL": "git_author_email",
    "CRDFORGE_GIT_REPO_URL": "git_repo_url",
    "CRDFORGE_STORAGE_ENDPOINT": "storage_endpoint",
    "CRDFORGE_STORAGE_BUCKET": "storage_bucket",
    "CRDFORGE_STORAGE_PREFIX": "storage_prefix",
    "CRDFORGE_STORAGE_ACCESS_KEY": "storage_access_key",
    "CRDFORGE_STORAGE_SECRET_KEY": "storage_secret_key",
    "CRDFORGE_HELM_REGISTRY": "helm_registry",
    "CRDFORGE_HELM_REGISTRY_USERNAME": "helm_registry_username",
    "CRDFORGE_HELM_REGISTRY_PASSWORD": "helm_registry_password",
    "CRDFORGE_JIRA_URL": "jira_url",
    "CRDFORGE_JIRA_EMAIL": "jira_email",
    "CRDFORGE_JIRA_TOKEN": "jira_token",
    "CRDFORGE_JIRA_PROJECT": "jira_project",
    "CRDFORGE_CONFLUENCE_URL": "confluence_url",
    "CRDFORGE_CONFLUENCE_EMAIL": "confluence_email",
    "CRDFORGE_CONFLUENCE_TOKEN": "confluence_token",
    "CRDFORGE_CONFLUENCE_SPACE": "confluence_space",
    "CRDFORGE_CONFLUENCE_PARENT_ID": "confluence_parent_id",
    "CRDFORGE_ADMIN_PORT": "admin_port",
    "CRDFORGE_ADMIN_HOST": "admin_host",
    "CRDFORGE_ADMIN_TOKEN_FILE": "admin_token_file",
    "CRDFORGE_WORKSPACES_HOME": "workspaces_home",
    "CRDFORGE_SEPARATION_OF_DUTIES": "separation_of_duties",
    "CRDFORGE_OIDC_ENABLED": "oidc_enabled",
    "CRDFORGE_OIDC_ISSUER": "oidc_issuer",
    "CRDFORGE_OIDC_CLIENT_ID": "oidc_client_id",
    "CRDFORGE_OIDC_CLIENT_SECRET": "oidc_client_secret",
    "CRDFORGE_OIDC_SCOPES": "oidc_scopes",
    "CRDFORGE_OIDC_USERNAME_CLAIM": "oidc_username_claim",
    "CRDFORGE_OIDC_GROUPS_CLAIM": "oidc_groups_claim",
    "CRDFORGE_OIDC_REDIRECT_URI": "oidc_redirect_uri",
    "CRDFORGE_OIDC_AUTO_CREATE": "oidc_auto_create",
    "CRDFORGE_OIDC_VERIFY_SIGNATURE": "oidc_verify_signature",
    "CRDFORGE_SAML_ENABLED": "saml_enabled",
    "CRDFORGE_SAML_IDP_ENTITY_ID": "saml_idp_entity_id",
    "CRDFORGE_SAML_SSO_URL": "saml_sso_url",
    "CRDFORGE_SAML_CERT_FILE": "saml_cert_file",
    "CRDFORGE_SAML_SP_ENTITY_ID": "saml_sp_entity_id",
    "CRDFORGE_SAML_ACS_URL": "saml_acs_url",
    "CRDFORGE_SAML_USERNAME_ATTR": "saml_username_attr",
    "CRDFORGE_SAML_GROUPS_ATTR": "saml_groups_attr",
    "CRDFORGE_SAML_AUTO_CREATE": "saml_auto_create",
    "CRDFORGE_SAML_VERIFY_SIGNATURE": "saml_verify_signature",
    "CRDFORGE_SSO_PUBLIC_URL": "sso_public_url",
    "CRDFORGE_SSO_DEFAULT_ROLE": "sso_default_role",
    "CRDFORGE_SSO_ALLOWED_DOMAINS": "sso_allowed_domains",
    "CRDFORGE_SSO_SYNC_GROUPS": "sso_sync_groups",
    "CRDFORGE_SSO_GROUP_AUTO_CREATE": "sso_group_auto_create",
    "CRDFORGE_SSO_GROUP_MAP": "sso_group_map",
    "CRDFORGE_MFA_ISSUER": "mfa_issuer",
    "CRDFORGE_BACKUP_SCHEDULE_HOURS": "backup_schedule_hours",
    "CRDFORGE_BACKUP_INCLUDE_DB": "backup_include_db",
    "CRDFORGE_BACKUP_INCLUDE_FILES": "backup_include_files",
    "AWS_ACCESS_KEY_ID": "storage_access_key",
    "AWS_SECRET_ACCESS_KEY": "storage_secret_key",
}

_BOOL_KEYS = {
    "line_numbers",
    "separation_of_duties", "oidc_enabled", "oidc_auto_create",
    "oidc_verify_signature", "saml_enabled", "saml_auto_create",
    "saml_verify_signature", "sso_sync_groups", "sso_group_auto_create",
    "backup_include_db", "backup_include_files",
}


def _apply_env(cfg: dict) -> dict:
    for env, key in _ENV_MAP.items():
        val = os.environ.get(env)
        if val is None or val == "":
            continue
        if key in ("admin_port", "backup_schedule_hours"):
            try:
                cfg[key] = int(val)
            except ValueError:
                pass
        elif key in _BOOL_KEYS:
            cfg[key] = str(val).strip().lower() in ("1", "true", "yes", "on")
        else:
            cfg[key] = val
    return cfg


def load() -> dict:
    """Read config.toml, merge with defaults, validate and apply it."""
    global _current
    path = config_path()
    raw = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as e:
            raise ConfigError(str(e))
        raw = _parse(text)
    cfg = _apply_env(_clean(raw))
    _current = cfg
    emit.set_format(indent=cfg["indent"], wrap=cfg["wrap"])
    return cfg


def clean_dict(raw: dict) -> dict:
    """Validate and merge a raw TOML mapping with defaults."""
    return _clean(raw)


def parse_text(text: str) -> dict:
    """Parse and validate TOML text without writing config.toml."""
    return _clean(_parse(text or ""))


def load_safe() -> dict:
    try:
        return load()
    except ConfigError:
        global _current
        _current = _apply_env(dict(DEFAULTS))
        emit.set_format(indent=DEFAULTS["indent"], wrap=DEFAULTS["wrap"])
        return dict(_current)


def get(key: str):
    val = _current.get(key, DEFAULTS[key])
    return list(val) if isinstance(val, list) else val


def set_values(changes: dict) -> dict:
    """Update config keys, write config.toml and return the new config."""
    global _current
    cfg = load_safe()
    merged = dict(cfg)
    merged.update(changes)
    cleaned = _clean(merged)
    path = config_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(dump(cleaned))
    _current = cleaned
    return cleaned


def ensure_file() -> str:
    """Create config.toml with defaults if it does not exist yet."""
    path = config_path()
    if not os.path.exists(path):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(dump(dict(DEFAULTS)))
        except OSError as e:
            raise ConfigError(str(e))
    return path


def editor_command() -> list:
    """Return the external editor command prefix (without the file path)."""
    editor = str(_current.get("editor") or "").strip()
    if not editor:
        editor = (os.environ.get("VISUAL") or os.environ.get("EDITOR") or "").strip()
    if editor:
        try:
            return shlex.split(editor)
        except ValueError:
            return [editor]
    if sys.platform == "win32":
        return ["notepad"]
    for cand in ("nano", "vi", "vim"):
        exe = shutil.which(cand)
        if exe:
            return [exe]
    return ["vi"]


def edit() -> None:
    """Open config.toml in the user's editor, creating it first if needed."""
    path = ensure_file()
    cmd = editor_command() + [path]
    try:
        subprocess.call(cmd)
    except OSError as e:
        raise ConfigError(f"could not start editor: {e}")
    try:
        load()
    except ConfigError as e:
        raise ConfigError(f"config.toml has an error: {e}")
