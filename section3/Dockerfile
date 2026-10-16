FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim

WORKDIR /app

COPY . /app/section3

ENV PYTHONPATH=/app
ENV UV_PYTHON_DOWNLOADS=0

RUN uv sync --project /app/section3 --locked

CMD ["uv", "run", "--project", "/app/section3", "--locked", "python", "-m", "section3.demo"]
