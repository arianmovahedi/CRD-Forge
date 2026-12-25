"""Known annotations for bundled CRDs and their suggested values.

Annotations change how controllers treat a resource.  This module keeps a
curated catalog for the bundled CRD groups and kinds, plus annotations that
work on every resource (Argo CD sync waves, Helm hooks, Velero backups).

The TUI uses :func:`for_crd` to show key and value suggestions while editing
``metadata.annotations``.
"""
from __future__ import annotations

from .schema import BUNDLED

# Each item is (key, values, description).  `values` is a list of common
# values; an empty list means the value is free-form.
GENERAL = [
    ("argocd.argoproj.io/sync-wave",
     ["-5", "-1", "0", "1", "5"],
     "Argo CD: order resources by sync wave (lower first)."),
    ("argocd.argoproj.io/hook",
     ["PreSync", "Sync", "PostSync", "SyncFail", "Skip"],
     "Argo CD: run this resource as a sync hook."),
    ("argocd.argoproj.io/hook-delete-policy",
     ["HookSucceeded", "HookFailed", "BeforeHookCreation"],
     "Argo CD: delete the hook resource after a phase."),
    ("argocd.argoproj.io/sync-options",
     ["Prune=false", "Delete=false", "Replace=true", "Validate=false",
      "SkipDryRunOnMissingResource=true", "ServerSideApply=true"],
     "Argo CD: change sync behavior for this resource."),
    ("argocd.argoproj.io/compare-options",
     ["IgnoreExtraneous"],
     "Argo CD: change how resource drift is compared."),
    ("argocd.argoproj.io/ignore-healthcheck",
     ["true"],
     "Argo CD: do not check this resource's health."),
    ("helm.sh/resource-policy",
     ["keep", "delete"],
     "Helm: keep or delete the resource on uninstall."),
    ("helm.sh/hook",
     ["pre-install", "post-install", "pre-upgrade", "post-upgrade",
      "pre-delete", "post-delete", "test"],
     "Helm: run this resource as a chart hook."),
    ("helm.sh/hook-weight",
     ["-5", "0", "5"],
     "Helm: order hook resources (lower first)."),
    ("helm.sh/hook-delete-policy",
     ["before-hook-creation", "hook-succeeded", "hook-failed"],
     "Helm: delete the hook resource after a phase."),
    ("kubernetes.io/change-cause",
     [],
     "Record why this resource changed."),
    ("kubernetes.io/description",
     [],
     "Human-readable description of the resource."),
    ("velero.io/exclude-from-backup",
     ["true", "false"],
     "Velero: skip this resource during backup."),
    ("velero.io/change-cause",
     [],
     "Velero: reason for a backup or restore change."),
    ("kubectl.kubernetes.io/last-applied-configuration",
     [],
     "Kubernetes: last applied configuration (managed by kubectl apply)."),
    ("kubectl.kubernetes.io/default-container",
     [],
     "kubectl: default container for logs, exec, and attach."),
    ("kubectl.kubernetes.io/restartedAt",
     [],
     "kubectl: restart time for a rollout."),
    ("deployment.kubernetes.io/revision",
     [],
     "Deployment controller: revision number."),
    ("kubernetes.io/ingress.allow-http",
     ["true", "false"],
     "Kubernetes Ingress: allow or block plain HTTP."),
    ("kubernetes.io/tls-acme",
     ["true"],
     "Kubernetes Ingress: request a certificate with an ACME controller."),
    ("cluster-autoscaler.kubernetes.io/safe-to-evict",
     ["true", "false"],
     "Cluster Autoscaler: allow eviction of this Pod."),
    ("seccomp.security.alpha.kubernetes.io/pod",
     ["runtime/default", "unconfined"],
     "Kubernetes Pod: seccomp profile for all containers."),
    ("container.seccomp.security.alpha.kubernetes.io/container",
     ["runtime/default", "unconfined"],
     "Kubernetes Pod: seccomp profile for one container."),
    ("container.apparmor.security.beta.kubernetes.io/container",
     ["runtime/default", "unconfined"],
     "Kubernetes Pod: AppArmor profile for one container."),
    ("kubernetes.io/change-cause",
     [],
     "Record why this resource changed."),
    ("kubernetes.io/description",
     [],
     "Human-readable description of the resource."),
    # Common Kubernetes metadata labels. Kept here too so the annotation
    # picker can find them; they belong in metadata.labels when a controller
    # or admission policy reads them (for example Pod Security Admission).
    ("app.kubernetes.io/name",
     [],
     "Label: application name (usually in metadata.labels)."),
    ("app.kubernetes.io/instance",
     [],
     "Label: unique instance name for this application (usually in metadata.labels)."),
    ("app.kubernetes.io/version",
     [],
     "Label: application version (usually in metadata.labels)."),
    ("app.kubernetes.io/component",
     [],
     "Label: component role such as web, api, or database (usually in metadata.labels)."),
    ("app.kubernetes.io/part-of",
     [],
     "Label: larger application or system this resource belongs to (usually in metadata.labels)."),
    ("app.kubernetes.io/managed-by",
     [],
     "Label: tool that manages this resource (usually in metadata.labels)."),
    ("app.kubernetes.io/created-by",
     [],
     "Label: controller that created this resource (usually in metadata.labels)."),
    ("pod-security.kubernetes.io/enforce",
     ["privileged", "baseline", "restricted"],
     "Label on Namespace: Pod Security Admission level to enforce (usually in metadata.labels)."),
    ("pod-security.kubernetes.io/enforce-version",
     ["latest"],
     "Label on Namespace: Kubernetes version for the enforced policy (usually in metadata.labels)."),
    ("pod-security.kubernetes.io/audit",
     ["privileged", "baseline", "restricted"],
     "Label on Namespace: Pod Security level to audit (usually in metadata.labels)."),
    ("pod-security.kubernetes.io/audit-version",
     ["latest"],
     "Label on Namespace: Kubernetes version for the audit policy (usually in metadata.labels)."),
    ("pod-security.kubernetes.io/warn",
     ["privileged", "baseline", "restricted"],
     "Label on Namespace: Pod Security level for warnings (usually in metadata.labels)."),
    ("pod-security.kubernetes.io/warn-version",
     ["latest"],
     "Label on Namespace: Kubernetes version for warnings (usually in metadata.labels)."),
]

KUBE_LABELS = [
    ("app.kubernetes.io/name", [], "Application name."),
    ("app.kubernetes.io/instance", [], "Unique instance name."),
    ("app.kubernetes.io/version", [], "Application version."),
    ("app.kubernetes.io/component", [], "Component role: web, api, database."),
    ("app.kubernetes.io/part-of", [], "Larger application or system."),
    ("app.kubernetes.io/managed-by", [], "Tool that manages the resource."),
    ("app.kubernetes.io/created-by", [], "Controller that created the resource."),
    ("pod-security.kubernetes.io/enforce", ["privileged", "baseline", "restricted"],
     "Namespace: Pod Security Admission level to enforce."),
    ("pod-security.kubernetes.io/enforce-version", ["latest"],
     "Namespace: Kubernetes version for the enforced policy."),
    ("pod-security.kubernetes.io/audit", ["privileged", "baseline", "restricted"],
     "Namespace: Pod Security level to audit."),
    ("pod-security.kubernetes.io/audit-version", ["latest"],
     "Namespace: Kubernetes version for audit."),
    ("pod-security.kubernetes.io/warn", ["privileged", "baseline", "restricted"],
     "Namespace: Pod Security level for warnings."),
    ("pod-security.kubernetes.io/warn-version", ["latest"],
     "Namespace: Kubernetes version for warnings."),
    ("kubernetes.io/metadata.name", [], "Namespace name (set by Kubernetes)."),
    ("kubernetes.io/hostname", [], "Node hostname."),
    ("topology.kubernetes.io/zone", [], "Node or volume zone."),
    ("topology.kubernetes.io/region", [], "Node or volume region."),
    ("topology.kubernetes.io/control-plane", [], "Node is a control plane node."),
    ("node-role.kubernetes.io/control-plane", [""], "Node has the control-plane role."),
    ("node-role.kubernetes.io/worker", [""], "Node has the worker role."),
    ("rbac.authorization.k8s.io/aggregate-to-admin", ["true"],
     "Add this ClusterRole to the default admin role."),
    ("rbac.authorization.k8s.io/aggregate-to-edit", ["true"],
     "Add this ClusterRole to the default edit role."),
    ("rbac.authorization.k8s.io/aggregate-to-view", ["true"],
     "Add this ClusterRole to the default view role."),
    ("env", ["prod", "staging", "dev"], "Environment label."),
    ("team", [], "Owning team label."),
    ("tier", ["frontend", "backend", "database", "cache"], "Service tier label."),
]

GROUP = {
    "argoproj.io": [
        ("argocd.argoproj.io/refresh",
         ["normal", "hard"],
         "Argo CD: ask the controller to refresh this Application."),
        ("argocd.argoproj.io/tracking-id",
         [],
         "Argo CD: custom resource tracking identifier."),
        ("argocd-image-updater.argoproj.io/image-list",
         [],
         "Image Updater: comma-separated alias=image list."),
        ("argocd-image-updater.argoproj.io/write-back-method",
         ["argocd", "git"],
         "Image Updater: where to write new image tags."),
        ("argocd-image-updater.argoproj.io/update-strategy",
         ["semver", "newest-build", "latest", "digest"],
         "Image Updater: how to choose a new tag."),
        ("argocd-image-updater.argoproj.io/git-branch",
         [],
         "Image Updater: git branch for write-back."),
        ("argocd-image-updater.argoproj.io/ignore-tags",
         [],
         "Image Updater: tags to skip (regex)."),
    ],
    "argocd-image-updater.argoproj.io": [
        ("argocd-image-updater.argoproj.io/image-list",
         [],
         "Image Updater: comma-separated alias=image list."),
        ("argocd-image-updater.argoproj.io/update-strategy",
         ["semver", "newest-build", "latest", "digest"],
         "Image Updater: how to choose a new tag."),
    ],
    "cert-manager.io": [
        ("cert-manager.io/cluster-issuer",
         [],
         "cert-manager: use a ClusterIssuer for this Ingress or Certificate."),
        ("cert-manager.io/issuer",
         [],
         "cert-manager: use a namespaced Issuer."),
        ("cert-manager.io/issue-temporary-certificate",
         ["true"],
         "cert-manager: issue a temporary certificate while the real one is issued."),
        ("cert-manager.io/common-name",
         [],
         "cert-manager: certificate common name."),
        ("cert-manager.io/private-key-secret-name",
         [],
         "cert-manager: Secret that holds the private key."),
        ("cert-manager.io/private-key-rotation-policy",
         ["Always", "Never"],
         "cert-manager: rotate the private key on renewal."),
        ("cert-manager.io/allow-direct-injection",
         ["true"],
         "cert-manager: allow cainjector to inject the CA directly."),
        ("cert-manager.io/inject-ca-from",
         [],
         "cert-manager: inject the CA from a Certificate (namespace/name)."),
        ("cert-manager.io/inject-ca-from-secret",
         [],
         "cert-manager: inject the CA from a Secret (namespace/name)."),
    ],
    "acme.cert-manager.io": [
        ("cert-manager.io/cluster-issuer", [], "cert-manager: ClusterIssuer name."),
        ("cert-manager.io/issuer", [], "cert-manager: Issuer name."),
    ],
    "external-secrets.io": [
        ("external-secrets.io/component",
         ["external-secrets", "controller", "webhook", "cert-controller"],
         "External Secrets: component role marker."),
        ("force-sync",
         ["true"],
         "External Secrets: force an immediate sync."),
    ],
    "secrets.hashicorp.com": [
        ("vso.secrets.hashicorp.com/restartedAt",
         [],
         "Vault Secrets Operator: trigger a restart at this time."),
    ],
    "longhorn.io": [
        ("recurring-job.longhorn.io/backup",
         ["enabled", "disabled"],
         "Longhorn: run the recurring job named backup on this volume."),
        ("recurring-job.longhorn.io/snapshot",
         ["enabled", "disabled"],
         "Longhorn: run the recurring job named snapshot on this volume."),
        ("longhorn.io/volume-scheduling-error",
         [],
         "Longhorn: record a scheduling error on this volume."),
    ],
    "keda.sh": [
        ("keda.sh/paused",
         ["true", "false"],
         "KEDA: pause autoscaling for this object."),
        ("keda.sh/paused-replicas",
         ["0"],
         "KEDA: set replicas while paused."),
    ],
    "evanting.keda.sh": [
        ("keda.sh/paused", ["true", "false"], "KEDA: pause autoscaling."),
    ],
    "eventing.keda.sh": [
        ("keda.sh/paused", ["true", "false"], "KEDA: pause event sourcing."),
    ],
    "monitoring.coreos.com": [
        ("operator.prometheus.io/name",
         [],
         "Prometheus Operator: owning Prometheus resource name."),
        ("operator.prometheus.io/shard",
         ["0"],
         "Prometheus Operator: shard number."),
    ],
    "strimzi.io": [
        ("strimzi.io/pause-reconciliation",
         ["true", "false"],
         "Strimzi: pause the operator for this resource."),
        ("strimzi.io/manual-rolling-update",
         ["true"],
         "Strimzi: trigger a manual rolling update."),
        ("strimzi.io/delete-claim",
         ["true"],
         "Strimzi: delete PVCs when the resource is deleted."),
        ("strimzi.io/force-replace",
         ["true"],
         "Strimzi: force replacement during a rolling update."),
        ("strimzi.io/rolling-update-reason",
         [],
         "Strimzi: reason shown for a rolling update."),
        ("strimzi.io/crd-install",
         ["true"],
         "Strimzi: install CRDs with this resource."),
    ],
    "core.strimzi.io": [
        ("strimzi.io/pause-reconciliation",
         ["true", "false"],
         "Strimzi: pause reconciliation for this pod set."),
    ],
    "postgresql.cnpg.io": [
        ("cnpg.io/hibernation",
         ["on", "off"],
         "CloudNativePG: hibernate or wake this cluster."),
        ("cnpg.io/reloadedAt",
         [],
         "CloudNativePG: last reload time."),
    ],
    "kafka.strimzi.io": [
        ("strimzi.io/pause-reconciliation",
         ["true", "false"],
         "Strimzi: pause reconciliation for this Kafka resource."),
    ],
    "kyverno.io": [
        ("pod-policies.kyverno.io/autogen-controllers",
         ["none", "deployments,statefulsets,daemonsets,jobs,cronjobs"],
         "Kyverno: controllers used by rule auto-generation."),
        ("kyverno.io/do-not-reconcile",
         ["true"],
         "Kyverno: skip reconciliation for this policy."),
    ],
    "policies.kyverno.io": [
        ("pod-policies.kyverno.io/autogen-controllers",
         ["none", "deployments,statefulsets,daemonsets,jobs,cronjobs"],
         "Kyverno: controllers used by rule auto-generation."),
        ("kyverno.io/do-not-reconcile",
         ["true"],
         "Kyverno: skip reconciliation for this policy."),
    ],
    "velero.io": [
        ("velero.io/exclude-from-backup",
         ["true", "false"],
         "Velero: skip this resource during backup."),
        ("velero.io/change-cause",
         [],
         "Velero: reason for a backup or restore change."),
        ("velero.io/schedule-name",
         [],
         "Velero: schedule that created this backup."),
    ],
    "metallb.io": [
        ("metallb.universe.tf/address-pool",
         [],
         "MetalLB: allocate the Service IP from this pool."),
        ("metallb.universe.tf/allow-shared-ip",
         [],
         "MetalLB: share an IP with other Services using the same key."),
        ("metallb.universe.tf/loadBalancerIPs",
         [],
         "MetalLB: requested load balancer IP addresses."),
    ],
    "vault.banzaicloud.com": [
        ("vault.banzaicloud.com/...", [], "Vault operator annotations."),
    ],
    "grafana.integreatly.org": [
        ("grafana.com/dashboards",
         [],
         "Grafana: dashboard identifiers."),
    ],
    "bind9.config.k8s.io": [],
    "chrony.config.k8s.io": [],
    "haproxy.config.k8s.io": [],
}

KIND = {
    ("networking.k8s.io", "Ingress"): [
        ("kubernetes.io/ingress.class",
         ["nginx", "traefik", "haproxy", "contour", "istio"],
         "Ingress controller class."),
        ("nginx.ingress.kubernetes.io/rewrite-target",
         ["/"],
         "NGINX: rewrite the request path before proxying."),
        ("nginx.ingress.kubernetes.io/ssl-redirect",
         ["true", "false"],
         "NGINX: redirect HTTP requests to HTTPS."),
        ("nginx.ingress.kubernetes.io/force-ssl-redirect",
         ["true", "false"],
         "NGINX: redirect to HTTPS even without TLS."),
        ("nginx.ingress.kubernetes.io/proxy-body-size",
         ["10m", "100m"],
         "NGINX: maximum request body size."),
        ("nginx.ingress.kubernetes.io/backend-protocol",
         ["HTTP", "HTTPS", "GRPC", "GRPCS"],
         "NGINX: protocol used to reach the backend."),
        ("nginx.ingress.kubernetes.io/auth-url",
         [],
         "NGINX: external authentication endpoint."),
        ("nginx.ingress.kubernetes.io/whitelist-source-range",
         ["10.0.0.0/8"],
         "NGINX: allowed client networks."),
        ("traefik.ingress.kubernetes.io/router.entrypoints",
         ["web", "websecure"],
         "Traefik: entry points used by this Ingress."),
        ("traefik.ingress.kubernetes.io/router.tls",
         ["true", "false"],
         "Traefik: enable TLS on this route."),
        ("traefik.ingress.kubernetes.io/router.middlewares",
         [],
         "Traefik: middleware list (namespace-name@kubernetescrd)."),
        ("traefik.ingress.kubernetes.io/router.priority",
         ["1", "10", "100"],
         "Traefik: route priority."),
        ("traefik.ingress.kubernetes.io/router.tls.certresolver",
         ["default"],
         "Traefik: certificate resolver for TLS."),
        ("external-dns.alpha.kubernetes.io/hostname",
         [],
         "ExternalDNS: DNS name to create."),
        ("external-dns.alpha.kubernetes.io/ttl",
         ["60", "300"],
         "ExternalDNS: DNS record TTL in seconds."),
        ("cert-manager.io/cluster-issuer",
         [],
         "cert-manager: use a ClusterIssuer for this Ingress."),
        ("cert-manager.io/issuer",
         [],
         "cert-manager: use a namespaced Issuer for this Ingress."),
        ("cert-manager.io/issue-temporary-certificate",
         ["true"],
         "cert-manager: issue a temporary certificate."),
    ],
    ("traefik.io", "IngressRoute"): [
        ("traefik.ingress.kubernetes.io/router.entrypoints", ["web", "websecure"],
         "Traefik: entry points used by this route."),
        ("traefik.ingress.kubernetes.io/router.tls", ["true", "false"],
         "Traefik: enable TLS on this route."),
        ("traefik.ingress.kubernetes.io/router.priority", ["1", "10", "100"],
         "Traefik: route priority."),
        ("traefik.ingress.kubernetes.io/router.middlewares", [],
         "Traefik: middleware list."),
    ],
    ("traefik.io", "IngressRouteTCP"): [
        ("traefik.ingress.kubernetes.io/router.entrypoints", ["web", "websecure"],
         "Traefik: entry points used by this route."),
        ("traefik.ingress.kubernetes.io/router.tls", ["true", "false"],
         "Traefik: enable TLS on this route."),
    ],
    ("v1", "Service"): [
        ("prometheus.io/scrape",
         ["true", "false"],
         "Prometheus: scrape endpoints of this Service."),
        ("prometheus.io/port",
         ["9090", "8080"],
         "Prometheus: port to scrape."),
        ("prometheus.io/path",
         ["/metrics"],
         "Prometheus: HTTP path to scrape."),
        ("prometheus.io/scheme",
         ["http", "https"],
         "Prometheus: scheme used to scrape."),
        ("metallb.universe.tf/address-pool",
         [],
         "MetalLB: allocate the Service IP from this pool."),
        ("metallb.universe.tf/allow-shared-ip",
         [],
         "MetalLB: share an IP with other Services."),
        ("metallb.universe.tf/loadBalancerIPs",
         [],
         "MetalLB: requested load balancer IP addresses."),
        ("external-dns.alpha.kubernetes.io/hostname",
         [],
         "ExternalDNS: DNS name to create."),
        ("external-dns.alpha.kubernetes.io/ttl",
         ["60", "300"],
         "ExternalDNS: DNS record TTL in seconds."),
        ("service.beta.kubernetes.io/aws-load-balancer-type",
         ["nlb", "external"],
         "AWS: load balancer type for this Service."),
        ("service.beta.kubernetes.io/aws-load-balancer-internal",
         ["true", "false"],
         "AWS: make the load balancer internal."),
        ("service.kubernetes.io/topology-mode",
         ["Auto"],
         "Kubernetes: topology-aware routing mode."),
    ],
    ("v1", "Pod"): [
        ("prometheus.io/scrape",
         ["true", "false"],
         "Prometheus: scrape this Pod."),
        ("prometheus.io/port",
         ["9090", "8080"],
         "Prometheus: port to scrape."),
        ("prometheus.io/path",
         ["/metrics"],
         "Prometheus: HTTP path to scrape."),
        ("prometheus.io/scheme",
         ["http", "https"],
         "Prometheus: scheme used to scrape."),
        ("sidecar.istio.io/inject",
         ["true", "false"],
         "Istio: inject a sidecar into this Pod."),
        ("sidecar.istio.io/proxyCPU",
         ["100m", "200m"],
         "Istio: sidecar CPU request."),
        ("sidecar.istio.io/proxyMemory",
         ["128Mi", "256Mi"],
         "Istio: sidecar memory request."),
        ("traffic.sidecar.istio.io/excludeInboundPorts",
         [],
         "Istio: inbound ports the sidecar must not capture."),
        ("linkerd.io/inject",
         ["enabled", "disabled"],
         "Linkerd: inject a proxy into this Pod."),
        ("k8s.v1.cni.cncf.io/networks",
         [],
         "Multus: attach extra networks to this Pod."),
        ("cluster-autoscaler.kubernetes.io/safe-to-evict",
         ["true", "false"],
         "Cluster Autoscaler: allow eviction of this Pod."),
        ("kubectl.kubernetes.io/default-container",
         [],
         "kubectl: default container for logs, exec, and attach."),
        ("backup.velero.io/backup-volumes",
         [],
         "Velero: comma-separated volumes to back up."),
        ("backup.velero.io/backup-volumes-excludes",
         [],
         "Velero: comma-separated volumes to skip."),
        ("container.apparmor.security.beta.kubernetes.io/container",
         ["runtime/default", "unconfined"],
         "AppArmor profile for a container."),
    ],
    ("apps", "Deployment"): [
        ("kubectl.kubernetes.io/restartedAt",
         [],
         "kubectl: restart time for a rollout."),
        ("deployment.kubernetes.io/revision",
         [],
         "Deployment controller: revision number."),
    ],
    ("v1", "PersistentVolumeClaim"): [
        ("backup.velero.io/backup-volumes",
         ["enabled"],
         "Velero: back up this volume."),
        ("volume.beta.kubernetes.io/storage-class",
         [],
         "Kubernetes: storage class for this claim."),
        ("volume.kubernetes.io/storage-provisioner",
         [],
         "Kubernetes: storage provisioner for this claim."),
        ("snapshot.storage.k8s.io/volumesnapshot-class",
         [],
         "VolumeSnapshot: snapshot class for this claim."),
    ],
    ("v1", "Namespace"): [
        ("argocd.argoproj.io/sync-wave",
         ["-5", "-1", "0", "1"],
         "Argo CD: order namespace creation before other resources."),
        ("scheduling.node-role.kubernetes.io/control-plane",
         [],
         "Kubernetes: node role label marker."),
    ],
    ("argoproj.io", "Application"): [
        ("argocd.argoproj.io/refresh",
         ["normal", "hard"],
         "Argo CD: refresh this Application."),
        ("argocd.argoproj.io/application-set-refresh",
         ["true"],
         "Argo CD: refresh the owning ApplicationSet."),
        ("argocd.argoproj.io/tracking-id",
         [],
         "Argo CD: resource tracking identifier."),
    ],
    ("argoproj.io", "Rollout"): [
        ("argo-rollouts.argoproj.io/managed-by",
         [],
         "Argo Rollouts: controller that manages this Rollout."),
        ("argocd.argoproj.io/sync-wave",
         ["-1", "0", "1"],
         "Argo CD: order Rollout sync."),
    ],
    ("gateway.networking.k8s.io", "Gateway"): [
        ("external-dns.alpha.kubernetes.io/hostname",
         [],
         "ExternalDNS: DNS name for the Gateway address."),
        ("cert-manager.io/cluster-issuer",
         [],
         "cert-manager: issue certificates for Gateway listeners."),
    ],
    ("networking.istio.io", "VirtualService"): [
        ("istio.io/rev",
         [],
         "Istio: control plane revision that owns this resource."),
    ],
    ("networking.istio.io", "Gateway"): [
        ("istio.io/rev",
         [],
         "Istio: control plane revision that owns this resource."),
    ],
    ("networking.istio.io", "DestinationRule"): [
        ("istio.io/rev",
         [],
         "Istio: control plane revision that owns this resource."),
    ],
    ("networking.istio.io", "Sidecar"): [
        ("istio.io/rev",
         [],
         "Istio: control plane revision that owns this resource."),
    ],
    ("kubevirt.io", "VirtualMachine"): [
        ("vm.kubevirt.io/os",
         ["fedora", "ubuntu", "debian", "windows", "rhel"],
         "KubeVirt: operating system hint for the VM."),
        ("kubevirt.io/allow-pod-bridge-network-live-migration",
         ["true"],
         "KubeVirt: allow live migration with pod bridge networks."),
    ],
    ("cilium.io", "CiliumNetworkPolicy"): [
        ("io.cilium/l2-announcer",
         [],
         "Cilium: L2 announcer selection."),
    ],
}


def _group(api_version):
    if "/" in (api_version or ""):
        return api_version.rsplit("/", 1)[0]
    return api_version or ""


def _norm(items):
    out = []
    for key, values, desc in items:
        out.append({"key": key, "values": list(values), "description": desc})
    return out


def for_api_kind(api_version, kind):
    """Return all known annotations for one apiVersion/kind pair."""
    group = _group(api_version)
    items = []
    seen = set()
    for source in (GENERAL, GROUP.get(group, []), GROUP.get(api_version, []),
                   KIND.get((group, kind), []), KIND.get((api_version, kind), [])):
        for item in _norm(source):
            if item["key"] in seen:
                continue
            seen.add(item["key"])
            items.append(item)
    return items


def for_crd(crd):
    """Return annotations for a parsed Crd object."""
    if crd is None:
        return _norm(GENERAL)
    return for_api_kind(getattr(crd, "api_version", ""), getattr(crd, "kind", ""))


def labels_for_crd(crd=None):
    """Return Kubernetes label key suggestions."""
    items = []
    seen = set()
    for key, values, desc in KUBE_LABELS:
        if key in seen:
            continue
        seen.add(key)
        items.append({"key": key, "values": list(values), "description": desc})
    return items


def all_annotation_items():
    """Return every known annotation, deduplicated, in catalog order."""
    items = []
    seen = set()
    sources = [GENERAL]
    for group in GROUP.values():
        sources.append(group)
    for kind_items in KIND.values():
        sources.append(kind_items)
    for source in sources:
        for item in _norm(source):
            if item["key"] in seen:
                continue
            seen.add(item["key"])
            items.append(item)
    return items


def all_label_items():
    return labels_for_crd()


def find_item(key, labels=False):
    """Find one annotation or label item by key."""
    source = all_label_items() if labels else all_annotation_items()
    for item in source:
        if item["key"] == key:
            return item
    return None


def catalog():
    """Return a summary list used by docs and tests."""
    rows = []
    for group, items in sorted(GROUP.items()):
        for item in _norm(items):
            rows.append({"scope": group, **item})
    for (group, kind), items in sorted(KIND.items()):
        for item in _norm(items):
            rows.append({"scope": f"{group}/{kind}", **item})
    return rows


def all_bundled_covered():
    """Return CRDs that get at least one suggestion."""
    out = {}
    for b in BUNDLED:
        items = for_api_kind(b.api_version, b.label)
        if items:
            out[b.key] = [i["key"] for i in items]
    return out
