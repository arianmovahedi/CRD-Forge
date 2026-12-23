# crdforge container: TUI in a browser terminal (ttyd) + docs web page.
FROM python:3.12-slim

ARG TTYD_VERSION=1.7.7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TERM=xterm-256color

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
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

WORKDIR /app

# Install the package with its runtime dependencies (click, PyYAML,
# fastapi, uvicorn).
COPY pyproject.toml README.md ./
COPY crdforge_py ./crdforge_py
RUN pip3 install --no-cache-dir .

COPY docker-entrypoint.sh /usr/local/bin/crdforge-entrypoint
RUN chmod +x /usr/local/bin/crdforge-entrypoint \
    && useradd -m -u 1000 crdforge \
    && mkdir -p /work \
    && chown -R crdforge:crdforge /work /app

USER crdforge
WORKDIR /work

# 7681: crdforge TUI in a web terminal (ttyd)
# 8999: interactive docs page (crdforge doc --web)
EXPOSE 7681 8999

ENTRYPOINT ["/usr/local/bin/crdforge-entrypoint"]
