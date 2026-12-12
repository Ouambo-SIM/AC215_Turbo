# Sales Data Ingestion

This repository contains an early-stage sales-data preparation and ingestion workflow. It creates three versions of a sales dataset, stores the generated CSV files locally, and uses Supabase to make records from one of those datasets available through a database table.

The current implementation has three main parts:

1. **Dataset preparation:** `main.ipynb` generates the `Good`, `Drift`, and `removed_pattern` datasets from sales, calendar, and price data.
2. **Data ingestion:** `inserter.py` reads `Good_dataset.csv` and inserts its records into a Supabase table, one record every five seconds.
3. **Data retrieval:** `retriever sample.py` is a sample file that queries Supabase for the most recently inserted record (by descending `id`). This is meant to be used as a `template`

The three generated datasets have also been **manually uploaded to a Google Cloud Storage (GCS) bucket**. The supplied code does not download datasets from that bucket or automate uploads to it. Supabase is meant to be the final-state data pick up point for later components in the projects. For the project skeleton, the bucket is available for convenience

> **Project status:** This is the initial data preparation/ingestion stage, not a deployed end-to-end service. The provided files do not include a model-training pipeline.

## How the pieces fit together

```text
sales_train_evaluation.csv   calendar.csv   sell_prices.csv
             \                   |                /
                          main.ipynb
                              |
             +----------------+-------------------+
             |                |                   |
      Good_dataset.csv   Drift_dataset.csv   removed_pattern_dataset.csv
             |                |                   |
             +----------------+-------------------+
                              |
                 Manual upload to GCS bucket

Good_dataset.csv (local copy)
             |
         inserter.py
             |  one row every 5 seconds
             v
    Supabase: sales_records
             |
         retriever sample.py
             |
     Latest row (highest id)
```

**Important:** The GCS upload and the Supabase ingestion are currently separate steps. The inserter reads a **local CSV file mounted into Docker**, not a file from the bucket. It is also currently configured to ingest **only** `Good_dataset.csv`. To ingest other datasets into supabase, just update the dataset directory in `inserter.py`

## Technology stack

| Technology | Role in this repository |
| --- | --- |
| Python | Dataset preparation, ingestion, and retrieval |
| pandas and NumPy | Tabular transformations, lag features, and random permutations |
| DuckDB | Reading and querying the source sales CSV files |
| scikit-learn | Creating the non-shuffled train/test split used to select the output data |
| Jupyter Notebook / `ipykernel` | Dataset preparation in `main.ipynb` |
| Matplotlib | Listed as a dependency and imported by the notebook |
| Supabase and its Python client | Storing and retrieving sales records |
| `python-dotenv` | Reading Supabase credentials from the secrets file |
| Docker and Bash | Containerized environment and local bind mounts |
| `uv` | Python dependency installation from `pyproject.toml` and `uv.lock` |
| Google Cloud Storage | Storage for the three datasets, currently populated manually |

The project declares **Python >= 3.12** in `pyproject.toml`. The supplied `Dockerfile` uses **`python:3.14-slim-bookworm`** and runs `uv sync --locked`. See [`pyproject.toml`](pyproject.toml) for direct dependencies and [`uv.lock`](uv.lock) for resolved versions.

## Repository files

| File | Purpose |
| --- | --- |
| [`main.ipynb`](main.ipynb) | Builds the three dataset variants from the source sales, calendar, and price CSVs. |
| [`inserter.py`](inserter.py) | Reads a local prepared dataset, transforms each row into a Supabase record, clears existing rows, and inserts records sequentially. |
| [`retriever sample.py`](retriever.py) | Returns the row with the largest `id` from the Supabase table, or `None` if no row is returned. |
| [`Dockerfile`](Dockerfile) | Creates a Python/`uv` environment and opens an interactive Bash shell. |
| [`docker-shell.sh`](docker-shell.sh) | Builds the image and starts the container with the repository, secrets, and prepared datasets mounted. |
| [`.dockerignore`](.dockerignore) | Excludes local environments, Git metadata, caches, and `.env` files from the Docker build context. |
| [`pyproject.toml`](pyproject.toml) | Declares the Python package metadata and dependencies. |
| [`uv.lock`](uv.lock) | Locks dependency versions for reproducible installation. |

**File naming:** The Docker script expects a file named exactly `Dockerfile` in the repository root. For Docker to apply the ignore rules automatically, the ignore file must be named exactly `.dockerignore` (with the leading dot).

## Dataset creation

The notebook requires these three source files, referenced by local paths in [`main.ipynb`](main.ipynb):

- `sales_train_evaluation.csv`
- `calendar.csv`
- `sell_prices.csv`

For a selected `store_id` and `item_id`, the notebook:

1. Filters the sales file to the selected store/item combination using DuckDB.
2. Unpivots the daily sales columns into observations with a `Sales_Quantity` value.
3. Joins the sales observations with calendar information and selling prices.
4. Replaces missing values in the four event name/type columns with `No_event`, orders observations by date, and creates `day_of_month`.
5. Generates **128 lags** for the columns passed into `make_lagged_features`, removes rows containing missing values, and keeps the specified present-day features along with the lagged features.
6. Uses `train_test_split(test_size=0.2, shuffle=False)` and returns the **last 20%** of the processed observations as the prepared dataset.

The notebook creates the following scenarios:

| Output file | How it is produced |
| --- | --- |
| `Good_dataset.csv` | Uses store `TX_2` and item `FOODS_3_825`. |
| `Drift_dataset.csv` | Uses store `CA_2` and item `FOODS_3_747`, a different store/item combination. |
| `removed_pattern_dataset.csv` | Starts from a copy of `Good_dataset` and independently permutes `Sales_Quantity_lag1` and `Sales_Quantity_lag7` using NumPy's random generator with seed `42`. |

These are **scenario labels from the notebook**. The supplied files do not include a statistical drift test or a model-performance comparison across the three scenarios.

The prepared datasets are written to CSV by the notebook. They are **not included among the supplied repository files** and need to be generated or supplied separately before running the inserter.

### Reproducing the dataset files

1. Obtain the three source CSVs listed above; their download source is not specified in this repository.
2. Open `main.ipynb` in a Jupyter-compatible environment with the project dependencies installed.
3. Update `sales_csv`, `calendar_csv`, and `price_csv` in the notebook to the locations of those source CSVs on your machine.
4. Update the three `to_csv(...)` destination paths to your desired output directory. To use the Docker script unchanged, place the outputs in the sibling directory described below.
5. Run the notebook cells in order. The generated CSV filenames must remain `Good_dataset.csv`, `Drift_dataset.csv`, and `removed_pattern_dataset.csv` if you want to follow the naming used in this README.

The notebook currently contains machine-specific Windows file paths, so **updating its paths is required on another machine**.

## Local setup and execution

### 1. Prerequisites

- Docker with permission to build and run containers.
- Bash for running `docker-shell.sh` (for example, a Linux or WSL shell).
- A Supabase project and credentials for it.
- An existing Supabase table named `sales_records` with a schema compatible with the records described below.
- A local copy of `Good_dataset.csv` or another of the three generated datasets, produced by the notebook.

The Docker image installs the project's Python dependencies using `uv`; you do not need to install those dependencies separately on your host to run the inserter in the container.

### 2. Create the sibling directories

**Run the Docker script from the repository root.** Its mount paths are relative to that directory. The expected host layout is:

```text
parent-directory/
├── sales-data-ingestion/           # this repository; directory name can differ
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── docker-shell.sh
│   ├── inserter.py
│   ├── retriever.py
│   ├── main.ipynb
│   ├── pyproject.toml
│   └── uv.lock
├── secrets/
│   └── supabase
└── AC215 project prediction data/
    ├── Good_dataset.csv
    ├── Drift_dataset.csv
    └── removed_pattern_dataset.csv
```

The sibling folder **`AC215 project prediction data`** must have that exact name if you use `docker-shell.sh` without changing it. The source CSVs used by the notebook can be stored elsewhere, provided you update the notebook paths.

### 3. Configure Supabase credentials

Create a file named **`supabase`** (no file extension) inside the `secrets` sibling folder:

```dotenv
SUPABASE_URL=<your-supabase-project-url>
SUPABASE_SECRET_KEY=<your-supabase-secret-key>
```

Both keys are read by `inserter.py` using `python-dotenv`. The Docker script mounts the sibling `secrets` folder **read-only** at `/secrets`, so the inserter reads the credentials from `/secrets/supabase` without copying them into the Docker image.

**Never commit your actual secrets or API keys to Git.** Keep the sibling secrets folder outside this repository and do not put keys in the README.

### 4. Prepare the Supabase table

The scripts use a table named **`sales_records`**. The inserter sends these top-level fields:

```text
wday
month
event_name_1
event_type_1
event_name_2
event_type_2
sell_price
day_of_month
lag_features
```

`lag_features` is a nested JSON object containing every CSV column whose name contains `_lag`. Missing pandas values are converted to JSON-compatible `null` values before insertion.

The scripts also expect an `id` column in Supabase:

- `inserter.py` deletes records using the filter `id >= 0` before insertion.
- `retriever.py` orders by `id` descending to find the latest row.
- Since the inserter does not include `id` in its insert payload, the database must supply that value.

**The supplied repository files do not contain table-creation SQL, column type definitions, or database migrations.** Set up a compatible schema in your own Supabase project before running ingestion. In particular, `lag_features` needs to accept a JSON object, and the table must allow the fields sent by `prepare_record()`.

### 5. Build and enter the Docker environment

From the repository root, run:

```bash
bash docker-shell.sh
```

The script:

- Builds the image named `data_creation` from `Dockerfile`.
- Starts an interactive container, also named `data_creation`, with automatic removal when it exits.
- Mounts the repository at `/data_app`.
- Mounts `../secrets` read-only at `/secrets`.
- Mounts `../AC215 project prediction data` read-only at `/datasets`.

The image activates the `uv`-managed virtual environment in its interactive shell.

### 6. Insert sales records

Inside the container, run:

```bash
python inserter.py
```

The current inserter:

1. Loads `/datasets/Good_dataset.csv`.
2. Connects to Supabase using `/secrets/supabase`.
3. **Deletes existing records matching `id >= 0` from `sales_records` before beginning.**
4. Inserts CSV rows one at a time, with a **five-second pause after each successful insertion**.
5. Stops once it has iterated through the CSV. If an insertion raises an exception, it prints an error and raises the exception.

> **Data-loss warning:** Restarting `inserter.py` repeats the deletion step and starts again at the first CSV row. This is intentional in the current script, but do not run it against a table whose existing contents must be preserved.

The code does not rotate through all three dataset variants; its `DATA_PATH` currently points specifically to `Good_dataset.csv`. update this as needed.

### 7. Retrieve the latest record

The supplied [`retriever sample.py`](retriever.py) defines `get_latest_row()`, which executes the equivalent of:

```python
supabase.table("sales_records").select("*").order("id", desc=True).limit(1).execute()
```

It prints the returned record when run as a script, or prints `None` if the table query returns no records.



```bash
python retriever.py
```

This is a **single latest-row query**; there is no persistent consumer cursor or continuously running retrieval loop in the supplied file.

## Cloud Storage status

The following files have been manually uploaded to a **Google Cloud Storage bucket**:

- `Good_dataset.csv`
- `Drift_dataset.csv`
- `removed_pattern_dataset.csv`


## Current scope and limitations

- **One ingestion dataset:** `inserter.py` currently processes `Good_dataset.csv` only. This can be adjusted depending on scenario. later on, will need to automate scenario switching.
- **Database reset on each run:** ingestion begins by deleting records matching `id >= 0`; it does not resume from the last successfully inserted row.
- **Local files and mount paths:** `docker-shell.sh` expects the two sibling directories described above.
- **Hard-coded notebook paths:** source and output locations must be updated on a new machine.
