# syntax=docker/dockerfile:1
# One process, `adventopia`: the Telegram bot. The places and hikes are inside the package, so it needs only
# Telegram, and for a hike the public forecast and notices.
#
# The Python, pinned to the patch: the same commit builds the same runtime.
FROM python:3.14.11-slim-trixie

# uv, pinned. Keep it equal to setup-uv's `version` in .github/workflows/ci.yml.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

# Debian's fixes: Docker Hub stops rebuilding a patch tag once the next one is out. Then tini as PID 1, which passes
# Docker's stop signal on to the bot.
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates tini \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 app

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

# The locked dependencies first, so that a code change doesn't install them again. --locked fails when uv.lock is stale.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src/ src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# The database's volume mounts here. Made now and owned by `app`, so that a new volume belongs to it too.
RUN mkdir -p /data && chown app:app /data
USER app
ENV DATA_DIR=/data

# Healthy while Telegram answers: the bot asks it for news every ten seconds or so, and notes when it answered.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=1s --retries=3 \
  CMD ["python", "-c", "import os, time; assert time.time() - os.stat('/tmp/adventopia-alive').st_mtime < 60"]

# The commit that the image is built from, if the build names it. Down here, so that a new one builds nothing again.
ARG REVISION=""
LABEL org.opencontainers.image.title="adventopia" org.opencontainers.image.licenses="MIT AND ODbL-1.0" \
      org.opencontainers.image.revision="$REVISION"
ENTRYPOINT ["tini", "--"]
CMD ["adventopia"]
