
FROM python:3.12-slim-bookworm

# Prevent apt from showing prompts
ENV DEBIAN_FRONTEND=noninteractive

# Python wants UTF-8 locale
ENV LANG=C.UTF-8

# Tell uv to copy packages from the wheel into the site-packages
ENV UV_LINK_MODE=copy
ENV UV_PROJECT_ENVIRONMENT=/.venv

# Install uv (Python package installer)
RUN pip install --no-cache-dir uv

WORKDIR /app

# Copy dependency files first for better layer caching
COPY pyproject.toml uv.lock* ./
COPY sample_preprocessor.py ./

# Install project dependencies
RUN uv sync --frozen --no-dev --python 3.12


COPY trainer/ ./trainer/


CMD ["/.venv/bin/python", "-m", "trainer.task"]



