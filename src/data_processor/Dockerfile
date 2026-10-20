FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim

WORKDIR /app

COPY pyproject.toml uv.lock /app/data_processor/

RUN uv sync --project /app/data_processor --locked

COPY . /app/data_processor

ENV PYTHONPATH=/app
ENV UV_PYTHON_DOWNLOADS=0

CMD ["uv", "run", "--project", "/app/data_processor", "--locked", "python", "-m", "data_processor.integration_demo"]
