# syntax=docker/dockerfile:1
# humpback-sonic by itself: the analyser, and nothing of Humpback's server. Built from this
# folder (`docker build analyser`). The models aren't in the image: they're downloaded on the
# first run into /models, which wants a volume.
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app

# Dependencies first (cached unless the lockfile changes), then the project itself.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

# The same user as Humpback's image (uid 1000), so the two can share the results' volume.
RUN useradd --system --uid 1000 --no-create-home --home-dir /app humpback \
    && mkdir -p /sonic /models /music \
    && chown humpback /sonic /models

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HUMPBACK_SONIC_DB=/sonic/sonic.db \
    HUMPBACK_SONIC_MODELS=/models
USER humpback

# Fail the build if the analyser can't start (a missing library, say).
RUN humpback-sonic --version && python -c "import av, onnxruntime, tokenizers"

# Analyse /music, then look again every hour for what's new.
CMD ["humpback-sonic", "watch", "/music"]
