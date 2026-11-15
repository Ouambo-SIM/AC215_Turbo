
# agentic_monitoring/app.py

from fastapi import FastAPI
from agentic_monitoring.main import main

app = FastAPI(
    title="Agentic Model Monitoring",
    version="1.0.0"
)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/run")
def run_monitoring():
    result = main()
    return result
