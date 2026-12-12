import unittest

from data_processor.prepared_features import (
    CURRENT_FEATURES,
    HISTORY_FEATURES,
    expected_feature_columns,
    prepare_feature_dataframe,
)


def make_record():
    record = {
        "wday": 1,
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
            column = f"{feature}_lag{lag}"
            if feature in {
                "event_name_1",
                "event_type_1",
                "event_name_2",
                "event_type_2",
            }:
                value = "No_event"
            else:
                value = 1
            lag_features[column] = value

    record["lag_features"] = lag_features
    return record


class TestPreparedFeatures(unittest.TestCase):
    def test_expected_feature_count(self):
        self.assertEqual(len(expected_feature_columns()), 1672)

    def test_prepare_supabase_records(self):
        result = prepare_feature_dataframe([make_record(), make_record()])
        self.assertEqual(result.shape, (2, 1672))

    def test_missing_lag_features_rejected(self):
        record = {feature: 1 for feature in CURRENT_FEATURES}
        with self.assertRaises(ValueError):
            prepare_feature_dataframe([record])


if __name__ == "__main__":
    unittest.main()
