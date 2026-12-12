import json
import re

import pandas as pd


# Historical feature names supported by the monitoring view.
LAG_PATTERN = re.compile(
    r"^(Sales_Quantity|sell_price)_lag_?(\d+)$",
    re.IGNORECASE,
)

ALL_LAG_PATTERN = re.compile(r"(.+)_lag(\d+)", re.IGNORECASE)

NUMERIC_FEATURES = {
    "sales_quantity", "sell_price", "day_of_month",
    "month", "year", "wday", "snap_ca", "snap_tx", "snap_wi",
}

CANONICAL = {
    "sales_quantity": "Sales_Quantity",
    "sell_price": "sell_price",
}


def flatten_monitoring_records(records, lag_periods=56, include_all_lags=False):
    """Convert nested Supabase records into one monitoring DataFrame."""

    if type(lag_periods) is not int or not 1 <= lag_periods <= 512:
        raise ValueError("lag_periods must be between 1 and 512")

    if not records:
        raise ValueError("No sales records returned from Supabase")

    pattern = ALL_LAG_PATTERN if include_all_lags else LAG_PATTERN
    rows = []

    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"Record {index} must be a dictionary")

        lags = record.get("lag_features")

        # Handle both dictionaries and JSON strings.
        if isinstance(lags, str):
            try:
                lags = json.loads(lags)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Record {index}: invalid lag_features JSON"
                ) from exc

        if not isinstance(lags, dict):
            raise ValueError(
                f"Record {index}: lag_features must be a dictionary"
            )

        # Preserve original fields except the nested dictionary.
        row = {
            name: value
            for name, value in record.items()
            if name != "lag_features"
        }

        # Extract only sales and price lags 1 through 56.
        for name, value in lags.items():
            match = pattern.fullmatch(name)

            if not match:
                continue

            period = int(match.group(2))

            if not 1 <= period <= lag_periods:
                continue

            feature = CANONICAL.get(match.group(1).lower(), match.group(1))
            column = f"{feature}_lag{period}"

            if column in row:
                raise ValueError(
                    f"Record {index}: duplicate feature {column}"
                )

            row[column] = value

        rows.append(row)

    df = pd.DataFrame(rows)

    # Drift analysis requires chronological records.
    if "created_at" not in df.columns:
        raise ValueError("Missing created_at column")

    df["created_at"] = pd.to_datetime(
        df["created_at"],
        errors="coerce",
        utc=True,
    )

    if df["created_at"].isna().any():
        raise ValueError("Invalid or missing created_at timestamps")

    lag_columns = [
        column
        for column in df.columns
        if pattern.fullmatch(column)
    ]

    # Preserve categorical historical features for the agent.
    for column in lag_columns:
        match = pattern.fullmatch(column)
        if match.group(1).lower() not in NUMERIC_FEATURES:
            continue
        original = df[column]
        numeric = pd.to_numeric(original, errors="coerce")

        if (original.notna() & numeric.isna()).any():
            raise ValueError(f"Non-numeric values in {column}")

        df[column] = numeric

    # Allow a 30-row current window and an earlier reference.
    if len(df) < 32:
        raise ValueError(
            "Need at least 32 records for drift monitoring"
        )

    df = df.sort_values(
        "created_at",
        kind="stable",
    ).reset_index(drop=True)

    # Maintain consistent column ordering.
    regular_columns = [
        column
        for column in df.columns
        if column not in lag_columns
    ]

    lag_columns.sort(
        key=lambda column: (
            int(pattern.fullmatch(column).group(2)),
            column.lower(),
        )
    )

    return df[regular_columns + lag_columns]


def validate_monitoring_data(df, current_size=30):
    """Create a simple report about monitoring data quality."""

    issues = []

    if len(df) < current_size + 2:
        issues.append(
            f"Need at least {current_size + 2} records"
        )

    if "created_at" not in df.columns:
        issues.append("Missing created_at")
    elif pd.to_datetime(
        df["created_at"], errors="coerce", utc=True
    ).isna().any():
        issues.append("Invalid timestamps")

    lag_columns = [
        column
        for column in df.columns
        if LAG_PATTERN.fullmatch(column)
    ]

    if not lag_columns:
        issues.append("No flattened sales or price lag columns")

    missing_values = (
        int(df[lag_columns].isna().sum().sum())
        if lag_columns else 0
    )

    return {
        "ready_for_drift": len(issues) == 0,
        "rows": len(df),
        "lag_columns": len(lag_columns),
        "missing_lag_values": missing_values,
        "issues": issues,
    }


DEFAULT_MONITORING_TABLE = "Drift_Dataset"

# Columns written by src/sales_ingestion/inserter.py plus the fields the agent needs.
REQUIRED_SOURCE_COLUMNS = (
    "id",
    "created_at",
    "sales_quantity",
    "lag_features",
    "sell_price",
    "wday",
    "month",
    "day_of_month",
    "event_name_1",
    "event_type_1",
    "event_name_2",
    "event_type_2",
)

TABLE_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
MAX_MONITORING_ROWS = 1000


def validate_table_name(table):
    """Accept only a plain Postgres identifier (capitalization is preserved)."""
    if not isinstance(table, str) or not TABLE_NAME_PATTERN.fullmatch(table):
        raise ValueError(
            "Table name must start with a letter or underscore and contain only "
            "letters, digits and underscores (max 63 characters)"
        )
    return table


def check_monitoring_schema(records, lag_periods=128):
    """Check raw records against the ingestion schema and the agent's minimum needs.

    Returns the flattened DataFrame and the quality report. Raises ValueError with a
    message that is safe to show to users (it never contains credentials).
    """
    if not records:
        raise ValueError("The table is empty")

    columns = set(records[0]) if isinstance(records[0], dict) else set()
    missing = [c for c in REQUIRED_SOURCE_COLUMNS if c not in columns]
    if missing:
        raise ValueError("The table is missing required columns: " + ", ".join(missing))

    df = flatten_monitoring_records(
        records, lag_periods=lag_periods, include_all_lags=True
    )

    target = pd.to_numeric(df["sales_quantity"], errors="coerce")
    if (df["sales_quantity"].notna() & target.isna()).any():
        raise ValueError("Non-numeric values in sales_quantity")
    if target.notna().sum() < 32:
        raise ValueError("Need at least 32 records with sales_quantity")

    report = validate_monitoring_data(df)
    if not report["ready_for_drift"]:
        raise ValueError("Dataset not ready for monitoring: " + "; ".join(report["issues"]))
    return df, report


def _create_client(SUPABASE_URL, SUPABASE_KEY, timeout=None):
    from supabase import create_client

    if timeout is None:
        return create_client(SUPABASE_URL, SUPABASE_KEY)

    from supabase import ClientOptions

    return create_client(
        SUPABASE_URL,
        SUPABASE_KEY,
        options=ClientOptions(postgrest_client_timeout=timeout),
    )


def fetch_monitoring_records(
    SUPABASE_URL,
    SUPABASE_KEY,
    table=DEFAULT_MONITORING_TABLE,
    limit=MAX_MONITORING_ROWS,
    timeout=None,
):
    """Read-only: the newest `limit` rows of `table`. No writes are ever issued."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise ValueError("Supabase URL and key are required")
    validate_table_name(table)
    if type(limit) is not int or not 1 <= limit <= MAX_MONITORING_ROWS:
        raise ValueError(f"limit must be between 1 and {MAX_MONITORING_ROWS}")

    client = _create_client(SUPABASE_URL, SUPABASE_KEY, timeout=timeout)

    response = (
        client.schema("public")
        .table(table)
        .select("*")
        .order("id", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def get_supabase_data(
    SUPABASE_URL,
    SUPABASE_KEY,
    p=56,
    date=None,
    include_all_lags=False,
    table=DEFAULT_MONITORING_TABLE,
):
    """Fetch sales records and return the monitoring DataFrame.

    Keeps the original function signature (table is a new optional argument).
    The date argument is retained but does not apply a filter.
    """

    records = fetch_monitoring_records(SUPABASE_URL, SUPABASE_KEY, table=table)

    return flatten_monitoring_records(
        records,
        lag_periods=p,
        include_all_lags=include_all_lags,
    )
