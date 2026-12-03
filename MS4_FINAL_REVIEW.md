# Milestone 4 — Final verification and known limitations

This review distinguishes **passing automated checks** from a **live integrated cloud workflow**. It is not a claim that all external systems were tested.

## Verified previously by team on local Mac

- 128 Python tests passed; expanded measured API/backend coverage: **51.99%** (at that commit).
- Playwright browser tests previously passed (24 tests) using a fake API.
- Docker frontend/API had previously started and the read-only smoke test passed.
- Both `milestone4` and `feature/ms4-product-integration` pointed to commit `63533b92df54a9dc2f0b436d4888b4abd9f8f03c` before this documentation patch.

**Run all three jobs on the latest `milestone4` commit before submission.** These historical results are not a substitute for a fresh run.

## What still requires actual verification or implementation

1. **Literal zero-configuration startup:** `docker-compose.integration.yml` needs `secrets/turbo.env` and a Google ADC file on the host. The new demo script checks these and reports missing settings; it does not make them unnecessary. Confirm with TF whether cloud-backed credentials are acceptable for the demo, or design a distinct offline mock backend.
2. **Live evaluation / training handoff:** Offline tests and fake-API Playwright tests do not prove Cloud Run, W&B, OpenAI, Supabase, and GCS permissions or that the data processor output matches the separate trainer input contract. Coordinate a limited test with the component owners using safe test resources.
3. **Server-side model promotion:** `/decisions` accepts approval whenever a candidate file exists; it does not independently require verifiable metric comparisons before promotion. Restrict the demo to trusted users, test models and isolated storage; improve authorization and metric verification before exposing the app publicly.
4. **Unsafe model serialization:** `.pkl` / `.joblib` can execute Python code on deserialization; only accept files from trusted sources.
5. **API security:** No authenticated user accounts, durable multi-process job state, or rate limiting. Deployment-ready for local MS4 demo is different from public production readiness.
6. **Agent code coverage:** Some agent modules are 0% exercised in the offline suite despite a passing aggregate coverage gate. Do not delete meaningful files to inflate coverage.
7. **Wireframe provenance:** Seven dashboard screenshots are included and linked correctly, but separately supplied original MS1/MS2 design mockups were not identified. Confirm whether the included progression is accepted by the TF.

## Safe meeting checklist

```bash
uv sync --locked --python 3.13
uv run --locked just ci
(cd src/frontend.M4/src/frontend && npm ci && npx playwright install chromium && npm test)
python3 scripts/ms4_product_doctor.py
bash scripts/ms4_demo_check.sh
```

Only the last two commands need configured local cloud credentials. The demo check does **not** upload or approve a model.

## Credential-free simulated UI demo

For a containerized UI walkthrough that requires no secrets or Google credentials:

```bash
bash scripts/ms4_mock_demo.sh
```

This starts nginx and the project's **mock API** on <http://127.0.0.1:8081>. It demonstrates UI interactions and simulated results; it does **not** run the real FastAPI service, monitoring agent, Supabase, W&B, or Cloud Run. Use `bash scripts/ms4_demo_check.sh` (with configured private credentials) to check the real nginx-to-FastAPI connection. The mock demo is not evidence of successful real cloud integration.
