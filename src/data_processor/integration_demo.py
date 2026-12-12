"""Demonstrate the Section 2 -> Data Processor -> Section 4 data contract."""

from data_processor.prepared_features import HISTORY_FEATURES, prepare_feature_dataframe


def build_example_record(offset: int = 0) -> dict:
    """Create one record using the structure written by sales_ingestion."""
    record = {
        "wday": 3,
        "month": 5,
        "event_name_1": "No_event",
        "event_type_1": "No_event",
        "event_name_2": "No_event",
        "event_type_2": "No_event",
        "sell_price": 3.98,
        "day_of_month": 15,
    }

    lag_features = {}
    for lag in range(1, 129):
        for feature in HISTORY_FEATURES:
            name = f"{feature}_lag{lag}"
            if feature == "Sales_Quantity":
                value = 10 + offset + lag
            elif feature == "sell_price":
                value = 3.98
            elif feature in {
                "event_name_1",
                "event_type_1",
                "event_name_2",
                "event_type_2",
            }:
                value = "No_event"
            elif feature.startswith("snap_"):
                value = 0
            elif feature == "year":
                value = 2016
            elif feature == "month":
                value = 5
            elif feature == "wday":
                value = ((lag - 1) % 7) + 1
            elif feature == "day_of_month":
                value = ((lag - 1) % 28) + 1
            else:
                value = 0
            lag_features[name] = value

    record["lag_features"] = lag_features
    return record


def main() -> None:
    records = [build_example_record(0), build_example_record(1), build_example_record(2)]
    features = prepare_feature_dataframe(records)

    print("=== DATA PROCESSOR INTEGRATION DEMO ===")
    print()
    print("Section 2-style records:", len(records))
    print("Processed DataFrame rows:", len(features))
    print("Processed feature columns:", len(features.columns))
    print()
    print("Expected downstream type:")
    print(type(features))
    print()
    print("Ready for agentic_model_monitor.detect_data_drift()")


if __name__ == "__main__":
    main()
