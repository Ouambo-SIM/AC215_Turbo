# Turbo dashboard

A static HTML/CSS/JavaScript dashboard served by nginx. API calls to `/api/*` are proxied to the FastAPI service, so browser requests use the same origin.

## Structure

| Path | Responsibility |
|---|---|
| `index.html` | Main interface |
| `css/styles.css` | Responsive layout and visual states |
| `js/api.js` | API requests and job polling |
| `js/upload.js` | Model file selection and client-side validation |
| `js/flow.js` | Evaluation, experiment and decision interactions |
| `js/render.js` | Findings, metrics and result views |
| `js/ui.js` | Loading states, feedback and notifications |
| `js/helpers.js`, `js/config.js` | Shared formatting and configuration |
| `tests/` | Playwright UI unit and browser tests |
| `screenshots/` | Screenshots of the application flow |
| `Dockerfile`, `nginx.conf` | nginx image and API reverse proxy |

## User flow

1. Upload a trusted `.pkl` or `.joblib` forecasting model.
2. Start evaluation and poll for results.
3. View findings and the monitoring recommendation.
4. Optionally run a model experiment and inspect comparison metrics.
5. Approve or reject a candidate, then view the recorded outcome.

Examples of the screens and interaction sequence are in the root [application design](../../../../design.md).

## Run and test

The real frontend and FastAPI backend start together from the **repository root**:

```bash
docker compose -f src/app/docker-compose.integration.yml up -d --build --wait
```

Open <http://127.0.0.1:8080>. This requires the configured `secrets/turbo.env` and host Google ADC credentials; see the root [README](../../../../README.md).

To run the browser tests from this directory:

```bash
npm ci
npx playwright install chromium
npm test
```

Playwright uses a fake API for deterministic UI tests, not the real cloud-backed agent. Full local tests from the repository root: `bash scripts/verify_local.sh`.
