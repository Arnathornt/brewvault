# The application image for Local (ADR 0015). F2 defines what Develop and Production run.
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1

# Dependencies first: this layer is rebuilt only when they change.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY README.md manage.py ./
COPY src ./src
COPY scripts ./scripts
RUN uv sync --locked --no-dev
# Builds app.css and leaves the Tailwind program out of the layer (ADR 0020).
RUN uv run --no-sync python scripts/tailwind.py && rm -rf .tools

ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --system app
USER app
