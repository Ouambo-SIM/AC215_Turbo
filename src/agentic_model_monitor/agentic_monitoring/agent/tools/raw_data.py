from supabase import create_client
import pandas as pd
import json
import re

def get_supabase_data(
SUPABASE_URL='https://zezfoedrdnqgvlrilvpk.supabase.co',
SUPABASE_KEY='sb_secret_6ladlFCB7ulwfNcf2Ju_yA_kZEIiV5k',
p=56,
date=None
):

    db = create_client(SUPABASE_URL, SUPABASE_KEY)
    response = (
            db.schema("public")
            .table("sales_records")
            .select("*", count="exact")
            .limit(1000)
            .execute()
        )

    print("Count:", response.count)
    df = pd.DataFrame(response.data)

    #flatten the lag_features_parsed column
    def parse_json_value(value):
        if pd.isna(value):
            return None
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value  # Keep the original value if it isn't valid JSON
        return value

    df["lag_features_parsed"] = df["lag_features"].apply(parse_json_value)
 

    def sales_quantity_price_lags(data):
        def is_sales_quantity(key):
            name = key.lower()
            return "sales" in name or "price" in name

        # Use the first row with parsed lag features to determine the columns.
        feature_dict = next(
            (x for x in data["lag_features_parsed"] if isinstance(x, dict)),
            {}
        )
        keys = [key for key in feature_dict if is_sales_quantity(key)]

        # Sort by lag number when present (e.g. lag_1, lag_2, ...).
        keys.sort(key=lambda key: int(re.search(r"\d+", key).group())
                if re.search(r"\d+", key) else float("inf"))
        keys = keys[:p]

        return pd.DataFrame(
            [
                {key: features.get(key) for key in keys}
                if isinstance(features, dict) else {}
                for features in data["lag_features_parsed"]
            ],
            index=data.index,
            columns=keys
        )

    sales_lag_df = sales_quantity_price_lags(df)
    # Keep all non-lag columns and append the selected sales quantity lags.
    other_columns = df.drop(
        columns=["lag_features", "lag_features_parsed"],
        errors="ignore"
    )

    sales_lag_df = pd.concat(
        [other_columns, sales_lag_df],
        axis=1
    )

    return sales_lag_df