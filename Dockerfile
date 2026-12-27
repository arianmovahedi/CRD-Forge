# crdforge container: TUI in a web terminal (ttyd), docs web page,
# per-user login/config editor, and object storage/Git tooling.
FROM python:3.12-slim

ARG TTYD_VERSION=1.7.7
ARG KUBECTL_VERSION=1.32.0
ARG HELM_VERSION=3.16.4
ARG KIND_VERSION=0.25.0
ARG YQ_VERSION=4.44.3
ARG ARGOCD_VERSION=2.13.2
ARG CILIUM_VERSION=0.16.24
ARG VELERO_VERSION=1.15.0
ARG VAULT_VERSION=1.18.2
ARG RCLONE_VERSION=1.68.2
ARG CRANE_VERSION=0.20.2
ARG MC_VERSION=RELEASE.2025-08-13T08-35-41Z

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TERM=xterm-256color \
    CRDFORGE_DB=/work/crdforge.db \
    CRDFORGE_USERS_HOME=/work/users \
    CRDFORGE_WORKSPACES_HOME=/work/workspaces \
    CRDFORGE_ADMIN_PORT=8090 \
    CRDFORGE_AUTH_REQUIRED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash ca-certificates curl git gnupg jq nano vim-tiny sqlite3 \
        skopeo unzip tar gzip openssh-client postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# ttyd turns any command into a web terminal. Debian stable does not package
# it, so download the static release binary for this CPU architecture.
RUN set -eux; \
    ARCH="$(uname -m)"; \
    case "$ARCH" in \
        x86_64|amd64) TTYD_ARCH="x86_64" ;; \
        aarch64|arm64) TTYD_ARCH="aarch64" ;; \
        *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/ttyd \
        "https://github.com/tsl0922/ttyd/releases/download/${TTYD_VERSION}/ttyd.${TTYD_ARCH}"; \
    chmod +x /usr/local/bin/ttyd; \
    ttyd --version

# Kubernetes, GitOps, and object storage CLIs for the builder and services.
# Retry each download. Download URLs point to GitHub release assets where
# possible, because some project vanity URLs block or time out in containers.
RUN set -eux; \
    ARCH="$(uname -m)"; \
    case "$ARCH" in \
        x86_64|amd64) DEB_ARCH="amd64"; GO_ARCH="x86_64" ;; \
        aarch64|arm64) DEB_ARCH="arm64"; GO_ARCH="arm64" ;; \
        *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;; \
    esac; \
    CURL="curl -fsSL --retry 5 --retry-delay 3 --retry-all-errors --connect-timeout 30"; \
    $CURL -o /usr/local/bin/kubectl \
        "https://dl.k8s.io/release/v${KUBECTL_VERSION}/bin/linux/${DEB_ARCH}/kubectl"; \
    $CURL -o /usr/local/bin/kubeadm \
        "https://dl.k8s.io/release/v${KUBECTL_VERSION}/bin/linux/${DEB_ARCH}/kubeadm"; \
    chmod +x /usr/local/bin/kubectl /usr/local/bin/kubeadm; \
    $CURL "https://get.helm.sh/helm-v${HELM_VERSION}-linux-${DEB_ARCH}.tar.gz" -o /tmp/helm.tgz; \
    tar -xzf /tmp/helm.tgz -C /tmp; \
    mv "/tmp/linux-${DEB_ARCH}/helm" /usr/local/bin/helm; \
    rm -rf /tmp/helm.tgz /tmp/linux-*; \
    $CURL -o /usr/local/bin/kind \
        "https://github.com/kubernetes-sigs/kind/releases/download/v${KIND_VERSION}/kind-linux-${DEB_ARCH}"; \
    $CURL -o /usr/local/bin/yq \
        "https://github.com/mikefarah/yq/releases/download/v${YQ_VERSION}/yq_linux_${DEB_ARCH}"; \
    $CURL -o /usr/local/bin/argocd \
        "https://github.com/argoproj/argo-cd/releases/download/v${ARGOCD_VERSION}/argocd-linux-${DEB_ARCH}"; \
    $CURL "https://github.com/cilium/cilium-cli/releases/download/v${CILIUM_VERSION}/cilium-linux-${DEB_ARCH}.tar.gz" -o /tmp/cilium.tgz; \
    tar -xzf /tmp/cilium.tgz -C /tmp; \
    mv /tmp/cilium /usr/local/bin/cilium; \
    $CURL "https://github.com/vmware-tanzu/velero/releases/download/v${VELERO_VERSION}/velero-v${VELERO_VERSION}-linux-${DEB_ARCH}.tar.gz" -o /tmp/velero.tgz; \
    tar -xzf /tmp/velero.tgz -C /tmp; \
    mv "/tmp/velero-v${VELERO_VERSION}-linux-${DEB_ARCH}/velero" /usr/local/bin/velero; \
    $CURL "https://releases.hashicorp.com/vault/${VAULT_VERSION}/vault_${VAULT_VERSION}_linux_${DEB_ARCH}.zip" -o /tmp/vault.zip; \
    unzip -q /tmp/vault.zip -d /tmp/vault; \
    mv /tmp/vault/vault /usr/local/bin/vault; \
    $CURL "https://downloads.rclone.org/v${RCLONE_VERSION}/rclone-v${RCLONE_VERSION}-linux-${DEB_ARCH}.zip" -o /tmp/rclone.zip; \
    unzip -q /tmp/rclone.zip -d /tmp/rclone; \
    mv "/tmp/rclone/rclone-v${RCLONE_VERSION}-linux-${DEB_ARCH}/rclone" /usr/local/bin/rclone; \
    $CURL -o /usr/local/bin/mc \
        "https://github.com/minio/mc/releases/download/${MC_VERSION}/mc.linux-${DEB_ARCH}.${MC_VERSION}"; \
    $CURL "https://github.com/google/go-containerregistry/releases/download/v${CRANE_VERSION}/go-containerregistry_Linux_${GO_ARCH}.tar.gz" -o /tmp/crane.tgz; \
    tar -xzf /tmp/crane.tgz -C /tmp; \
    mv /tmp/crane /usr/local/bin/crane; \
    chmod +x /usr/local/bin/kind /usr/local/bin/yq /usr/local/bin/argocd \
        /usr/local/bin/cilium /usr/local/bin/velero /usr/local/bin/vault \
        /usr/local/bin/rclone /usr/local/bin/mc /usr/local/bin/crane; \
    rm -rf /tmp/cilium.tgz /tmp/velero.tgz /tmp/vault.zip /tmp/vault \
        /tmp/rclone.zip /tmp/rclone /tmp/crane.tgz; \
    kubectl version --client; helm version; kind --version; jq --version; yq --version

# AWS CLI for S3-compatible object storage.
RUN pip3 install --no-cache-dir awscli "psycopg[binary]>=3.1" "cryptography>=41"

WORKDIR /app

# Install the package with its runtime dependencies (click, PyYAML,
# fastapi, uvicorn).
COPY pyproject.toml README.md ./
COPY crdforge_py ./crdforge_py
RUN pip3 install --no-cache-dir .

COPY docker-entrypoint.sh /usr/local/bin/crdforge-entrypoint
RUN chmod +x /usr/local/bin/crdforge-entrypoint \
    && ln -sf /usr/local/bin/crdforge /crdforge \
    && useradd -m -u 1000 crdforge \
    && mkdir -p /work /work/users /work/workspaces \
    && chown -R crdforge:crdforge /work /app

USER crdforge
WORKDIR /work

# 7681: crdforge TUI in a web terminal (ttyd)
# 8999: interactive docs page, login, config editor, and user admin
# 8090: monitoring admin panel (separate hostname and root token)
EXPOSE 7681 8999 8090

ENTRYPOINT ["/usr/local/bin/crdforge-entrypoint"]
