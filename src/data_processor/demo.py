from pathlib import Path

from data_processor.pipeline import run_preprocessing
from data_processor.testing.test_m5_context import TestM5Context


def main():
    # Reuse the synthetic example data from our tests.
    example = TestM5Context(
        methodName="test_complete_preprocessing_pipeline"
    )
    example.setUp()

    print("Starting Section 3 preprocessing...")

    features = run_preprocessing(
        example.sales,
        example.calendar,
        example.prices,
        lags=2
    )

    output = Path("/app/output/demo_features.csv")
    output.parent.mkdir(parents=True, exist_ok=True)
    features.to_csv(output, index=False)

    print("Input rows:", len(example.sales))
    print("Output rows:", len(features))
    print("Feature columns:", len(features.columns))
    print("Output saved to:", output)


if __name__ == "__main__":
    main()
