"""Command-builder specs for CLI tools beyond kubectl.

Each tool is a :class:`crdforge_py.kubectl.ToolSpec` plugged into the same
wizard state, renderer, copy, and run pipeline as the kubectl builder.
"""
from __future__ import annotations

from .kubectl import ActionDef, FlagDef, FlagKind, ToolSpec, flag_plain_value


# ---- flag and action helpers ---------------------------------------------

def _text(id, label, help, *, required=False, equals=False, tokens=False,
          multiline=False):
    return FlagDef(id, label, help, FlagKind("text", multiline=multiline),
                   equals=equals, required=required, tokens=tokens)


def _pos(id, label, help, *, required=False, tokens=False, multiline=False):
    return FlagDef(id, label, help, FlagKind("text", multiline=multiline),
                   positional=True, required=required, tokens=tokens)


def _toggle(id, label, help, default_on=False):
    return FlagDef(id, label, help, FlagKind("toggle"), default_on=default_on)


def _choice(id, label, help, values, *, equals=False, required=False):
    return FlagDef(id, label, help, FlagKind("choice", values=list(values)),
                   equals=equals, required=required)


def _action(id, label, blurb, word, flags=(), binary=""):
    return ActionDef(id, label, blurb, word, binary=binary)


def _collect(key, title, binary, raw_actions, summary, blurb, command,
             custom_ids=()):
    """Build a ToolSpec from ``(ActionDef, [FlagDef, ...])`` pairs."""
    actions = [a for a, _ in raw_actions]
    if key == "cnpg":
        actions = [
            ActionDef(
                a.action, a.label, a.blurb,
                ("cnpg " + a.word).strip() if a.word else "cnpg",
                binary=a.binary or "kubectl",
            )
            for a in actions
        ]
    flags_by_action = {a.action: list(flags) for a, flags in raw_actions}
    custom = set(custom_ids)

    def pipeline(a):
        if a in custom:
            return ["action", "custom", "review"]
        return ["action", "flags", "extra", "review"]

    return ToolSpec(
        key=key,
        title=title,
        binary=binary,
        actions=actions,
        flags_by_action=flags_by_action,
        pipeline_for=pipeline,
        warnings_for=_warnings,
        summary=summary,
        blurb=blurb,
        command=command,
    )


def _warnings(s):
    out = []
    a = s.action
    if not a:
        return out
    for i, d in enumerate(s.flags_for_action(a)):
        if not d.required:
            continue
        v = s.flag_values[i] if i < len(s.flag_values) else None
        if flag_plain_value(v) is None:
            label = d.label.strip("<>")
            out.append(f"{label} is required — {d.help}")
    return out


# ---- Cilium ---------------------------------------------------------------

def _cilium_actions():
    status_flags = [
        _toggle("verbose", "--verbose", "show detailed status for all components"),
        _toggle("all_addresses", "--all-addresses", "show all addresses, not just the primary one"),
        _toggle("all_health", "--all-health", "show health for all Cilium pods"),
        _toggle("brief", "--brief", "show a brief summary"),
        _choice("output", "-o", "output format", ["json", "jsonpath"]),
    ]
    endpoint_flags = [
        _choice("output", "-o", "output format", ["json", "jsonpath"]),
        _text("labels", "--labels", "only show endpoints matching these labels"),
    ]
    service_flags = [
        _choice("output", "-o", "output format", ["json", "jsonpath"]),
        _toggle("all_clusters", "--all-clusters", "show services from all clusters"),
        _toggle("clustermesh", "--clustermesh", "show clustermesh services"),
    ]
    hubble_flags = [
        _text("from_pod", "--from-pod", "filter flows by source pod name"),
        _text("to_pod", "--to-pod", "filter flows by destination pod name"),
        _text("namespace", "--namespace", "filter flows by namespace (repeatable)"),
        _toggle("follow", "--follow", "follow the flow stream"),
        _text("last", "--last", "show only the last N flows"),
        _text("protocol", "--protocol", "filter by protocol, e.g. tcp, udp, http"),
        _choice("verdict", "--verdict", "filter by verdict", ["FORWARDED", "DROPPED", "ERROR"]),
        _text("type", "--type", "filter by flow type"),
    ]
    return [
        (_action("status", "status", "show Cilium agent and operator status", "status"), status_flags),
        (_action("version", "version", "show client and server versions", "version"), [
            _toggle("client", "--client", "show only the client version"),
            _toggle("server", "--server", "show only the server version"),
        ]),
        (_action("config_view", "config view", "show the agent or operator configuration", "config view"), [
            _choice("output", "-o", "output format", ["json", "yaml"]),
        ]),
        (_action("endpoint_list", "endpoint list", "list all local Cilium endpoints", "endpoint list"), endpoint_flags),
        (_action("endpoint_get", "endpoint get", "show one endpoint by ID", "endpoint get"), [
            _pos("id", "<id>", "endpoint ID, e.g. 123", required=True),
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("endpoint_health", "endpoint health", "show endpoint health", "endpoint health"), [
            _pos("id", "<id>", "optional endpoint ID", required=False),
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("endpoint_events", "endpoint events", "watch endpoint change events", "endpoint events"), [
            _toggle("follow", "--follow", "keep watching for changes"),
        ]),
        (_action("service_list", "service list", "list services programmed in the datapath", "service list"), service_flags),
        (_action("service_get", "service get", "show one service by ID", "service get"), [
            _pos("id", "<id>", "service ID", required=True),
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("policy_get", "policy get", "show the policy map of a Cilium endpoint", "policy get"), [
            _text("labels", "--labels", "select endpoints by labels"),
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("policy_trace", "policy trace", "trace policy verdicts from source to destination", "policy trace"), [
            _pos("src", "<src>", "source identity, CIDR, or label, e.g. 10.0.0.1", required=True),
            _pos("dst", "<dst>", "destination identity, CIDR, or label, e.g. 10.0.0.2", required=True),
            _text("dport", "--dport", "destination port, e.g. 80"),
            _choice("protocol", "--protocol", "transport protocol", ["tcp", "udp", "icmp", "any"]),
        ]),
        (_action("identity_list", "identity list", "list security identities", "identity list"), [
            _text("labels", "--labels", "filter identities by labels"),
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("identity_get", "identity get", "show one security identity", "identity get"), [
            _pos("id", "<id>", "identity ID", required=True),
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("ip_list", "ip list", "list IP addresses managed by Cilium", "ip list"), [
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("node_list", "node list", "list Cilium nodes", "node list"), [
            _choice("output", "-o", "output format", ["json", "jsonpath"]),
        ]),
        (_action("bgp_peers", "bgp peers", "show BGP peering state", "bgp peers"), [
            _choice("output", "-o", "output format", ["json"]),
            _text("state", "--state", "filter peers by BGP state, e.g. established"),
        ]),
        (_action("bgp_routes", "bgp routes advertised", "show advertised BGP routes", "bgp routes advertised"), [
            _text("neighbor", "--neighbor", "neighbor IP address"),
            _choice("family", "--family", "address family", ["ipv4", "ipv6"]),
            _choice("output", "-o", "output format", ["json"]),
        ]),
        (_action("encrypt_status", "encrypt status", "show IPsec/WireGuard encryption status", "encrypt status"), [
            _choice("output", "-o", "output format", ["json"]),
        ]),
        (_action("clustermesh_status", "clustermesh status", "show ClusterMesh connection status", "clustermesh status"), [
            _choice("output", "-o", "output format", ["json"]),
        ]),
        (_action("hubble_status", "hubble status", "show Hubble observer status", "hubble status"), [
            _choice("output", "-o", "output format", ["json"]),
        ]),
        (_action("hubble_observe", "hubble observe", "observe flows from Hubble", "hubble observe"), hubble_flags),
        (_action("hubble_enable", "hubble enable", "enable Hubble in the cluster", "hubble enable"), [
            _toggle("ui", "--ui", "deploy the Hubble UI"),
            _toggle("relay", "--relay", "deploy the Hubble Relay"),
            _toggle("create", "--create", "create the Cilium configuration if missing"),
            _toggle("wait", "--wait", "wait for Hubble to become ready"),
        ]),
        (_action("hubble_disable", "hubble disable", "disable Hubble in the cluster", "hubble disable"), []),
        (_action("monitor", "monitor", "monitor datapath events", "monitor"), [
            _toggle("verbose", "--verbose", "show verbose event details"),
            _text("type", "--type", "event types, e.g. drop,trace"),
            _text("from", "--from", "filter by source identity or endpoint"),
            _text("to", "--to", "filter by destination identity or endpoint"),
        ]),
        (_action("debuginfo", "debuginfo", "collect troubleshooting information", "debuginfo"), [
            _text("output", "--output", "archive path for the collected debug info"),
        ]),
        (_action("custom", "custom…", "type any cilium command tail", ""), []),
    ]


# ---- Vault ----------------------------------------------------------------

def _vault_common():
    return [
        _text("address", "-address", "Vault server address, e.g. https://127.0.0.1:8200", equals=True),
        _text("namespace", "-namespace", "Vault Enterprise namespace", equals=True),
        _toggle("tls_skip_verify", "-tls-skip-verify", "do not verify the server TLS certificate"),
        _choice("format", "-format", "output format", ["table", "json", "yaml", "raw"], equals=True),
    ]


def _vault_actions():
    common = _vault_common

    def base(*extra):
        return common() + list(extra)

    return [
        (_action("status", "status", "show seal and cluster status", "status"), base()),
        (_action("login", "login", "authenticate to Vault and cache a token", "login"), base(
            _text("method", "-method", "auth method, e.g. userpass, token, kubernetes", equals=True),
            _pos("args", "<key=value…>", "auth method arguments, e.g. username=alice password=secret", tokens=True),
            _toggle("no_print", "-no-print", "do not print the token to stdout"),
            _toggle("no_store", "-no-store", "do not persist the token in the token helper"),
        )),
        (_action("kv_get", "kv get", "read a secret from the KV secrets engine", "kv get"), base(
            _pos("path", "<path>", "secret path, e.g. secret/app or app with -mount=secret", required=True),
            _text("mount", "-mount", "KV mount path (default secret)", equals=True),
            _text("field", "-field", "print only one field", equals=True),
            _text("version", "-version", "secret version to read", equals=True),
        )),
        (_action("kv_put", "kv put", "write a new version of a KV secret", "kv put"), base(
            _pos("path", "<path>", "secret path, e.g. secret/app", required=True),
            _pos("data", "<key=value…>", "secret data as key=value pairs", required=True, tokens=True),
            _text("mount", "-mount", "KV mount path (default secret)", equals=True),
            _text("cas", "-cas", "check-and-set version", equals=True),
        )),
        (_action("kv_patch", "kv patch", "patch selected fields of a KV secret", "kv patch"), base(
            _pos("path", "<path>", "secret path", required=True),
            _pos("data", "<key=value…>", "fields to patch as key=value pairs", required=True, tokens=True),
            _text("mount", "-mount", "KV mount path (default secret)", equals=True),
            _text("cas", "-cas", "check-and-set version", equals=True),
        )),
        (_action("kv_delete", "kv delete", "soft-delete a KV secret version", "kv delete"), base(
            _pos("path", "<path>", "secret path", required=True),
            _text("versions", "-versions", "comma-separated versions to delete"),
            _toggle("destroy", "-destroy", "permanently destroy the version instead of soft-deleting"),
        )),
        (_action("kv_list", "kv list", "list keys under a KV path", "kv list"), base(
            _pos("path", "<path>", "secret path", required=True),
            _text("mount", "-mount", "KV mount path (default secret)", equals=True),
        )),
        (_action("kv_metadata_get", "kv metadata get", "show KV secret metadata", "kv metadata get"), base(
            _pos("path", "<path>", "secret path", required=True),
        )),
        (_action("kv_rollback", "kv rollback", "roll a KV secret back to a version", "kv rollback"), base(
            _pos("path", "<path>", "secret path", required=True),
            _text("version", "-version", "version to roll back to", equals=True, required=True),
            _text("mount", "-mount", "KV mount path (default secret)", equals=True),
        )),
        (_action("kv_enable_versioning", "kv enable-versioning", "enable versioning on a KV mount", "kv enable-versioning"), base(
            _pos("path", "<mount>", "KV mount path", required=True),
        )),
        (_action("secrets_list", "secrets list", "list enabled secrets engines", "secrets list"), base(
            _toggle("detailed", "-detailed", "show detailed mount information"),
        )),
        (_action("secrets_enable", "secrets enable", "enable a secrets engine", "secrets enable"), base(
            _pos("type", "<type>", "engine type, e.g. kv, transit, database", required=True),
            _text("path", "-path", "mount path (default: engine type)", equals=True),
            _text("description", "-description", "mount description", equals=True),
            _text("version", "-version", "engine version, e.g. 2 for KV", equals=True),
        )),
        (_action("secrets_disable", "secrets disable", "disable a secrets engine", "secrets disable"), base(
            _pos("path", "<path>", "mount path", required=True),
        )),
        (_action("secrets_tune", "secrets tune", "tune a secrets engine mount", "secrets tune"), base(
            _pos("path", "<path>", "mount path", required=True),
            _text("default_lease_ttl", "-default-lease-ttl", "default lease TTL, e.g. 1h"),
            _text("max_lease_ttl", "-max-lease-ttl", "maximum lease TTL, e.g. 24h"),
            _text("description", "-description", "mount description"),
        )),
        (_action("auth_list", "auth list", "list enabled auth methods", "auth list"), base(
            _toggle("detailed", "-detailed", "show detailed auth mount information"),
        )),
        (_action("auth_enable", "auth enable", "enable an auth method", "auth enable"), base(
            _pos("type", "<type>", "auth method type, e.g. userpass, kubernetes, approle", required=True),
            _text("path", "-path", "mount path (default: method type)", equals=True),
            _text("description", "-description", "mount description", equals=True),
            _text("default_lease_ttl", "-default-lease-ttl", "default token lease TTL, e.g. 1h"),
            _text("max_lease_ttl", "-max-lease-ttl", "maximum token lease TTL, e.g. 24h"),
        )),
        (_action("auth_disable", "auth disable", "disable an auth method", "auth disable"), base(
            _pos("path", "<path>", "auth method mount path", required=True),
        )),
        (_action("policy_list", "policy list", "list ACL policies", "policy list"), base()),
        (_action("policy_read", "policy read", "print an ACL policy", "policy read"), base(
            _pos("name", "<name>", "policy name", required=True),
        )),
        (_action("policy_write", "policy write", "create or replace an ACL policy", "policy write"), base(
            _pos("name", "<name>", "policy name", required=True),
            _pos("policy_file", "<file>", "path to a .hcl policy file", required=True),
        )),
        (_action("policy_delete", "policy delete", "delete an ACL policy", "policy delete"), base(
            _pos("name", "<name>", "policy name", required=True),
        )),
        (_action("token_create", "token create", "create a new token", "token create"), base(
            _text("policy", "-policy", "policy name (may be repeated)"),
            _text("ttl", "-ttl", "token TTL, e.g. 1h"),
            _text("period", "-period", "periodic token period, e.g. 24h"),
            _text("display_name", "-display-name", "display name for the token"),
            _toggle("orphan", "-orphan", "create an orphan token with no parent"),
            _toggle("renewable", "-renewable", "make the token renewable"),
        )),
        (_action("token_lookup", "token lookup", "show token details", "token lookup"), base(
            _pos("token", "<token>", "token or accessor value (empty uses the current token)", tokens=True),
            _text("accessor", "-accessor", "look up by accessor instead of token", equals=True),
        )),
        (_action("token_revoke", "token revoke", "revoke a token or its accessor", "token revoke"), base(
            _pos("token", "<token>", "token or accessor value", tokens=True),
            _text("accessor", "-accessor", "revoke by accessor instead of token", equals=True),
            _choice("mode", "-mode", "revocation mode", ["orphan", "path", "tree"], equals=True),
        )),
        (_action("operator_init", "operator init", "initialize a new Vault server", "operator init"), base(
            _text("key_shares", "-key-shares", "number of unseal key shares (default 5)"),
            _text("key_threshold", "-key-threshold", "number of shares required to unseal (default 3)"),
            _text("recovery_shares", "-recovery-shares", "number of recovery key shares (auto-unseal)"),
            _text("recovery_threshold", "-recovery-threshold", "recovery shares required (auto-unseal)"),
        )),
        (_action("operator_unseal", "operator unseal", "unseal a Vault server with a key", "operator unseal"), base(
            _pos("key", "<key>", "unseal key (empty prompts interactively)"),
        )),
        (_action("operator_seal", "operator seal", "seal a Vault server", "operator seal"), base()),
        (_action("operator_step_down", "operator step-down", "force the active node to step down", "operator step-down"), base()),
        (_action("server", "server", "start a Vault dev or configured server", "server"), base(
            _toggle("dev", "-dev", "run a dev server with an in-memory store"),
            _text("dev_root_token_id", "-dev-root-token-id", "root token for dev mode", equals=True),
            _text("dev_listen_address", "-dev-listen-address", "dev listen address, e.g. 127.0.0.1:8200", equals=True),
            _text("config", "-config", "path to a Vault server config file", equals=True),
            _choice("log_level", "-log-level", "log verbosity", ["trace", "debug", "info", "warn", "error"], equals=True),
        )),
        (_action("read", "read", "read any Vault path", "read"), base(
            _pos("path", "<path>", "API path, e.g. secret/data/app", required=True),
        )),
        (_action("write", "write", "write data to any Vault path", "write"), base(
            _pos("path", "<path>", "API path", required=True),
            _pos("data", "<key=value…>", "data as key=value pairs", tokens=True),
        )),
        (_action("delete", "delete", "delete data at any Vault path", "delete"), base(
            _pos("path", "<path>", "API path", required=True),
        )),
        (_action("list", "list", "list keys at any Vault path", "list"), base(
            _pos("path", "<path>", "API path", required=True),
        )),
        (_action("custom", "custom…", "type any vault command tail", ""), []),
    ]


# ---- CloudNativePG --------------------------------------------------------

def _cnpg_ns_verbose():
    return [
        _text("namespace", "-n", "namespace of the cluster (defaults to current context)"),
        _toggle("verbose", "-v", "show verbose output"),
    ]


def _cnpg_actions():
    ns = lambda: [_text("namespace", "-n", "namespace of the cluster")]
    cluster = lambda help="PostgreSQL cluster name": _pos("cluster", "<cluster>", help, required=True)
    return [
        (_action("status", "status", "show cluster status and topology", "status"), _cnpg_ns_verbose() + [
            cluster(),
            _toggle("tree", "-t", "show the cluster topology as a tree"),
        ]),
        (_action("install", "install", "install the CloudNativePG operator", "install"), ns() + [
            _toggle("dry_run", "--dry-run", "print the manifests without applying them"),
            _text("version", "--version", "operator image tag/version to install"),
        ]),
        (_action("uninstall", "uninstall", "uninstall the CloudNativePG operator", "uninstall"), ns() + [
            _toggle("dry_run", "--dry-run", "print what would be deleted without deleting it"),
        ]),
        (_action("backup", "backup", "request an on-demand backup", "backup"), ns() + [
            cluster(),
            _text("name", "--name", "backup name (defaults to a generated name)"),
            _choice("method", "--method", "backup method", ["barmanObjectStore", "volumeSnapshot"]),
        ]),
        (_action("restore", "restore", "restore a cluster from a backup", "restore"), ns() + [
            cluster(),
            _text("backup", "--backup", "backup name to restore from", required=True),
            _text("source_cluster", "--cluster", "source cluster name"),
        ]),
        (_action("restart", "restart", "restart all cluster instances", "restart"), ns() + [cluster()]),
        (_action("reload", "reload", "reload cluster configuration", "reload"), ns() + [cluster()]),
        (_action("hibernate", "hibernate", "hibernate a cluster", "hibernate"), ns() + [cluster()]),
        (_action("unhibernate", "unhibernate", "resume a hibernated cluster", "unhibernate"), ns() + [cluster()]),
        (_action("promote", "promote", "promote a replica to primary", "promote"), ns() + [
            cluster(),
            _pos("instance", "<instance>", "replica pod name to promote (optional)"),
            _toggle("dry_run", "--dry-run", "show what would happen without changing the cluster"),
        ]),
        (_action("destroy", "destroy", "destroy a cluster and its resources", "destroy"), ns() + [
            cluster(),
            _toggle("yes", "--yes", "confirm destruction without prompting"),
        ]),
        (_action("logs", "logs", "stream logs from a cluster pod", "logs"), ns() + [
            cluster(),
            _pos("pod", "<pod>", "cluster instance pod suffix, e.g. 1 (optional)"),
            _text("container", "-c", "container name (default postgres)"),
            _toggle("follow", "-f", "follow the log stream"),
            _text("tail", "--tail", "number of lines from the end, e.g. 100"),
        ]),
        (_action("psql", "psql", "run psql against a cluster", "psql"), ns() + [
            cluster(),
            _pos("instance", "<instance>", "cluster instance pod suffix, e.g. 1 (optional)"),
            _text("database", "-d", "database name"),
            _text("username", "-U", "PostgreSQL user name"),
        ]),
        (_action("pgbench", "pgbench", "run a pgbench job against a cluster", "pgbench"), ns() + [
            cluster(),
            _text("name", "--name", "pgbench job name"),
            _text("database", "--database", "database name"),
            _text("client", "--client", "number of clients"),
            _text("jobs", "--jobs", "number of worker threads"),
            _text("time", "--time", "run time in seconds"),
            _toggle("dry_run", "--dry-run", "print the job manifest without applying it"),
        ]),
        (_action("report", "report", "generate a cluster diagnostic report", "report"), ns() + [
            cluster(),
            _text("name", "--name", "report name"),
            _text("output", "--output", "directory to write the report into"),
        ]),
        (_action("maintenance_set", "maintenance set", "place a cluster in maintenance mode", "maintenance set"), ns() + [
            cluster(),
            _text("phase", "--phase", "maintenance phase, e.g. imminent"),
            _text("reason", "--reason", "reason for maintenance"),
            _toggle("force", "--force", "force the maintenance mode change"),
        ]),
        (_action("maintenance_unset", "maintenance unset", "remove maintenance mode from a cluster", "maintenance unset"), ns() + [
            cluster(),
            _toggle("force", "--force", "force the maintenance mode change"),
        ]),
        (_action("certificate", "certificate", "generate a client certificate for a cluster", "certificate"), ns() + [
            cluster(),
            _text("name", "--name", "certificate name"),
            _text("output", "--output", "output directory for generated files"),
        ]),
        (_action("custom", "custom…", "type any kubectl cnpg command tail", ""), []),
    ]


# ---- Argo (Argo CD + Rollouts) -------------------------------------------

def _argo_actions():
    ns = lambda: [_text("namespace", "-n", "namespace (defaults to current context)")]
    app_name = lambda: _pos("app", "<app>", "Argo CD application name", required=True)
    rollout_name = lambda: _pos("rollout", "<rollout>", "Rollout resource name", required=True)
    grpc = lambda: [_toggle("grpc_web", "--grpc-web", "use the gRPC-web API")]
    out_choice = lambda: _choice("output", "-o", "output format", ["yaml", "json", "wide", "tree"])
    return [
        (_action("version", "version", "print the Argo CD CLI version", "version", binary="argocd"), [
            _toggle("client", "--client", "show only the client version"),
            _toggle("short", "--short", "print a short version"),
        ]),
        (_action("login", "login", "log in to an Argo CD server", "login", binary="argocd"), [
            _pos("server", "<server>", "Argo CD server address", required=True),
            _text("username", "--username", "username"),
            _text("password", "--password", "password"),
            _toggle("sso", "--sso", "use single sign-on"),
            _toggle("grpc_web", "--grpc-web", "use the gRPC-web API"),
            _toggle("insecure", "--insecure", "skip TLS verification"),
            _toggle("plaintext", "--plaintext", "use an insecure HTTP connection"),
        ]),
        (_action("logout", "logout", "log out of an Argo CD server", "logout", binary="argocd"), [
            _pos("server", "<server>", "Argo CD server address (optional)"),
        ]),
        (_action("context", "context", "switch or list Argo CD contexts", "context", binary="argocd"), [
            _pos("context", "<context>", "context name to switch to"),
            _toggle("delete", "--delete", "delete the named context"),
        ]),
        (_action("app_list", "app list", "list Argo CD applications", "app list", binary="argocd"), grpc() + [
            out_choice(),
            _text("project", "--project", "filter by project name"),
            _text("selector", "--selector", "filter by label selector"),
            _text("repo", "--repo", "filter by repository URL"),
        ]),
        (_action("app_get", "app get", "show one Argo CD application", "app get", binary="argocd"), grpc() + [
            app_name(),
            out_choice(),
            _toggle("refresh", "--refresh", "refresh application data from git"),
            _toggle("hard_refresh", "--hard-refresh", "hard-refresh application data"),
            _text("app_namespace", "--app-namespace", "namespace where the Application object lives"),
        ]),
        (_action("app_diff", "app diff", "show diff between live state and desired state", "app diff", binary="argocd"), grpc() + [
            app_name(),
            _toggle("refresh", "--refresh", "refresh application data from git"),
            _toggle("hard_refresh", "--hard-refresh", "hard-refresh application data"),
            _text("revision", "--revision", "compare against a specific revision"),
            _text("local", "--local", "path to a local manifest to compare"),
            _text("app_namespace", "--app-namespace", "namespace of the Application object"),
        ]),
        (_action("app_sync", "app sync", "sync an Argo CD application", "app sync", binary="argocd"), grpc() + [
            app_name(),
            _text("revision", "--revision", "git revision to sync"),
            _toggle("prune", "--prune", "prune resources missing from git"),
            _toggle("dry_run", "--dry-run", "show what would be synced without applying"),
            _toggle("force", "--force", "force apply conflicting resources"),
            _toggle("async", "--async", "do not wait for sync completion"),
            _text("timeout", "--timeout", "sync timeout in seconds"),
            _text("resource", "--resource", "sync only this resource, e.g. apps:Deployment:web"),
            _text("app_namespace", "--app-namespace", "namespace of the Application object"),
        ]),
        (_action("app_wait", "app wait", "wait for an application to reach a state", "app wait", binary="argocd"), grpc() + [
            app_name(),
            _text("timeout", "--timeout", "wait timeout in seconds"),
            _toggle("health", "--health", "wait for healthy health status"),
            _toggle("operation", "--operation", "wait for the current operation to finish"),
            _toggle("sync", "--sync", "wait for synced sync status"),
        ]),
        (_action("app_delete", "app delete", "delete an Argo CD application", "app delete", binary="argocd"), grpc() + [
            app_name(),
            _toggle("cascade", "--cascade", "delete application resources too"),
            _choice("propagation_policy", "--propagation-policy", "cascade deletion propagation policy",
                    ["foreground", "background", "orphan"]),
            _toggle("yes", "--yes", "skip confirmation"),
            _text("app_namespace", "--app-namespace", "namespace of the Application object"),
        ]),
        (_action("app_rollback", "app rollback", "roll back an application to a revision", "app rollback", binary="argocd"), grpc() + [
            app_name(),
            _text("revision", "--revision", "revision to roll back to", required=True),
            _toggle("prune", "--prune", "prune resources missing from the target revision"),
            _text("timeout", "--timeout", "rollback timeout in seconds"),
            _text("app_namespace", "--app-namespace", "namespace of the Application object"),
        ]),
        (_action("app_history", "app history", "show deployment history", "app history", binary="argocd"), grpc() + [
            app_name(),
            _text("revision", "--revision", "show one revision's details"),
            _text("app_namespace", "--app-namespace", "namespace of the Application object"),
        ]),
        (_action("app_logs", "app logs", "show logs of an application workload", "app logs", binary="argocd"), grpc() + [
            app_name(),
            _text("container", "--container", "container name"),
            _toggle("follow", "--follow", "follow the log stream"),
            _text("tail", "--tail", "number of lines from the end"),
            _text("since_seconds", "--since-seconds", "only show logs newer than N seconds"),
            _text("group", "--group", "workload group (kind:name)"),
        ]),
        (_action("app_terminate_op", "app terminate-op", "terminate a running sync operation", "app terminate-op", binary="argocd"), grpc() + [
            app_name(),
            _text("app_namespace", "--app-namespace", "namespace of the Application object"),
        ]),
        (_action("app_create", "app create", "create an Argo CD application", "app create", binary="argocd"), grpc() + [
            _pos("app", "<app>", "application name", required=True),
            _text("repo", "--repo", "git repository URL", required=True),
            _text("path", "--path", "path within the repository"),
            _text("revision", "--revision", "target git revision (default HEAD)"),
            _text("dest_server", "--dest-server", "destination cluster API server URL"),
            _text("dest_namespace", "--dest-namespace", "destination namespace"),
            _text("project", "--project", "Argo CD project (default default)"),
            _choice("sync_policy", "--sync-policy", "automated sync policy", ["automated", "none"]),
            _toggle("auto_prune", "--auto-prune", "prune resources missing from git when auto-syncing"),
            _toggle("self_heal", "--self-heal", "re-sync when live state drifts"),
            _text("app_namespace", "--app-namespace", "namespace to create the Application in"),
        ]),
        (_action("cluster_list", "cluster list", "list registered clusters", "cluster list", binary="argocd"), grpc() + [
            out_choice(),
        ]),
        (_action("cluster_add", "cluster add", "register a kubeconfig context as a cluster", "cluster add", binary="argocd"), grpc() + [
            _pos("context", "<context>", "kubeconfig context name", required=True),
            _text("name", "--name", "cluster name inside Argo CD"),
            _text("namespace", "--namespace", "namespace for Argo CD management resources"),
            _text("kubeconfig", "--kubeconfig", "path to the kubeconfig file"),
        ]),
        (_action("cluster_rm", "cluster rm", "remove a registered cluster", "cluster rm", binary="argocd"), grpc() + [
            _pos("server", "<server>", "cluster server URL", required=True),
        ]),
        (_action("repo_list", "repo list", "list configured repositories", "repo list", binary="argocd"), grpc() + [
            out_choice(),
        ]),
        (_action("repo_add", "repo add", "add a git or Helm repository", "repo add", binary="argocd"), grpc() + [
            _pos("url", "<url>", "repository URL", required=True),
            _text("name", "--name", "repository name"),
            _choice("type", "--type", "repository type", ["git", "helm"]),
            _text("username", "--username", "repository username"),
            _text("password", "--password", "repository password or token"),
            _text("ssh_private_key_path", "--ssh-private-key-path", "path to an SSH private key"),
            _toggle("insecure_skip_tls", "--insecure-skip-server-verification", "skip TLS verification"),
        ]),
        (_action("repo_rm", "repo rm", "remove a repository", "repo rm", binary="argocd"), grpc() + [
            _pos("url", "<url>", "repository URL", required=True),
        ]),
        (_action("proj_list", "proj list", "list Argo CD projects", "proj list", binary="argocd"), grpc() + [
            out_choice(),
        ]),
        (_action("proj_create", "proj create", "create an Argo CD project", "proj create", binary="argocd"), grpc() + [
            _pos("name", "<name>", "project name", required=True),
            _text("description", "--description", "project description"),
            _text("src", "--src", "allowed source repo (may be repeated)"),
            _text("dest", "--dest", "allowed destination server/namespace"),
            _text("dest_namespace", "--dest-namespace", "allowed destination namespace"),
        ]),
        (_action("rollouts_list", "rollouts list", "list Argo Rollouts resources",
                 "argo rollouts list", binary="kubectl"), ns() + [
            _toggle("all_namespaces", "-A", "list rollouts in all namespaces"),
            _choice("output", "-o", "output format", ["wide", "json", "yaml"]),
        ]),
        (_action("rollouts_get", "rollouts get", "show a rollout and its revision history",
                 "argo rollouts get rollout", binary="kubectl"), ns() + [
            rollout_name(),
            _toggle("watch", "--watch", "watch the rollout until it changes or finishes"),
            _text("revision", "--revision", "show details for one revision"),
        ]),
        (_action("rollouts_status", "rollouts status", "show or watch a rollout's status",
                 "argo rollouts status", binary="kubectl"), ns() + [
            rollout_name(),
            _toggle("watch", "--watch", "watch until the rollout completes"),
            _text("timeout", "--timeout", "maximum time to watch, e.g. 5m"),
        ]),
        (_action("rollouts_promote", "rollouts promote", "promote a paused rollout",
                 "argo rollouts promote", binary="kubectl"), ns() + [
            rollout_name(),
            _toggle("full", "--full", "promote all remaining steps at once"),
        ]),
        (_action("rollouts_abort", "rollouts abort", "abort a rollout", "argo rollouts abort",
                 binary="kubectl"), ns() + [rollout_name()]),
        (_action("rollouts_retry", "rollouts retry", "retry a failed or aborted rollout",
                 "argo rollouts retry", binary="kubectl"), ns() + [
            rollout_name(),
            _toggle("restart", "--restart", "restart the current step before retrying"),
        ]),
        (_action("rollouts_undo", "rollouts undo", "roll back a rollout to a revision",
                 "argo rollouts undo", binary="kubectl"), ns() + [
            rollout_name(),
            _text("to_revision", "--to-revision", "revision to roll back to", equals=True),
        ]),
        (_action("rollouts_restart", "rollouts restart", "restart a rollout",
                 "argo rollouts restart", binary="kubectl"), ns() + [rollout_name()]),
        (_action("rollouts_set_image", "rollouts set image", "update a container image on a rollout",
                 "argo rollouts set image", binary="kubectl"), ns() + [
            rollout_name(),
            _pos("image", "<container>=<image>", "container image assignment, e.g. web=nginx:1.25", required=True, tokens=True),
        ]),
        (_action("rollouts_dashboard", "rollouts dashboard", "open the Argo Rollouts dashboard",
                 "argo rollouts dashboard", binary="kubectl"), [
            _text("port", "--port", "local dashboard port (default 3100)"),
            _text("address", "--address", "local address to bind"),
        ]),
        (_action("rollouts_version", "rollouts version", "print the Argo Rollouts plugin version",
                 "argo rollouts version", binary="kubectl"), []),
        (_action("custom_argocd", "argocd custom…", "type any argocd command tail", "",
                 binary="argocd"), []),
        (_action("custom_rollouts", "rollouts custom…",
                 "type a tail after kubectl, e.g. argo rollouts status my-rollout", "",
                 binary="kubectl"), []),
    ]



# ---- Longhorn -------------------------------------------------------------

def _lh_common():
    return [
        _text("image", "--image", "image containing longhornctl (e.g. longhornio/longhornctl:v0.30.0)"),
        _text("image_pull_secret", "--image-pull-secret", "secret with registry credentials for pulling images"),
        _text("image_registry", "--image-registry", "registry to apply to all images"),
        _text("kubeconfig", "--kubeconfig", "kubeconfig path (defaults to $KUBECONFIG or ~/.kube/config)"),
        _choice("log_level", "-l", "log level", ["trace", "debug", "info", "warn", "error", "fatal", "panic"]),
        _text("namespace", "--namespace", "namespace to run DaemonSet pods (default longhorn-system)"),
        _text("node_selector", "--node-selector", "comma-separated key=value pairs to select nodes"),
        _text("tolerations", "--tolerations", "semicolon-separated tolerations, e.g. key=NoSchedule"),
    ]


def _longhorn_actions():
    common = _lh_common

    def check_preflight():
        return common() + [
            _toggle("enable_spdk", "--enable-spdk", "check SPDK required packages, modules, and setup"),
            _text("huge_page_size", "--huge-page-size", "huge page size in MiB (default 2048)"),
            _text("userspace_driver", "--userspace-driver", "userspace I/O driver for SPDK"),
        ]

    def install_preflight():
        return common() + [
            _text("allow_pci", "--allow-pci", "comma-separated list of allowed PCI devices (default none)"),
            _text("driver_override", "--driver-override", "override the default driver for PCI devices"),
            _toggle("enable_spdk", "--enable-spdk", "install SPDK required packages, modules, and setup"),
            _text("huge_page_size", "--huge-page-size", "huge page size in MiB (default 2048)"),
            _text("operating_system", "--operating-system", 'specify the operating system ("", cos)'),
            _toggle("restart_kubelet", "--restart-kubelet", "restart the kubelet service to apply changes"),
            _text("restart_kubelet_window", "--restart-kubelet-window", "randomized restart window (e.g. 10s, 2m)"),
            _text("spdk_options", "--spdk-options", "comma-separated KEY=VALUE environment variables for SPDK"),
            _toggle("update_packages", "--update-packages", "update packages before installing required dependencies", default_on=True),
        ]

    def get_replica():
        return common() + [
            _choice("data_engine", "--data-engine", "data engine of the replicas", ["v1", "v2"]),
            _text("data_dir", "--data-dir", "Longhorn data directory (default /var/lib/longhorn)"),
            _text("name", "--name", "replica data directory or replica name"),
            _text("volume_name", "--volume-name", "volume name to filter replicas by"),
        ]

    def checksum_volume():
        return common() + [
            _toggle("all", "--all", "apply to all volumes"),
            _text("name", "--name", "Longhorn volume name"),
            _text("node_id", "--node-id", "node to compute snapshots for all volumes on"),
        ]

    def diagnose():
        return common() + [
            _choice("output", "-o", "output format", ["yaml", "json"]),
        ]

    def export_replica():
        return common() + [
            _choice("data_engine", "--data-engine", "data engine of the replica", ["v1", "v2"]),
            _text("data_dir", "--data-dir", "Longhorn data directory (default /var/lib/longhorn)"),
            _text("engine_image", "--engine-image", "engine image to use for the v1 replica"),
            _text("name", "--name", "replica data directory or replica name"),
            _text("target_dir", "--target-dir", "target directory on the host machine"),
        ]

    def trim_volume():
        return common() + [
            _text("name", "--name", "Longhorn volume name to trim"),
        ]

    return [
        (_action("check_preflight", "check preflight", "run a preflight check for Longhorn", "check preflight"), check_preflight()),
        (_action("install_preflight", "install preflight", "install the packages Longhorn needs to run", "install preflight"), install_preflight()),
        (_action("install_preflight_stop", "install preflight stop", "stop the preflight installer", "install preflight stop"), []),
        (_action("get_replica", "get replica", "retrieve Longhorn replica information", "get replica"), get_replica()),
        (_action("checksum_volume", "checksum volume", "trigger on-demand snapshot checksum calculation for a volume", "checksum volume"), checksum_volume()),
        (_action("diagnose", "diagnose", "diagnose the health of the Longhorn system", "diagnose"), diagnose()),
        (_action("export_replica", "export replica", "export data from a Longhorn replica", "export replica"), export_replica()),
        (_action("export_replica_stop", "export replica stop", "stop the replica export process", "export replica stop"), []),
        (_action("trim_volume", "trim volume", "trim a Longhorn volume", "trim volume"), trim_volume()),
        (_action("version", "version", "print the longhornctl version", "version"), []),
        (_action("custom", "custom…", "type any longhornctl command tail", ""), []),
    ]


# ---- Velero ----------------------------------------------------------------

def _velero_actions():
    def out_choice():
        return [_choice("output", "-o", "output format", ["plaintext", "json"])]

    def sel_flags():
        return [_text("selector", "--selector", "label selector, e.g. app=nginx")]

    def names_flag():
        return [_pos("names", "<name>…", "resource names")]

    def details_flags():
        return [_toggle("details", "--details", "display additional detail")]

    def backup_create_flags():
        return ([_text("from_schedule", "--from-schedule", "backup from this schedule name")]
                + sel_flags()
                + [_toggle("include_namespaces", "--include-namespaces", "include all namespaces"),
                   _toggle("exclude_namespaces", "--exclude-namespaces", "exclude namespaces"),
                   _toggle("include_cluster_scoped_resources", "--include-cluster-scoped-resources", "include cluster-scoped resources"),
                   _text("storage_location", "--storage-location", "backup storage location name"),
                   ] + out_choice())

    def restore_create_flags():
        return ([_text("from_backup", "--from-backup", "backup name to restore from")]
                + [_text("from_schedule", "--from-schedule", "restore from this schedule name")]
                + sel_flags()
                + [_toggle("allow_existing_volume_mismatch", "--allow-existing-volume-mismatch", "allow restoring over existing volume data")]
                + out_choice())

    def schedule_create_flags():
        return [_pos("schedule", "<cron>", "cron schedule, e.g. '*/5 * * * *'")] + [
            _toggle("paused", "--paused", "create the schedule in paused state")]

    def plugin_add_flags():
        return [
            _pos("image", "<image>", "plugin image"),
            _text("image_pull_policy", "--image-pull-policy", "imagePullPolicy (Always, Never, or IfNotPresent)"),
        ]

    return [
        (_action("version", "version", "print the velero version", "version"), []),
        (_action("install", "install", "install the velero CLI and plugins", "install"), []),
        (_action("uninstall", "uninstall", "uninstall the velero CLI and plugins", "uninstall"), []),
        (_action("get", "get", "list Velero resources, one per line", "get"), sel_flags() + out_choice()),
        (_action("describe", "describe", "detailed view of matching Velero resources", "describe"), sel_flags() + out_choice() + details_flags()),
        (_action("delete", "delete", "delete Velero resources by name", "delete"), names_flag()),
        (_action("backup_create", "backup create", "create a backup", "backup create"), backup_create_flags()),
        (_action("backup_get", "backup get", "get backups", "backup get"), sel_flags() + out_choice()),
        (_action("backup_delete", "backup delete", "delete backups by name", "backup delete"), names_flag()),
        (_action("backup_describe", "backup describe", "describe backups", "backup describe"), sel_flags() + out_choice() + details_flags()),
        (_action("restore_create", "restore create", "create a restore from a backup or schedule", "restore create"), restore_create_flags()),
        (_action("restore_get", "restore get", "get restores", "restore get"), sel_flags() + out_choice()),
        (_action("restore_delete", "restore delete", "delete restores by name", "restore delete"), names_flag()),
        (_action("restore_describe", "restore describe", "describe restores", "restore describe"), sel_flags() + out_choice() + details_flags()),
        (_action("schedule_create", "schedule create", "create a schedule", "schedule create"), schedule_create_flags()),
        (_action("schedule_get", "schedule get", "get schedules", "schedule get"), sel_flags() + out_choice()),
        (_action("schedule_delete", "schedule delete", "delete schedules by name", "schedule delete"), names_flag()),
        (_action("schedule_describe", "schedule describe", "describe schedules", "schedule describe"), sel_flags() + out_choice()),
        (_action("backup_location_get", "backup-location get", "get backup storage locations", "backup-location get"), sel_flags() + out_choice()),
        (_action("snapshot_location_get", "snapshot-location get", "get volume snapshot locations", "snapshot-location get"), sel_flags() + out_choice()),
        (_action("plugin_add", "plugin add", "add a plugin image", "plugin add"), plugin_add_flags()),
        (_action("plugin_remove", "plugin remove", "remove a plugin image", "plugin remove"), [_pos("image", "<image>", "plugin image")]),
        (_action("plugin_get", "plugin get", "get plugin information", "plugin get"), []),
        (_action("repo_get", "repo get", "get Velero repository information", "repo get"), sel_flags() + out_choice()),
        (_action("custom", "custom…", "type any velero command tail", ""), []),
    ]

# ---- containerd (ctr) ------------------------------------------------------

def _ctr_actions():
    def base(*extra):
        return [
            _text("address", "--address", "containerd socket address (default /run/containerd/containerd.sock)"),
            _text("namespace", "--namespace", "containerd namespace, e.g. k8s.io"),
            _toggle("debug", "--debug", "enable debug output"),
            _text("timeout", "--timeout", "command timeout, e.g. 10s"),
        ] + list(extra)

    return [
        (_action("version", "version", "print the ctr client and server versions", "version"), base()),
        (_action("namespaces_list", "namespaces list", "list containerd namespaces", "namespaces list"), base(
            _toggle("quiet", "--quiet", "print only namespace names"),
        )),
        (_action("namespaces_create", "namespaces create", "create a containerd namespace", "namespaces create"), base(
            _pos("name", "<name>", "namespace name, e.g. k8s.io", required=True),
        )),
        (_action("namespaces_remove", "namespaces remove", "remove a containerd namespace", "namespaces remove"), base(
            _pos("names", "<name>…", "namespace names to remove", required=True, tokens=True),
        )),
        (_action("containers_list", "containers list", "list containers in the namespace", "containers list"), base(
            _toggle("quiet", "--quiet", "print only container IDs"),
        )),
        (_action("containers_info", "containers info", "show details of one container", "containers info"), base(
            _pos("id", "<container>", "container ID or name", required=True),
        )),
        (_action("containers_remove", "containers remove", "delete one or more containers", "containers remove"), base(
            _pos("ids", "<container>…", "container IDs or names", required=True, tokens=True),
            _toggle("force", "--force", "force delete running containers"),
        )),
        (_action("containers_task_exec", "containers task exec", "run a process inside a running container", "tasks exec"), base(
            _pos("container", "<container>", "running container ID or name", required=True),
            _pos("command", "<command>…", "command and arguments to run", required=True, tokens=True),
            _toggle("tty", "-t", "allocate a TTY"),
            _choice("exec_id", "--exec-id", "exec process ID", ["exec1", "exec2"]),
        )),
        (_action("images_list", "images list", "list images in the namespace", "images list"), base(
            _toggle("quiet", "--quiet", "print only image references"),
        )),
        (_action("images_pull", "images pull", "pull an image from a registry", "images pull"), base(
            _pos("ref", "<image>", "image reference, e.g. docker.io/library/nginx:latest", required=True),
            _text("platform", "--platform", "platform to pull, e.g. linux/amd64"),
            _toggle("all_platforms", "--all-platforms", "pull all platforms"),
            _text("user", "--user", "registry credentials as user[:password]"),
        )),
        (_action("images_push", "images push", "push an image to a registry", "images push"), base(
            _pos("ref", "<image>", "image reference to push", required=True),
            _text("platform", "--platform", "platform to push"),
            _text("user", "--user", "registry credentials as user[:password]"),
        )),
        (_action("images_inspect", "images inspect", "show metadata of an image", "images inspect"), base(
            _pos("target", "<image>", "image reference", required=True),
        )),
        (_action("images_remove", "images remove", "delete one or more images", "images remove"), base(
            _pos("refs", "<image>…", "image references", required=True, tokens=True),
            _toggle("force", "--force", "remove the image even if in use"),
        )),
        (_action("images_tag", "images tag", "tag an image reference", "images tag"), base(
            _pos("source", "<source>", "existing image reference", required=True),
            _pos("target", "<target>", "new image reference", required=True),
        )),
        (_action("images_export", "images export", "export an image to a tar archive", "images export"), base(
            _pos("output", "<out.tar>", "output tar archive path", required=True),
            _pos("image", "<image>", "image reference to export", required=True),
            _text("platform", "--platform", "platform to export, e.g. linux/amd64"),
        )),
        (_action("images_import", "images import", "import an image from a tar archive", "images import"), base(
            _pos("input", "<in.tar>", "tar archive to import", required=True),
            _text("base_name", "--base-name", "name prefix for imported images"),
        )),
        (_action("run", "run", "create and start a container from an image", "run"), base(
            _pos("image", "<image>", "image reference", required=True),
            _pos("container", "<container>", "container name", required=True),
            _pos("command", "<command>…", "optional command and arguments", tokens=True),
            _toggle("rm", "--rm", "delete the container when it exits"),
            _text("env", "--env", "environment variable as KEY=VALUE"),
            _text("mount", "--mount", "mount spec, e.g. type=bind,src=/host,dst=/ctr"),
            _toggle("net_host", "--net-host", "use the host network namespace"),
        )),
        (_action("tasks_list", "tasks list", "list running tasks", "tasks list"), base(
            _toggle("quiet", "--quiet", "print only task IDs"),
        )),
        (_action("tasks_kill", "tasks kill", "kill a running task", "tasks kill"), base(
            _pos("container", "<container>", "container ID or name", required=True),
            _text("signal", "--signal", "signal to send (default SIGTERM)"),
            _toggle("all", "--all", "kill all tasks in the namespace"),
        )),
        (_action("tasks_pause", "tasks pause", "pause a running task", "tasks pause"), base(
            _pos("container", "<container>", "container ID or name", required=True),
        )),
        (_action("tasks_resume", "tasks resume", "resume a paused task", "tasks resume"), base(
            _pos("container", "<container>", "container ID or name", required=True),
        )),
        (_action("tasks_remove", "tasks remove", "delete a task", "tasks remove"), base(
            _pos("containers", "<container>…", "container IDs or names", required=True, tokens=True),
            _toggle("force", "--force", "force remove the task"),
        )),
        (_action("snapshots_list", "snapshots list", "list snapshots for a snapshotter", "snapshots list"), base(
            _text("snapshotter", "--snapshotter", "snapshotter name, e.g. overlayfs"),
        )),
        (_action("plugins_list", "plugins list", "list containerd plugins", "plugins list"), base(
            _toggle("quiet", "--quiet", "print only plugin IDs"),
        )),
        (_action("content_list", "content list", "list content blobs in the store", "content list"), base()),
        (_action("custom", "custom…", "type any ctr command tail", "", binary="ctr"), []),
    ]


def _flatten(items):
    out = []
    for item in items:
        if isinstance(item, (list, tuple)):
            out.extend(item)
        else:
            out.append(item)
    return out


# ---- etcdctl --------------------------------------------------------------

def _etcdctl_actions():
    def base(*extra):
        return [
            _text("endpoints", "--endpoints", "etcd endpoints, comma separated", equals=True),
            _text("cacert", "--cacert", "CA certificate file", equals=True),
            _text("cert", "--cert", "client certificate file", equals=True),
            _text("key_file", "--key", "client key file", equals=True),
            _text("user", "--user", "username[:password]", equals=True),
            _toggle("insecure_skip_verify", "--insecure-skip-tls-verify", "skip TLS certificate verification"),
            _text("dial_timeout", "--dial-timeout", "dial timeout, e.g. 5s", equals=True),
        ] + _flatten(extra)

    out_choice = lambda: [_choice("write_out", "-w", "output format", ["simple", "table", "json", "fields"], equals=True)]

    return [
        (_action("version", "version", "print the etcdctl version", "version"), base()),
        (_action("endpoint_health", "endpoint health", "check the health of each endpoint", "endpoint health"), base()),
        (_action("endpoint_status", "endpoint status", "show leader, raft term, and version of each endpoint", "endpoint status"), base(out_choice())),
        (_action("member_list", "member list", "list etcd cluster members", "member list"), base(out_choice())),
        (_action("member_add", "member add", "add a new member to the cluster", "member add"), base(
            _pos("peer_urls", "<peer-urls…>", "peer URLs of the new member", required=True, tokens=True),
        )),
        (_action("member_remove", "member remove", "remove a member from the cluster", "member remove"), base(
            _pos("id", "<member-id>", "member ID to remove", required=True),
        )),
        (_action("member_update", "member update", "update a member's peer URLs", "member update"), base(
            _pos("id", "<member-id>", "member ID to update", required=True),
            _pos("peer_urls", "<peer-urls…>", "new peer URLs", required=True, tokens=True),
        )),
        (_action("put", "put", "set the value of a key", "put"), base(
            _pos("key", "<key>", "key to set", required=True),
            _pos("value", "<value>", "value to store", required=True),
            _text("lease", "--lease", "lease ID to attach", equals=True),
            _toggle("prev_kv", "--prev-kv", "print the previous key-value pair"),
        )),
        (_action("get", "get", "read a key or a range of keys", "get"), base(
            _pos("key", "<key>", "key to read", required=True),
            _toggle("prefix", "--prefix", "read all keys with this prefix"),
            _toggle("from_key", "--from-key", "read all keys greater than or equal to the key"),
            _toggle("keys_only", "--keys-only", "print only the keys"),
            _text("limit", "--limit", "maximum number of keys"),
            _text("revision", "--rev", "read at this revision", equals=True),
            _text("sort_by", "--sort-by", "sort by key, version, create, or modify", equals=True),
            out_choice(),
        )),
        (_action("del", "del", "remove keys", "del"), base(
            _pos("key", "<key>", "key to delete", required=True),
            _toggle("prefix", "--prefix", "delete all keys with this prefix"),
            _toggle("prev_kv", "--prev-kv", "print the deleted key-value pairs"),
        )),
        (_action("watch", "watch", "watch a key for changes (streams until Ctrl-C)", "watch"), base(
            _pos("key", "<key>", "key to watch", required=True),
            _toggle("prefix", "--prefix", "watch all keys with this prefix"),
            _toggle("prev_kv", "--prev-kv", "print the previous key-value pair"),
        )),
        (_action("lease_grant", "lease grant", "create a lease with a TTL in seconds", "lease grant"), base(
            _pos("ttl", "<ttl>", "lease time to live in seconds", required=True),
        )),
        (_action("lease_list", "lease list", "list all leases", "lease list"), base()),
        (_action("lease_revoke", "lease revoke", "revoke a lease and delete its keys", "lease revoke"), base(
            _pos("id", "<lease-id>", "lease ID as 64-bit hex", required=True),
        )),
        (_action("lease_timetolive", "lease timetolive", "show remaining TTL and attached keys", "lease timetolive"), base(
            _pos("id", "<lease-id>", "lease ID as 64-bit hex", required=True),
            _toggle("keys", "--keys", "list keys attached to the lease"),
        )),
        (_action("snapshot_save", "snapshot save", "save a database snapshot to a file", "snapshot save"), base(
            _pos("filename", "<filename>", "output snapshot file", required=True),
        )),
        (_action("snapshot_status", "snapshot status", "show the status of a snapshot file", "snapshot status"), base(
            _pos("filename", "<filename>", "snapshot file to inspect", required=True),
            out_choice(),
        )),
        (_action("snapshot_restore", "snapshot restore", "restore a snapshot into a data directory", "snapshot restore"), base(
            _pos("filename", "<filename>", "snapshot file to restore", required=True),
            _text("data_dir", "--data-dir", "etcd data directory", equals=True),
            _text("wal_dir", "--wal-dir", "etcd WAL directory", equals=True),
            _toggle("skip_hash_check", "--skip-hash-check", "skip snapshot integrity check"),
        )),
        (_action("compact", "compact", "compact the event history before a revision", "compact"), base(
            _pos("revision", "<revision>", "revision to compact", required=True),
            _toggle("physical", "--physical", "wait until compaction is physically applied"),
        )),
        (_action("defrag", "defrag", "defragment each endpoint's database", "defrag"), base(
            _text("cluster", "--cluster", "use all members from the cluster", equals=True),
        )),
        (_action("alarm_list", "alarm list", "list active alarms", "alarm list"), base()),
        (_action("alarm_disarm", "alarm disarm", "disarm active alarms", "alarm disarm"), base()),
        (_action("check_perf", "check perf", "check etcd performance for a load profile", "check perf"), base(
            _text("load", "--load", "load profile: s, m, l, xl", equals=True),
            _text("prefix", "--prefix", "key prefix for the test keys", equals=True),
        )),
        (_action("custom", "custom…", "type any etcdctl command tail", "", binary="etcdctl"), []),
    ]


# ---- crictl ----------------------------------------------------------------

def _crictl_actions():
    def output():
        return _choice("output", "-o", "output format",
                       ["json", "yaml", "table", "go-template"])

    return [
        (_action("version", "version", "print the crictl and runtime versions", "version"), []),
        (_action("info", "info", "show runtime and container runtime endpoint info", "info"), []),
        (_action("pods", "pods", "list pod sandboxes", "pods"), [
            _toggle("quiet", "-q", "print only pod sandbox IDs"),
            output(),
            _text("name", "--name", "filter pods by name"),
            _text("namespace", "--namespace", "filter pods by namespace"),
            _choice("state", "--state", "filter by pod state",
                    ["ready", "notready", "unknown"]),
            _text("label", "--label", "filter by label, e.g. app=web"),
        ]),
        (_action("ps", "ps", "list containers", "ps"), [
            _toggle("all", "-a", "show all containers, including stopped ones"),
            _toggle("quiet", "-q", "print only container IDs"),
            output(),
            _text("name", "--name", "filter containers by name"),
            _text("pod", "--pod", "filter containers by pod ID"),
            _choice("state", "--state", "filter by container state",
                    ["created", "running", "exited", "unknown"]),
            _text("label", "--label", "filter by label, e.g. app=web"),
            _text("image", "--image", "filter by image"),
        ]),
        (_action("inspect", "inspect", "show details of a container", "inspect"), [
            _pos("id", "<container>", "container ID", required=True),
            output(),
        ]),
        (_action("inspectp", "inspectp", "show details of a pod sandbox", "inspectp"), [
            _pos("id", "<pod>", "pod sandbox ID", required=True),
            output(),
        ]),
        (_action("inspecti", "inspecti", "show details of an image", "inspecti"), [
            _pos("image", "<image>", "image ID or name", required=True),
            output(),
        ]),
        (_action("logs", "logs", "print container logs", "logs"), [
            _pos("container", "<container>", "container ID", required=True),
            _text("tail", "--tail", "number of lines from the end"),
            _toggle("timestamps", "--timestamps", "prefix each line with a timestamp"),
            _toggle("follow", "-f", "follow log output"),
            _text("since", "--since", "show logs since a time, e.g. 10m"),
        ]),
        (_action("images", "images", "list images", "images"), [
            _toggle("quiet", "-q", "print only image IDs"),
            output(),
            _toggle("digests", "--digests", "show image digests"),
            _toggle("no_trunc", "--no-trunc", "do not truncate output"),
        ]),
        (_action("pull", "pull", "pull an image", "pull"), [
            _pos("image", "<image>", "image reference", required=True),
            _text("creds", "--creds", "registry credentials as user:password"),
        ]),
        (_action("rmi", "rmi", "remove images", "rmi"), [
            _pos("images", "<image>…", "image IDs or names", required=True, tokens=True),
            _toggle("prune", "--prune", "remove all unused images"),
        ]),
        (_action("stats", "stats", "show container resource usage", "stats"), [
            _toggle("all", "-a", "show all containers"),
            output(),
            _toggle("no_stream", "--no-stream", "print once and exit"),
            _text("name", "--name", "filter by container name"),
            _text("label", "--label", "filter by label"),
        ]),
        (_action("statsps", "statsps", "show pod sandbox resource usage", "statsps"), [
            output(),
            _toggle("all", "-a", "show all pods"),
            _toggle("no_stream", "--no-stream", "print once and exit"),
        ]),
        (_action("runp", "runp", "run a new pod sandbox", "runp"), [
            _pos("pod", "<pod.json>", "pod sandbox config file", required=True),
            _text("runtime", "--runtime", "runtime handler name"),
        ]),
        (_action("stopp", "stopp", "stop pod sandboxes", "stopp"), [
            _pos("ids", "<pod>…", "pod sandbox IDs", required=True, tokens=True),
            _text("timeout", "--timeout", "seconds to wait before killing"),
        ]),
        (_action("rmp", "rmp", "remove pod sandboxes", "rmp"), [
            _pos("ids", "<pod>…", "pod sandbox IDs", required=True, tokens=True),
            _toggle("force", "-f", "force remove running sandboxes"),
        ]),
        (_action("create", "create", "create a container in a sandbox", "create"), [
            _pos("pod", "<pod>", "pod sandbox ID", required=True),
            _pos("container", "<container.json>", "container config file", required=True),
        ]),
        (_action("start", "start", "start containers", "start"), [
            _pos("ids", "<container>…", "container IDs", required=True, tokens=True),
        ]),
        (_action("stop", "stop", "stop running containers", "stop"), [
            _pos("ids", "<container>…", "container IDs", required=True, tokens=True),
            _text("timeout", "--timeout", "seconds to wait before killing"),
        ]),
        (_action("rm", "rm", "remove containers", "rm"), [
            _pos("ids", "<container>…", "container IDs", required=True, tokens=True),
            _toggle("force", "-f", "force remove running containers"),
        ]),
        (_action("exec", "exec", "run a command in a running container", "exec"), [
            _pos("container", "<container>", "container ID", required=True),
            _pos("command", "<command>…", "command and arguments", required=True, tokens=True),
            _toggle("tty", "-t", "allocate a TTY"),
            _toggle("stdin", "-i", "pass stdin to the container"),
            _text("timeout", "--timeout", "seconds to wait before killing"),
            _text("sync", "--sync", "synchronize stdout/stderr"),
        ]),
        (_action("imagefsinfo", "imagefsinfo", "show image filesystem usage", "imagefsinfo"), [
            output(),
        ]),
        (_action("custom", "custom…", "type any crictl command tail", "", binary="crictl"), []),
    ]


# ---- helm ------------------------------------------------------------------

def _helm_actions():
    def base(*extra):
        return [
            _text("kube_context", "--kube-context", "kubeconfig context to use", equals=True),
            _text("kubeconfig", "--kubeconfig", "path to the kubeconfig file", equals=True),
            _text("namespace", "-n", "namespace scope"),
            _toggle("debug", "--debug", "enable verbose debug output"),
        ] + _flatten(extra)

    def value_flags():
        return [
            _text("values", "-f", "values YAML file (repeat with extra args)", tokens=True),
            _text("set", "--set", "set values on the command line", tokens=True),
            _text("version", "--version", "chart version constraint", equals=True),
        ]

    return [
        (_action("version", "version", "print the Helm client version", "version"), base()),
        (_action("repo_add", "repo add", "add a chart repository", "repo add"), base(
            _pos("name", "<name>", "local repository name", required=True),
            _pos("url", "<url>", "chart repository URL", required=True),
            _toggle("force_update", "--force-update", "replace an existing repository with this name"),
        )),
        (_action("repo_update", "repo update", "update local metadata from repositories", "repo update"), base(
            _pos("names", "<name…>", "repositories to update (empty = all)", tokens=True),
        )),
        (_action("repo_list", "repo list", "list chart repositories", "repo list"), base(
            _choice("output", "-o", "output format", ["table", "json", "yaml"]),
        )),
        (_action("repo_remove", "repo remove", "remove one or more chart repositories", "repo remove"), base(
            _pos("names", "<name…>", "repository names to remove", required=True, tokens=True),
        )),
        (_action("search_repo", "search repo", "search repositories for charts", "search repo"), base(
            _pos("keyword", "<keyword>", "chart keyword to search", required=True, tokens=True),
            _toggle("versions", "--versions", "show all chart versions"),
            _toggle("devel", "--devel", "include pre-release versions"),
            _choice("output", "-o", "output format", ["table", "json", "yaml"]),
        )),
        (_action("install", "install", "install a chart as a new release", "install"), base(
            _pos("release", "<release>", "release name", required=True),
            _pos("chart", "<chart>", "chart reference, directory, or URL", required=True),
            *value_flags(),
            _toggle("create_namespace", "--create-namespace", "create the namespace if missing"),
            _toggle("dry_run", "--dry-run", "render without installing"),
            _toggle("atomic", "--atomic", "roll back on failure"),
            _toggle("wait", "--wait", "wait until resources are ready"),
            _text("timeout", "--timeout", "time to wait for a release, e.g. 5m"),
            _text("description", "--description", "custom release description"),
        )),
        (_action("upgrade", "upgrade", "upgrade a release or install it if missing", "upgrade"), base(
            _pos("release", "<release>", "release name", required=True),
            _pos("chart", "<chart>", "chart reference, directory, or URL", required=True),
            _toggle("install", "--install", "install the release if it does not exist", default_on=True),
            *value_flags(),
            _toggle("create_namespace", "--create-namespace", "create the namespace if missing"),
            _toggle("atomic", "--atomic", "roll back on failure"),
            _toggle("wait", "--wait", "wait until resources are ready"),
            _toggle("reuse_values", "--reuse-values", "reuse the last release's values"),
            _toggle("reset_values", "--reset-values", "reset values to the chart defaults"),
            _text("timeout", "--timeout", "time to wait for a release, e.g. 5m"),
            _text("description", "--description", "custom release description"),
        )),
        (_action("uninstall", "uninstall", "remove a release and its resources", "uninstall"), base(
            _pos("release", "<release>", "release name", required=True),
            _toggle("keep_history", "--keep-history", "keep the release history"),
            _toggle("wait", "--wait", "wait until resources are deleted"),
        )),
        (_action("list", "list", "list releases", "list"), base(
            _toggle("all_namespaces", "-A", "list releases in all namespaces"),
            _toggle("all", "--all", "show all releases, not only deployed"),
            _choice("output", "-o", "output format", ["table", "json", "yaml", "name"]),
        )),
        (_action("status", "status", "show the status of a release", "status"), base(
            _pos("release", "<release>", "release name", required=True),
            _text("revision", "--revision", "show a specific revision"),
            _choice("output", "-o", "output format", ["table", "json", "yaml"]),
        )),
        (_action("history", "history", "show the revision history of a release", "history"), base(
            _pos("release", "<release>", "release name", required=True),
            _text("max", "--max", "maximum number of revisions"),
        )),
        (_action("rollback", "rollback", "roll back a release to a revision", "rollback"), base(
            _pos("release", "<release>", "release name", required=True),
            _pos("revision", "<revision>", "target revision (0 = previous)", required=True),
            _toggle("wait", "--wait", "wait until resources are ready"),
            _text("timeout", "--timeout", "time to wait for the rollback, e.g. 5m"),
        )),
        (_action("get_values", "get values", "show the values of a release", "get values"), base(
            _pos("release", "<release>", "release name", required=True),
            _toggle("all", "--all", "show computed values too"),
            _choice("output", "-o", "output format", ["table", "json", "yaml"]),
        )),
        (_action("get_manifest", "get manifest", "show the rendered manifests of a release", "get manifest"), base(
            _pos("release", "<release>", "release name", required=True),
            _text("revision", "--revision", "show a specific revision"),
        )),
        (_action("get_all", "get all", "show all resources of a release", "get all"), base(
            _pos("release", "<release>", "release name", required=True),
        )),
        (_action("template", "template", "render chart templates locally", "template"), base(
            _pos("release", "<release>", "release name", required=True),
            _pos("chart", "<chart>", "chart reference or directory", required=True),
            *value_flags(),
            _text("kube_version", "--kube-version", "Kubernetes version to render for", equals=True),
            _toggle("include_crds", "--include-crds", "include CRDs in the output"),
        )),
        (_action("lint", "lint", "run tests against a chart", "lint"), base(
            _pos("chart", "<chart>", "chart directory or archive", required=True),
            _text("values", "-f", "values YAML file", tokens=True),
            _text("set", "--set", "set values on the command line", tokens=True),
            _toggle("strict", "--strict", "fail on warnings"),
        )),
        (_action("package", "package", "package a chart directory into a chart archive", "package"), base(
            _pos("chart", "<chart>", "chart directory to package", required=True),
            _text("destination", "-d", "output directory"),
            _text("version", "--version", "override the chart version", equals=True),
        )),
        (_action("pull", "pull", "download a chart from a repository", "pull"), base(
            _pos("chart", "<chart>", "chart reference, e.g. bitnami/nginx", required=True),
            _text("destination", "-d", "directory to save the chart"),
            _text("version", "--version", "chart version constraint", equals=True),
            _toggle("untar", "--untar", "extract the chart archive after download"),
        )),
        (_action("dependency_update", "dependency update", "update the Chart.lock from chart dependencies", "dependency update"), base(
            _pos("chart", "<chart>", "chart directory", required=True),
        )),
        (_action("create", "create", "create a new starter chart directory", "create"), base(
            _pos("name", "<name>", "new chart name", required=True),
        )),
        (_action("test", "test", "run the release's tests", "test"), base(
            _pos("release", "<release>", "release name", required=True),
            _toggle("logs", "--logs", "print test pod logs"),
            _text("timeout", "--timeout", "time to wait for tests, e.g. 5m"),
        )),
        (_action("custom", "custom…", "type any helm command tail", "", binary="helm"), []),
    ]


# ---- kind -----------------------------------------------------------------

def _kind_actions():
    return [
        (_action("create_cluster", "create cluster", "create a local kind cluster", "create cluster"), [
            _text("name", "--name", "cluster name (default kind)", required=True),
            _text("image", "--image", "node image, e.g. kindest/node:v1.32.0"),
            _text("config", "--config", "path to a kind cluster config file"),
            _text("wait", "--wait", "wait timeout before giving up, e.g. 120s"),
            _toggle("retain", "--retain", "keep the nodes when cluster creation fails"),
        ]),
        (_action("delete_clusters", "delete clusters", "delete one or more kind clusters", "delete clusters"), [
            _pos("names", "<name…>", "cluster names to delete", tokens=True),
            _toggle("all", "--all", "delete all kind clusters"),
        ]),
        (_action("get_clusters", "get clusters", "list kind clusters", "get clusters"), []),
        (_action("export_logs", "export logs", "export cluster logs into a folder", "export logs"), [
            _pos("dir", "<dir>", "output folder for the log archive", required=True),
            _text("name", "--name", "cluster name (default kind)"),
            _text("nodes", "--nodes", "comma-separated node names"),
            _text("since", "--since", "only logs newer than this duration, e.g. 10m"),
        ]),
        (_action("load_docker_image", "load docker-image", "load a local container image into the cluster nodes", "load docker-image"), [
            _pos("image", "<image>", "local Docker image reference", required=True),
            _text("name", "--name", "cluster name (default kind)"),
            _text("nodes", "--nodes", "comma-separated node names"),
        ]),
        (_action("build_node_image", "build node-image", "build a node image from Kubernetes source or binaries", "build node-image"), [
            _text("image", "--image", "node image name to build"),
            _text("kube-root", "--kube-root", "path to the Kubernetes source tree"),
            _text("type", "--type", "build type, e.g. release or source"),
        ]),
        (_action("get_nodes", "get nodes", "list the nodes of a kind cluster", "get nodes"), [
            _text("name", "--name", "cluster name (default kind)"),
        ]),
        (_action("version", "version", "print the kind CLI version", "version"), []),
        (_action("completion", "completion", "print shell completion code", "completion"), [
            _choice("shell", "<shell>", "shell type", ["bash", "zsh", "fish", "powershell"]),
        ]),
        (_action("custom", "custom…", "type any kind command tail", ""), []),
    ]


# ---- jq -------------------------------------------------------------------

def _jq_actions():
    flags = [
        _pos("filter", "<filter>", "jq filter, e.g. .items[] | .metadata.name", required=True),
        _pos("file", "<file>", "input JSON file (empty reads stdin)"),
        _toggle("raw", "-r", "output raw strings without quotes"),
        _toggle("compact", "-c", "compact output instead of pretty printing"),
        _toggle("sort_keys", "-S", "sort object keys"),
        _toggle("exit_status", "-e", "set the exit code from the last output value"),
        _toggle("slurp", "-s", "read all inputs into one array"),
        _toggle("null_input", "-n", "use null as the single input"),
        _toggle("raw_input", "-R", "read each line as a raw string"),
        _toggle("tab", "--tab", "indent with tabs"),
        _text("indent", "--indent", "indent with N spaces"),
    ]
    return [
        (_action("filter", "filter", "run a jq filter on JSON input", ""), flags),
        (_action("raw_filter", "raw output", "run a jq filter and print raw strings", "-r"), [
            _pos("filter", "<filter>", "jq filter", required=True),
            _pos("file", "<file>", "input JSON file"),
        ]),
        (_action("compact_filter", "compact JSON", "run a jq filter and print compact JSON", "-c"), [
            _pos("filter", "<filter>", "jq filter", required=True),
            _pos("file", "<file>", "input JSON file"),
        ]),
        (_action("keys_filter", "sorted keys", "print the sorted keys of the input object", "-S"), [
            _pos("filter", "<filter>", "jq filter, e.g. keys", required=True),
            _pos("file", "<file>", "input JSON file"),
        ]),
        (_action("custom", "custom…", "type any jq command tail", ""), []),
    ]


# ---- yq -------------------------------------------------------------------

def _yq_common():
    return [
        _pos("file", "<file>", "input YAML file (empty reads stdin)"),
        _toggle("inplace", "-i", "edit the file in place"),
        _choice("output", "-o", "output format", ["yaml", "json", "xml", "props", "csv", "tsv"], equals=True),
        _toggle("pretty", "-P", "pretty print output"),
        _toggle("no_doc", "--no-doc", "do not print document separators"),
        _toggle("null_input", "-n", "use null as the input"),
        _toggle("unwrap", "-r", "print scalar values without quotes"),
        _text("indent", "-I", "indent width, e.g. 2"),
    ]


def _yq_actions():
    return [
        (_action("eval", "eval", "evaluate a yq expression on YAML", "eval"), [
            _pos("expression", "<expression>", "yq expression, e.g. .spec.replicas", required=True),
        ] + _yq_common()),
        (_action("eval_all", "eval-all", "evaluate an expression across all YAML documents", "eval-all"), [
            _pos("expression", "<expression>", "yq expression applied to every document", required=True),
        ] + _yq_common()),
        (_action("read", "read a path", "print one value at a path", "eval"), [
            _pos("expression", "<expression>", "path or expression, e.g. .metadata.name", required=True),
            _pos("file", "<file>", "input YAML file (empty reads stdin)"),
        ]),
        (_action("custom", "custom…", "type any yq command tail", ""), []),
    ]


# ---- kubeadm --------------------------------------------------------------

def _kubeadm_common():
    return [
        _text("cri_socket", "--cri-socket", "container runtime socket, e.g. unix:///run/containerd/containerd.sock"),
        _text("ignore_preflight", "--ignore-preflight-errors", "comma-separated checks to ignore, e.g. Swap"),
    ]


def _kubeadm_actions():
    common = _kubeadm_common
    return [
        (_action("init", "init", "bootstrap a Kubernetes control-plane node", "init"), common() + [
            _text("endpoint", "--control-plane-endpoint", "shared endpoint for HA control planes"),
            _text("pod_cidr", "--pod-network-cidr", "pod network CIDR, e.g. 10.244.0.0/16"),
            _text("version", "--kubernetes-version", "Kubernetes version, e.g. 1.32.0"),
            _text("advertise", "--apiserver-advertise-address", "API server bind address"),
            _text("token", "--token", "bootstrap token (generated when empty)"),
            _toggle("upload_certs", "--upload-certs", "upload control-plane certificates to the cluster"),
            _text("image_repo", "--image-repository", "registry for control-plane images"),
        ]),
        (_action("join", "join", "join a worker or control-plane node to the cluster", "join"), common() + [
            _text("token", "--token", "bootstrap token from kubeadm token create", required=True),
            _text("ca_cert_hash", "--discovery-token-ca-cert-hash", "CA certificate hash from the join output", required=True),
            _toggle("control_plane", "--control-plane", "join as an additional control-plane node"),
            _text("cert_key", "--certificate-key", "certificate key for control-plane join"),
            _text("advertise", "--apiserver-advertise-address", "API server bind address"),
            _text("node_name", "--node-name", "override the node name"),
        ]),
        (_action("token_create", "token create", "create a bootstrap token and print the join command", "token create"), [
            _text("ttl", "--ttl", "token time to live, e.g. 24h"),
            _toggle("print_join", "--print-join-command", "print the full kubeadm join command"),
            _text("description", "--description", "token description"),
        ]),
        (_action("token_list", "token list", "list bootstrap tokens", "token list"), []),
        (_action("token_delete", "token delete", "delete a bootstrap token", "token delete"), [
            _pos("token", "<token>", "token ID or full token", required=True),
        ]),
        (_action("reset", "reset", "remove this node from the cluster", "reset"), common() + [
            _toggle("force", "--force", "do not ask for confirmation"),
            _text("certificates", "--certificates", "certificate cleanup option, e.g. all"),
        ]),
        (_action("upgrade_plan", "upgrade plan", "show the available Kubernetes upgrade", "upgrade plan"), common() + [
            _text("version", "--kubernetes-version", "target Kubernetes version, e.g. 1.33.0"),
        ]),
        (_action("upgrade_apply", "upgrade apply", "upgrade a control-plane node", "upgrade apply"), common() + [
            _text("version", "--kubernetes-version", "target Kubernetes version"),
            _toggle("force", "--force", "allow unstable upgrades"),
            _toggle("etcd_upgrade", "--etcd-upgrade", "upgrade etcd"),
        ]),
        (_action("certs_check", "certs check-expiration", "show certificate expiry for this node", "certs check-expiration"), []),
        (_action("certs_renew", "certs renew", "renew node certificates", "certs renew"), [
            _toggle("all", "all", "renew all certificates"),
            _toggle("force", "--force", "renew even when not near expiry"),
        ]),
        (_action("config_images", "config images list", "list the images needed by this kubeadm version", "config images list"), [
            _text("version", "--kubernetes-version", "Kubernetes version"),
            _text("image_repo", "--image-repository", "registry to use for image names"),
        ]),
        (_action("version", "version", "print the kubeadm version", "version"), []),
        (_action("custom", "custom…", "type any kubeadm command tail", ""), []),
    ]


SPECS = {
    "cilium": _collect(
        "cilium", "cilium command builder", "cilium", _cilium_actions(),
        "Build cilium CLI commands for status, endpoints, services, policy, BGP, and Hubble.",
        "status · endpoints · services · policy · BGP · Hubble",
        "cilium",
        custom_ids=("custom",),
    ),
    "vault": _collect(
        "vault", "vault command builder", "vault", _vault_actions(),
        "Build HashiCorp Vault CLI commands for status, auth, KV, policies, tokens, and operators.",
        "status · login · kv · secrets · auth · policy · token · operator",
        "vault",
        custom_ids=("custom",),
    ),
    "cnpg": _collect(
        "cnpg", "cnpg command builder", "kubectl", _cnpg_actions(),
        "Build CloudNativePG kubectl plugin commands for status, backups, restores, logs, and psql.",
        "status · backup · restore · restart · logs · psql · pgbench",
        "kubectl cnpg",
        custom_ids=("custom",),
    ),
    "argo": _collect(
        "argo", "argo command builder", "argocd", _argo_actions(),
        "Build Argo CD (argocd) commands and Argo Rollouts (kubectl argo rollouts) commands.",
        "argocd apps · clusters · repos · projects + rollouts",
        "argocd / kubectl argo rollouts",
        custom_ids=("custom_argocd", "custom_rollouts"),
    ),
    "longhorn": _collect(
        "longhorn", "longhorn command builder", "longhornctl", _longhorn_actions(),
        "Build longhornctl commands for check preflight, install preflight, "
        "get replica, checksum volume, diagnose, export replica, trim volume, and version.",
        "check · install · get replica · checksum · diagnose · export · trim · version",
        "longhornctl",
        custom_ids=("custom",),
    ),
    "velero": _collect(
        "velero", "velero command builder", "velero", _velero_actions(),
        "Build velero CLI commands for version, install, get, describe, delete, "
        "backup, restore, schedule, backup-location, snapshot-location, plugin, and repo.",
        "version · install · get · describe · backup · restore · schedule · locations · plugin",
        "velero",
        custom_ids=("custom",),
    ),
    "ctr": _collect(
        "ctr", "containerd (ctr) command builder", "ctr", _ctr_actions(),
        "Build ctr (containerd CLI) commands for containers, images, tasks, snapshots, "
        "namespaces, plugins, and content on a node.",
        "namespaces · containers · images · run · tasks · snapshots · plugins · content",
        "ctr",
        custom_ids=("custom",),
    ),
    "crictl": _collect(
        "crictl", "crictl command builder", "crictl", _crictl_actions(),
        "Build crictl commands for pod sandboxes, containers, logs, images, "
        "exec, stats and filesystem info on a node.",
        "pods · ps · logs · inspect · images · pull · exec · stats · runp · rmp",
        "crictl",
        custom_ids=("custom",),
    ),
    "etcdctl": _collect(
        "etcdctl", "etcdctl command builder", "etcdctl", _etcdctl_actions(),
        "Build etcdctl commands for endpoint health, members, keys, leases, "
        "snapshots, compaction, and defragmentation.",
        "endpoint · member · put · get · del · watch · lease · snapshot · compact · defrag",
        "etcdctl",
        custom_ids=("custom",),
    ),
    "helm": _collect(
        "helm", "helm command builder", "helm", _helm_actions(),
        "Build helm CLI commands for repos, install, upgrade, rollback, status, "
        "template, lint, package, pull, and tests.",
        "repo · install · upgrade · uninstall · list · status · rollback · template · lint",
        "helm",
        custom_ids=("custom",),
    ),
    "kind": _collect(
        "kind", "kind command builder", "kind", _kind_actions(),
        "Build kind CLI commands for local clusters, nodes, logs, images, and versions.",
        "create · delete · get clusters · export logs · load docker-image · build · version",
        "kind",
        custom_ids=("custom",),
    ),
    "jq": _collect(
        "jq", "jq command builder", "jq", _jq_actions(),
        "Build jq JSON filter commands with raw, compact, sort, slurp, and input flags.",
        "filter · raw · compact · sort keys · slurp · null input · raw input",
        "jq",
        custom_ids=("custom",),
    ),
    "yq": _collect(
        "yq", "yq command builder", "yq", _yq_actions(),
        "Build yq YAML/JSON/XML expression commands with in-place and output flags.",
        "eval · eval-all · read · in-place · output format · pretty",
        "yq",
        custom_ids=("custom",),
    ),
    "kubeadm": _collect(
        "kubeadm", "kubeadm command builder", "kubeadm", _kubeadm_actions(),
        "Build kubeadm commands for init, join, tokens, reset, upgrades, and certificates.",
        "init · join · token · reset · upgrade plan/apply · certs · config images · version",
        "kubeadm",
        custom_ids=("custom",),
    ),
}

TOOL_KEYS = ["kubectl", "cilium", "vault", "cnpg", "argo", "longhorn", "velero",
             "ctr", "crictl", "etcdctl", "helm", "kind", "jq", "yq", "kubeadm"]
TOOL_META = {
    "kubectl": {
        "label": "kubectl",
        "command": "kubectl",
        "blurb": "Interactive kubectl commands: get, describe, logs, exec, apply, delete, flags, JSONPath.",
        "search": "kubectl command builder get describe logs exec apply delete rollout jsonpath",
    },
    "cilium": {
        "label": "cilium",
        "command": "cilium",
        "blurb": SPECS["cilium"].blurb,
        "search": "cilium command builder hubble endpoint service policy bgp " + SPECS["cilium"].blurb,
    },
    "vault": {
        "label": "vault",
        "command": "vault",
        "blurb": SPECS["vault"].blurb,
        "search": "vault hashicorp command builder kv secret auth policy token operator " + SPECS["vault"].blurb,
    },
    "cnpg": {
        "label": "cnpg",
        "command": "kubectl cnpg",
        "blurb": SPECS["cnpg"].blurb,
        "search": "cnpg cloudnativepg postgres plugin command builder backup restore psql " + SPECS["cnpg"].blurb,
    },
    "argo": {
        "label": "argo",
        "command": "argocd / kubectl argo rollouts",
        "blurb": SPECS["argo"].blurb,
        "search": "argo argocd argo rollouts kubectl command builder app sync promote " + SPECS["argo"].blurb,
    },
    "longhorn": {
        "label": "longhorn",
        "command": "longhornctl",
        "blurb": SPECS["longhorn"].blurb,
        "search": "longhorn longhornctl command builder check preflight install get replica checksum diagnose export trim " + SPECS["longhorn"].blurb,
    },
    "velero": {
        "label": "velero",
        "command": "velero",
        "blurb": SPECS["velero"].blurb,
        "search": "velero command builder version install get describe backup restore schedule backup-location snapshot-location plugin repo " + SPECS["velero"].blurb,
    },
    "ctr": {
        "label": "containerd (ctr)",
        "command": "ctr",
        "blurb": SPECS["ctr"].blurb,
        "search": "containerd ctr command builder containers images tasks snapshots namespaces plugins content " + SPECS["ctr"].blurb,
    },
    "crictl": {
        "label": "crictl",
        "command": "crictl",
        "blurb": SPECS["crictl"].blurb,
        "search": "crictl cri container runtime pods ps logs inspect images pull exec stats runp rmp " + SPECS["crictl"].blurb,
    },
    "etcdctl": {
        "label": "etcdctl",
        "command": "etcdctl",
        "blurb": SPECS["etcdctl"].blurb,
        "search": "etcd etcdctl command builder endpoint member put get del watch lease snapshot compact defrag " + SPECS["etcdctl"].blurb,
    },
    "helm": {
        "label": "helm",
        "command": "helm",
        "blurb": SPECS["helm"].blurb,
        "search": "helm helmfile command builder repo install upgrade rollback status template lint package pull " + SPECS["helm"].blurb,
    },
    "kind": {
        "label": "kind",
        "command": "kind",
        "blurb": SPECS["kind"].blurb,
        "search": "kind local cluster docker test create delete nodes logs " + SPECS["kind"].blurb,
    },
    "jq": {
        "label": "jq",
        "command": "jq",
        "blurb": SPECS["jq"].blurb,
        "search": "jq json filter query raw compact slurp keys " + SPECS["jq"].blurb,
    },
    "yq": {
        "label": "yq",
        "command": "yq",
        "blurb": SPECS["yq"].blurb,
        "search": "yq yaml json expression eval in-place read " + SPECS["yq"].blurb,
    },
    "kubeadm": {
        "label": "kubeadm",
        "command": "kubeadm",
        "blurb": SPECS["kubeadm"].blurb,
        "search": "kubeadm init join token reset upgrade certs images bootstrap node " + SPECS["kubeadm"].blurb,
    },
}


def make_state(key):
    """Create a blank wizard state for ``key`` (including ``kubectl``)."""
    from .kubectl import KubectlState
    if key == "kubectl":
        return KubectlState.blank()
    spec = SPECS.get(key)
    if spec is None:
        raise ValueError(f"unknown CLI tool: {key}")
    return KubectlState.blank(spec=spec)


def tool_title(key):
    if key == "kubectl":
        return "kubectl command builder"
    return SPECS[key].title if key in SPECS else key
