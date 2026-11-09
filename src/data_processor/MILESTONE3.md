# Milestone 3 Data Processor — complete implementation guide

This adds two separate workflows:

**A. Customer data preparation:** a YAML-controlled, READ-ONLY Supabase snapshot, structural validation and feature engineering, DVC reproducibility, Parquet outputs and optional W&B logging.

**B. Trainer preprocessing builder:** JSON-controlled unfitted sklearn `ColumnTransformer`, generated from the approved customer feature schema, for the Vertex AI trainer to import and fit on training data only.

Do not confuse DVC with Vertex AI Pipelines. Vertex AI training orchestration, deployed prediction API, and project-wide Cloud Logging are owned by the broader team and are **not** satisfied solely by this module.

## Install from repo root

Python 3.13:

```bash
uv lock --project src/data_processor
uv sync --project src/data_processor
export PYTHONPATH="$PWD/src"
```

For DVC, install its CLI (`uv tool install dvc` or use a separate tooling environment). The repo's `dvc.yaml` expects `PYTHONPATH` to include `$PWD/src` when executing Python.

## Supabase connectivity

Find Supabase Project URL in Settings > API and create a **least-privilege read-only credential** for the correct table. Never paste a service role key into chat, YAML, or Git. For local run set:

```bash
export SUPABASE_URL="https://YOUR-PROJECT.supabase.co"
export SUPABASE_KEY="YOUR_READ_ONLY_KEY"
```

Ensure RLS allows the key/role to SELECT the intended table. The screen showing Healthy does not verify the table contents or permissions.

Test the connection using a read-only snapshot:

```bash
uv run --project src/data_processor python -m data_processor.pipeline_cli snapshot --config configs/customer_m5.yaml --output data/snapshots/m5.jsonl
```

The snapshot has no artificial sleep or DELETE. It reads pages of <=1000, sorted by a unique `order_column`. If customer records change during pagination, a fully consistent snapshot requires a database snapshot/export mechanism; this starter is best for small controlled datasets.

## Reproduce preprocessing using a SAVED snapshot

```bash
uv run --project src/data_processor python -m data_processor.pipeline_cli preprocess --config configs/customer_m5.yaml --snapshot data/snapshots/m5.jsonl --output data/processed/m5.parquet --report data/reports/m5.json --trainer-config configs/generated/m5_trainer.json --wandb
```

Omit `--wandb` to run offline. `WANDB_API_KEY` is required for online W&B logging. Snapshot SHA-256, config and output metrics are recorded.

With DVC initialized and an existing snapshot:

```bash
dvc init
dvc repro preprocess_m5
```

To intentionally refresh from Supabase, run `dvc repro -f snapshot_m5`, then `dvc repro preprocess_m5`. DVC's full stage graph on initial run will fetch live data. Commit DVC metadata and lockfiles; configure a DVC remote to preserve versions of snapshot/output files.

## Trainer contract

```python
import json
from pathlib import Path
from data_processor.preprocessor_builder import preprocessor_builder

config = json.loads(Path("configs/generated/m5_trainer.json").read_text())
transformer = preprocessor_builder(config)  # unfitted
# Trainer: Pipeline([("preprocess", transformer), ("model", ...)]).fit(X_train, y_train)
# Save the entire fitted pipeline with joblib and deploy it with the model.
```

To store a generated JSON in GCS, upload it using GCS tooling and pass the immutable GCS URI/object version to the trainer. GCS storage is not automatically configured by this module.

## Agent tools

`agent_tools.py` exposes a lightweight metadata decorator and safe functions for local approved configs. It is **not an agent runtime or an LLM registration**, and an actual framework adapter is needed to expose these to an LLM. Do not allow arbitrary customer-controlled paths or arbitrary SQL.

## Docker live code changes

`docker-compose.dev.yml` bind-mounts source to `/workspace/src/data_processor`, while the image's virtual environment remains in `/app/data_processor/.venv`. Once the image is built:

```bash
docker compose -f docker-compose.dev.yml run --build --rm data-processor
# edit source, rerun WITHOUT build:
docker compose -f docker-compose.dev.yml run --rm data-processor
```

Rebuild when dependency packages change.

## Tests

```bash
PYTHONPATH="$PWD/src" python -m unittest discover -s src/data_processor/testing -p 'test_*.py' -v
```

Unit tests use mocked Supabase GET calls. Real integration requires your configured database and credentials.

## Milestone 3 notes

- Existing old demo retained as offline example.
- No destructive database writes.
- Customer YAML controls allowed schema; generated trainer JSON controls fitted sklearn preprocessing.
- DVC preprocessing is separate from required Vertex AI Pipelines.
- Vertex AI training code must import `preprocessor_builder` and save the fitted pipeline.
- Training/serving must agree on target and feature columns. M5 `sales_records` may not contain the label for next-day sales; confirm with team before training.

## Package-lock note

The original `uv.lock` from Milestone 2 is intentionally not included in this patch because it only covers pandas. This sandbox cannot contact PyPI to generate an updated lock. From your machine with internet, run `uv lock --project src/data_processor` and commit the generated `uv.lock`. If using W&B, install the optional extra with `uv sync --project src/data_processor --extra tracking`; GCS publishing uses `--extra cloud`.

## Actual Supabase access still needed

Provide the **table name, column list/types and an example non-sensitive row structure**. Keep `SUPABASE_KEY` secret and configure it only in your local `.env` or secret manager. The API URL alone does not prove read privileges or populated rows.
