
FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PORT=8080

RUN pip install --no-cache-dir \
    fastapi \
    uvicorn \
    python-multipart \
    google-cloud-storage

COPY turbo_api.py ./

EXPOSE 8080

CMD ["python", "-m", "uvicorn", "turbo_api:app", "--host", "0.0.0.0", "--port", "8080"]
