const { test, expect } = require("@playwright/test");
const { installFakeApi, modelFile } = require("./fakeApi");

const artifact_ref = "gs://example-test-bucket/candidate.joblib";
async function showExperiment(page, result) {
  const { calls } = await installFakeApi(page, { experiment: result });
  await page.goto("/index.html");
  await page.click("#openUploadModalBtn");
  await page.setInputFiles("#fileInput", modelFile());
  await page.click("#submitUploadBtn");
  await expect(page.locator("#evaluationView")).toBeVisible();
  await page.click("#startExperimentBtn");
  await expect(page.locator("#decisionControls")).toBeVisible();
  return calls;
}

test("complete comparison with equal RMSE says no improvement, not incomplete", async ({ page }) => {
  const calls = await showExperiment(page, {
    experiment_id: "replay", artifact_ref,
    metric_comparison: [
      { metric: "rmse", baseline: 4.379933670664288, candidate: 4.379933670664288 },
      { metric: "bias", baseline: 2.72, candidate: 2.72 },
    ],
  });
  await expect(page.locator("#approveBtn")).toBeDisabled();
  await expect(page.locator("#approvalHint")).toContainText("Comparison complete");
  await expect(page.locator("#recApproval")).toContainText("No improvement");
  await expect(page.locator("#toastWrap")).toContainText("Comparison completed");
  expect(calls.some(c => c.path === "/decisions")).toBe(false);
});

test("missing model-comparison evidence remains incomplete", async ({ page }) => {
  await showExperiment(page, { experiment_id: "missing", artifact_ref, metric_comparison: [] });
  await expect(page.locator("#approveBtn")).toBeDisabled();
  await expect(page.locator("#approvalHint")).toContainText("Approval unavailable");
  await expect(page.locator("#toastWrap")).toContainText("Candidate comparison is incomplete");
});

test("verified lower RMSE remains eligible for human approval", async ({ page }) => {
  await showExperiment(page, {
    experiment_id: "improved", artifact_ref,
    metric_comparison: [{ metric: "rmse", baseline: 4.3799, candidate: 3.1780 }],
  });
  await expect(page.locator("#approveBtn")).toBeEnabled();
});
