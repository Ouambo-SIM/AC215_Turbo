# Data processor tests

The data processor has unit and integration tests under this directory, including monitoring-data handoff and preprocessing validation. The shared test and coverage commands are maintained in [the root testing guide](../../../tests/README.md).

Run from the repository root:

```bash
uv sync --locked --python 3.13
uv run --locked just ci
```

For data-processor tests alone:

```bash
PYTHONPATH=src:src/agentic_model_monitor:src/app/api \
uv run --locked python -m pytest -q src/data_processor/testing
```

External Supabase and GCS access should be mocked in offline tests. Live integration tests require authorized credentials and isolated resources.
