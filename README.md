# Agentic Model Maintenance

## Project overview

This project explores how to maintain retail demand-forecasting models after deployment. Small and medium-sized retailers need reliable forecasts to plan inventory and promotions, but changing prices, promotions, seasonal patterns, and customer behavior can cause model performance to decline. Detecting a change is only the first step: investigating data quality, understanding forecast errors, evaluating retraining options, and recording findings can be time-consuming for teams without dedicated MLOps support.

The project's goal is to connect monitoring with evidence-based corrective action. Rather than only alerting when a model or its inputs change, the intended system gathers diagnostic information, evaluates alternatives in controlled experiments, and recommends production changes when those experiments show an improvement. The MS2-repository organizes this workflow into four components: `sales_ingestion`, `data_processor`, `agentic_model_monitor`, and `frontend`.

## Data sources and use

- **Monitoring data:** Model predictions paired with actual sales values. Comparing predictions with observed outcomes provides the basis for measuring forecast error and monitoring model performance.
- **Experimentation data:** The [M5 Competition dataset](https://github.com/Mcompetitions/M5-methods), which contains grouped daily unit sales for 3,049 products across the Hobbies, Foods, and Household categories and seven departments. The products span ten stores in California, Texas, and Wisconsin over approximately 5.4 years (about 1,971 days).
- **Key attributes:** Sales quantity, selling price, product ID, category, department, state, and event information.
- **Relevance:** M5 data supports experiments with stable data, distribution shifts, and features whose usefulness changes over time. It can help evaluate model performance and assess monitoring or agent recommendations under different scenarios.
- **Data quality and mitigation:** The model was trained using an engineered version of the original data. New records must pass through a compatible feature-processing pipeline so their schema and transformations match those used during training.

## Project components(MS2)

1. **Sales ingestion** — Prepares `Good`, `Drift`, and `removed_pattern` sales-data scenarios, then provides scripts for inserting prepared records into Supabase and retrieving the latest record. See the [sales ingestion README](src/sales_ingestion/README.md).
2. **Data processor** — Validates prepared feature records, expands nested lag features, and returns a consistent pandas DataFrame for downstream monitoring. See the [data processor README](src/data_processor/README.md).
3. **Agentic model monitor** — Compares reference and current tabular data for feature-level drift and can store monitoring metrics in Google Cloud Storage. Its current example uses synthetic data. See the [agentic model monitor README](src/agentic_model_monitor/README.md).
4. **Frontend** — Serves the Signalflow static dashboard through Nginx, providing a visual interface for monitoring and model-maintenance tracking. See the [frontend README](src/frontend/README.md).

Further details about each component's functionality, setup, and current integration status can be found in its respective README.

## Current scope

The components represent stages of the intended maintenance workflow, but they are not yet an end-to-end automated system. In particular, the monitor still demonstrates feature drift with synthetic data, and the integration between the processor's real output and monitoring needs to be completed. Monitoring model drift by comparing predictions with actual outcomes, and using controlled experiments to recommend corrective actions, remain part of the broader project goal.
