FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim

WORKDIR /app
COPY pyproject.toml /app/data_processor/pyproject.toml
# Resolve dependencies at build time. Run `uv lock` locally and commit the
# refreshed uv.lock before switching back to `--locked` for production.
RUN uv sync --project /app/data_processor
COPY . /app/data_processor
ENV PYTHONPATH=/app
ENV UV_PYTHON_DOWNLOADS=0
CMD ["uv", "run", "--project", "/app/data_processor", "--no-sync", "python", "-m", "data_processor.integration_demo"]
