# MS4 CI audit and remaining acceptance criteria

## Changes implemented in this snapshot

- GitHub Actions: pushes and pull requests run backend checks, Playwright Chromium browser tests, and Docker image builds.
- Docker context/path now references `src/frontend.M4`, replacing the nonexistent `src/frontend` location.
- Python backend coverage has a hard `--cov-fail-under=50` threshold and uploads XML/JUnit results.
- Added meaningful tests for the bounded evaluation-evidence logic and configured FastAPI import paths.
- Documentation explains the actual application location, test commands and outstanding manual configuration.

## Important: not yet demonstrated passing

This artifact was modified in an isolated environment without network package installation or Docker daemon.
A CI YAML file and threshold are **not proof** of a passing CI run or 50% measured coverage.
Open the first GitHub Actions run after pushing and use its measured coverage number and logs.

## Remaining risks / tasks

1. **CI green and >=50%:** Run `just ci` locally and GitHub Actions; debug actual dependency/test failures and raise coverage with substantive API/monitoring tests if needed. Do not lower threshold or exclude untested backend modules just to meet it.
2. **Backend coverage scope:** Current baseline covers the primary API, monitoring handoff and evaluation evidence. Confirm with TF whether additional agent implementation must be in coverage denominator.
3. **Promotion safety:** Existing tests assert that approval promotes the candidate even without verified model comparison. The proposed production-promotion safety gate and honest W&B comparison display are **not** applied. Implement/verify before production use, then update tests.
4. **No-manual-configuration startup:** `docker-compose.integration.yml` requires `secrets/turbo.env` and a host ADC path. Supply local-only safe defaults for an examiner-ready offline launch or document and agree an exception with the TF.
5. **Full end-to-end:** Browser Playwright tests use a fake API; run a real browser-to-container API smoke test in addition to CI mocked tests.
6. **Documentation:** Design files have stale `src/frontend` references, illustration metrics, and describe approval without comparison validation. Reconcile before final submission.
7. **Submission branch:** Push the reviewed implementation to `milestone4` and submit its full commit hash; deadline in prompt was Dec 1, 2026, 10 PM ET.
8. **Secrets:** Do not stage `.env`, credentials, `.pyc` or locally modified `.joblib` by default.
