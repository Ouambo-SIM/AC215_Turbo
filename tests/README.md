# Milestone 4 Testing

## Purpose

Our project uses pytest to test backend components and
generate coverage reports.

The tests run locally and automatically through GitHub Actions.

## Test Organization

### Unit Tests — tests/unit/

Tests individual functions without external services.

Example:
- Flattening the first 56 lag periods
- Validating incorrect timestamps
- Rejecting malformed historical data

### Integration Tests — tests/integration/

Tests interactions between components.

Example:
- The monitoring agent imports the Data Processor
- A mocked Supabase response becomes a monitoring DataFrame

### System Tests — tests/system/

Tests application behavior through HTTP requests.

Example:
- FastAPI health endpoint
- Unknown job handling
- Invalid model uploads

These are API smoke tests, not full browser or cloud
end-to-end tests.

## Existing Tests

We retain the original tests inside:

src/data_processor/testing/

Pytest supports unittest.TestCase, so existing tests
do not need to be rewritten.

## Run Tests

From the repository root, activate a Python environment
with the test dependencies installed.

Run:

    just unit
    just integration
    just system
    just test
    just coverage

Alternatively:

    export PYTHONPATH="$PWD/src:$PWD/src/agentic_model_monitor"
    python -m pytest -q

## Code Coverage

Run:

    just coverage

The terminal displays coverage percentages.

The command also creates coverage.xml.

Our Milestone 4 requirement is at least 50% backend
and API coverage.

Coverage is calculated over the selected backend
codebase, not just the test files.

## CI

GitHub Actions runs automatically on pushes and
pull requests.

It performs:
- Python syntax checks
- Ruff lint checks
- Pytest execution
- Coverage reporting
- A minimum 50% coverage gate
- Static frontend Docker build

## External Services

Default CI tests do not require real Supabase,
OpenAI, GCS, W&B or Cloud Run credentials.

Integration tests mock external dependencies so
they run safely and consistently.

Live cloud integration requires separate manual
testing with authorized credentials.

Do not commit secrets to the repository.

## Important Limitations

The current system tests are API smoke tests.

The complete LLM-driven monitoring workflow, cloud
training and model deployment need additional tests.

Additional backend tests are required until the
full measured coverage reaches 50%.
