"""Configurable ingestion transformations; never fit model encoders here."""
import pandas as pd
from .config import CustomerConfig

def expected_columns(cfg: CustomerConfig):
    f=cfg.features
    if f.mode == "nested_lags":
        return [*f.current, *(f"{name}_lag{lag}" for lag in range(1,f.lag_count+1) for name in f.history)]
    return []

def prepare_records(records: list[dict], cfg: CustomerConfig) -> tuple[pd.DataFrame, dict]:
    if not records:
        raise ValueError("No records to preprocess")
    f=cfg.features
    df = pd.DataFrame(records)
    if f.mode == "nested_lags":
        flattened = []
        expected = expected_columns(cfg)
        for row in records:
            nested = row.get("lag_features")
            if not isinstance(nested, dict):
                raise ValueError("Missing or invalid lag_features dictionary")
            collision = set(nested) & (set(row) - {"lag_features"})
            if collision:
                raise ValueError(f"Nested feature collision: {sorted(collision)[:4]}")
            flattened.append({**{k:v for k,v in row.items() if k!="lag_features"}, **nested})
        df=pd.DataFrame(flattened)
        missing=[col for col in expected if col not in df]
        if missing:
            raise ValueError(f"Missing {len(missing)} features, including {missing[:5]}")
        columns=expected
    elif f.mode == "raw_timeseries":
        necessary=[f.date_column, *f.group_columns, *f.history]
        if f.target:
            necessary.append(f.target)
        missing=[col for col in necessary if col not in df]
        if missing:
            raise ValueError(f"Missing raw columns: {missing}")
        df[f.date_column]=pd.to_datetime(df[f.date_column], errors="raise", utc=True)
        df=df.sort_values([*f.group_columns,f.date_column], kind="stable").reset_index(drop=True)
        if df.duplicated([*f.group_columns,f.date_column]).any():
            raise ValueError("Duplicate observation date within a group")
        for lag in range(1, f.lag_count+1):
            for name in f.history:
                col=f"{name}_lag{lag}"
                df[col]=(df.groupby(f.group_columns, dropna=False)[name].shift(lag)
                         if f.group_columns else df[name].shift(lag))
        columns=[*f.current, *(f"{name}_lag{lag}" for lag in range(1,f.lag_count+1) for name in f.history)]
        if not f.current:
            columns=[n for n in df.columns if n not in f.exclude and n not in (f.target, "lag_features")]
        if f.target:
            columns.append(f.target)
        if f.drop_incomplete_history:
            lagcols=[f"{name}_lag{lag}" for lag in range(1,f.lag_count+1) for name in f.history]
            df=df.dropna(subset=lagcols)
    else:  # flat
        columns=[n for n in df.columns if n not in f.exclude and n != f.target]
        if f.target:
            columns.append(f.target)
    if len(columns)!=len(set(columns)):
        raise ValueError("Duplicate expected feature columns")
    missing=[c for c in columns if c not in df]
    if missing:
        raise ValueError(f"Missing columns: {missing[:6]}")
    out=df.loc[:,columns].copy()
    for name in f.nonnegative:
        if name not in out:
            raise ValueError(f"Missing nonnegative check column: {name}")
        vals=pd.to_numeric(out[name], errors="coerce")
        if vals.isna().any() or (vals<0).any():
            raise ValueError(f"Invalid nonnegative numeric column: {name}")
        out[name]=vals
    if out.isna().any().any():
        raise ValueError("Null values remain after preprocessing")
    if out.empty:
        raise ValueError("No usable output records after feature engineering")
    report={"customer_id":cfg.customer_id,"input_rows":len(records),"output_rows":len(out),"feature_count":len([c for c in out if c!=f.target]),"columns":list(out.columns),"mode":f.mode}
    return out,report
