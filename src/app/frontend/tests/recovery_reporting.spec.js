const { test, expect } = require("@playwright/test");
const { installFakeApi } = require("./fakeApi");

const id = "recovery-test";
const uri = `gs://test-bucket/training-runs/${id}/model.joblib`;
const experiment = {experiment_id: id, artifact_ref: uri, metric_comparison: [],
  recovery_evidence: {policy: "unknown_category_persistence_v1", experiment_id: id,
    artifact_uri: uri, artifact_sha256: "a".repeat(64), workspace_id: "test",
    reference_model_uri: "gs://test-bucket/everfit/workspaces/test/models/reference/model.pkl",
    evaluation_split: "chronological_holdout_20_percent", evaluation_rows: 40,
    inference_rows: 199, candidate_rmse: 3.9247, persistence_rmse: 5.4406}};
const report = {experiments: [experiment], findings: [
  {category: "model_performance", severity: "warning", summary: "Candidate underperforms persistence"},
  {category: "data_drift", severity: "warning", summary: "Price shifted"}],
  recommendation: {action: "REQUEST_HUMAN_REVIEW", requires_approval: true}};

test("recovery presentation uses verified metrics and decision state", async ({page}) => {
  await installFakeApi(page);
  await page.goto("/index.html");
  const result = await page.evaluate(r => ({
    pending: recoveryPresentation(r, null), approved: recoveryPresentation(r, "approve"),
    rejected: recoveryPresentation(r, "reject"), failed: recoveryPresentation(r, "not_promoted"),
    findings: recoveryDisplayFindings(r), eligible: !!bestExperiment(r),
  }), report);
  expect(result.eligible).toBe(true);
  expect(result.pending.recommendation.requires_approval).toBe(true);
  expect(result.approved.recommendation.requires_approval).toBe(false);
  expect(result.approved.recommendation.summary).toContain("approved and promoted");
  expect(result.rejected.recommendation.summary).toContain("retained");
  expect(result.failed.recommendation.summary).toContain("did not complete");
  expect(result.findings.map(f => f.category)).toEqual(["data_drift", "inference_recovery"]);
  expect(result.findings[1].summary).toContain("27.9% lower error vs persistence");
  expect(result.findings[1].summary).toContain("Production RMSE unavailable");
});

test("recovery card displays real metrics instead of an empty table", async ({page}) => {
  await installFakeApi(page);
  await page.goto("/index.html");
  await page.evaluate(e => renderExperiments([e]), experiment);
  const card = page.locator('[data-recovery-report="true"]');
  await expect(card).toHaveCount(1);
  await expect(card).toContainText("3.9247");
  await expect(card).toContainText("5.4406");
  await expect(card).toContainText("Unavailable");
  await expect(card).not.toContainText("No metrics returned");
});

test("invalid recovery evidence does not become eligible", async ({page}) => {
  await installFakeApi(page);
  await page.goto("/index.html");
  const invalid = {...experiment, recovery_evidence: {...experiment.recovery_evidence, candidate_rmse: 8}};
  expect(await page.evaluate(e => !!bestExperiment({experiments: [e]}), invalid)).toBe(false);
});


test("recovery uses the original full-width table styling and approved result metrics", async ({page}) => {
  await installFakeApi(page);
  await page.goto("/index.html");

  // Enter the actual dashboard using the existing mock API.
  await page.click("#openUploadModalBtn");
  await page.setInputFiles(
    "#fileInput", require("./fakeApi").modelFile()
  );
  await page.click("#submitUploadBtn");
  await expect(page.locator("#evaluationView")).toBeVisible();
  await page.evaluate(e => {
    renderExperiments([e]);
    state.experiment = {incident_id: "recovery-ui-test", experiments: [e]};
    state.decision = "approve";
    renderFinal("approve", "approved-test-model", false);
    setStep(6);
  }, experiment);
  const comparison = page.locator('[data-recovery-report="true"] table.exp-table');
  await expect(comparison).toHaveCount(1);
  await expect(comparison).toContainText("Persistence benchmark");
  await expect(comparison).toContainText("3.9247");
  const final = page.locator('#finalSection table[data-recovery-final="true"].exp-table');
  await expect(final).toHaveCount(1);
  await expect(final).toContainText("3.9247");
  await expect(final).toContainText("5.4406");
  await expect(final).toContainText("27.9%");
  await expect(final).not.toContainText("Unavailable");
  await expect(final.locator("tbody tr")).toHaveCount(3);

  const details = page.locator(
    '#finalSection details[data-recovery-details="true"]'
  );

  await expect(details).toHaveCount(1);
  await expect(details).not.toHaveAttribute("open", "");
  await expect(details.locator("p").first()).not.toBeVisible();

  await expect(page.locator("#finalSection")).toBeVisible();
  await expect(details.locator("summary")).toBeVisible();
  await details.locator("summary").click();
  await expect(details).toHaveAttribute("open", "");

  await expect(details).toContainText("Production RMSE: Unavailable");
  await expect(details).toContainText("Held-out observations: 40");
  await expect(details).toContainText("Candidate inference checks: 199");
  await expect(details.locator("p").first()).toBeVisible();

  await details.locator("summary").click();
  await expect(details).not.toHaveAttribute("open", "");
  await expect(details.locator("p").first()).not.toBeVisible();
  await page.evaluate(() => {
    state.decision = "reject";
    renderFinal("reject", "previous-test-model", false);
  });
  await expect(final).toHaveCount(0);
  await expect(details).toHaveCount(0);
});
