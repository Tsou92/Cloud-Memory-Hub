# syntax=docker/dockerfile:1
FROM docker:28.5.2-cli@sha256:625d9431a9f54c5a2bc90f24f0e1c3d55b1349fd857dd85035f98c2c9acbdd4d AS docker-cli

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS source
RUN apt-get -o Acquire::Retries=0 update \
    && apt-get -o Acquire::Retries=0 upgrade -y \
    && apt-get -o Acquire::Retries=0 install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
COPY scripts/__init__.py scripts/check_repository.py scripts/prepare_upstream.py ./scripts/
COPY upstream ./upstream
RUN python -m scripts.prepare_upstream

FROM node:24.10.0-bookworm-slim@sha256:b8d2197aff9129d16c801a3e3e1b2a873c4946480f5a310f38056df2268c38d9 AS web
RUN npm install --global pnpm@11.24.0
WORKDIR /workspace/apps/console
COPY apps/console/package.json apps/console/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY apps/console ./
RUN pnpm run build

FROM web AS web-tests
RUN pnpm run typecheck && pnpm test

FROM source AS python-build
RUN python -m pip install --no-cache-dir uv==0.12.5
RUN python .local/upstream/hy-memory/memhub/scripts/fetch_embedding_model.py \
    --target /embedding-assets
COPY apps/hub ./apps/hub
ENV UV_PROJECT_ENVIRONMENT=/opt/cmh/venv
RUN uv sync --locked --no-dev --no-editable --directory apps/hub
# Check the installed package, not a source directory absent from the final image.
RUN /opt/cmh/venv/bin/python -c \
    "import shutil; from one_memory.embedding_assets import resolve_asset_dir, verify_assets; shutil.copytree('/embedding-assets', resolve_asset_dir(), dirs_exist_ok=True); verify_assets()"
RUN /opt/cmh/venv/bin/cloud-memory-connector --help > /dev/null
RUN /opt/cmh/venv/bin/python -c \
    "from importlib.resources import files; r=files('cloud_memory_hub.onboarding'); assert all(r.joinpath(n).is_file() for n in ('connect.py','install.sh','install.ps1'))"
RUN /opt/cmh/venv/bin/python -c \
    "from importlib.resources import files; p=files('cloud_memory_hub').joinpath('web_assets','hub-orb.png'); assert p.read_bytes().startswith(bytes.fromhex('89504e470d0a1a0a'))"

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS runtime
RUN apt-get -o Acquire::Retries=0 update \
    && apt-get -o Acquire::Retries=0 upgrade -y \
    && apt-get -o Acquire::Retries=0 install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home cmh \
    && mkdir -p /data /config /governance /backups /updates/requests /update-state \
    && chown 1000:1000 /data /config /governance /backups \
    && chown 1000:1000 /updates/requests \
    && chmod 755 /updates \
    && chmod 700 /data /config /governance /backups /updates/requests /update-state
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
COPY scripts/install_release_fetch.py scripts/install_local_docker.py /opt/cmh/update-tools/
COPY --from=python-build /opt/cmh/venv /opt/cmh/venv
COPY --from=web /workspace/apps/console/dist /opt/cmh/web
COPY --from=source /workspace/.local/upstream/hy-memory/memhub/LICENSE /opt/cmh/licenses/MemHub-LICENSE
COPY --from=source /workspace/.local/upstream/hy-memory/memhub/NOTICE /opt/cmh/licenses/MemHub-NOTICE
COPY --from=source /workspace/.local/upstream/hy-memory/memhub/THIRD_PARTY_NOTICES.md /opt/cmh/licenses/THIRD_PARTY_NOTICES.md
COPY LICENSE NOTICE /opt/cmh/licenses/
COPY upstream/manifest.json /opt/cmh/upstream-manifest.json
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    CMH_DATA_DIR=/data CMH_CONFIG_DIR=/config CMH_GOVERNANCE_DIR=/governance \
    ONE_MEMORY_WEB_DIR=/opt/cmh/web XDG_CACHE_HOME=/data/cache \
    HF_HOME=/data/cache/huggingface HF_HUB_DISABLE_TELEMETRY=1 ANONYMIZED_TELEMETRY=False
ARG CMH_REVISION=development
ENV CMH_REVISION=$CMH_REVISION
LABEL org.opencontainers.image.title="Cloud Memory Hub" \
    org.opencontainers.image.source="https://github.com/Tsou92/Cloud-Memory-Hub" \
    org.opencontainers.image.revision=$CMH_REVISION \
    io.cloud-memory-hub.update-protocol="1"
USER 1000:1000
# Validate model access as the runtime user, including cached asset permissions.
RUN /opt/cmh/venv/bin/python -c "from one_memory.embedding_assets import verify_assets; verify_assets()"
WORKDIR /data
EXPOSE 8800
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["/opt/cmh/venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8800/healthz', timeout=3)"]
ENTRYPOINT ["/opt/cmh/venv/bin/python", "-m", "cloud_memory_hub"]
CMD ["supervise"]
