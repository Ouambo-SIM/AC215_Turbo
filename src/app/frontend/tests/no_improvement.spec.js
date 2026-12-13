const { test, expect } = require("@playwright/test");
const { installFakeApi, modelFile } = require("./fakeApi");

const artifact_ref = "gs://example-test-bucket/candidate.joblib";
async function showExperiment(page, result, opts = {}) {
  const { calls } = await installFakeApi(page, { experiment: result, ...opts });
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


test("verified comparison supersedes stale reference-unavailable agent wording", async ({ page }) => {
  const calls = await showExperiment(page, {
    experiment_id: "saved-replay", artifact_ref,
    metric_comparison: [
      { metric: "rmse", baseline: 4.3799, candidate: 3.1780 },
      { metric: "bias", baseline: 2.72, candidate: -0.199 },
    ],
  }, { experimentNarrative: {
    executive_summary: "Reliable baseline comparison is not available.",
    recommendation: {
      action: "REQUEST_HUMAN_REVIEW", summary: "Reference unavailable",
      rationale: "No verified baseline exists", expected_benefit: "Not measured",
      risks: [], requires_approval: false,
    },
  } });
  await expect(page.locator("#recommendationHeading")).toHaveText("Verified experiment outcome");
  await expect(page.locator("#execSummary")).toContainText("production RMSE 4.3799");
  await expect(page.locator("#execSummary")).toContainText("candidate RMSE 3.1780");
  await expect(page.locator("#recRationale")).toContainText("candidate RMSE 3.1780");
  await expect(page.locator("#recBenefit")).toContainText("27.4%");
  await expect(page.locator("#recApproval")).toContainText("Requires human approval");
  await expect(page.locator("#recSummary")).not.toContainText("unavailable");
  await expect(page.locator("#approveBtn")).toBeEnabled();

  await page.click("#approveBtn");
  await expect(page.locator("#recSummary")).toContainText("approved and promoted");
  await expect(page.locator("#recApproval")).toContainText("Human approval completed");
  await expect(page.locator("#finalSection")).toBeVisible();
  expect(calls.some((c) => c.path === "/decisions" && c.body?.decision === "approve")).toBe(true);
});

test("no RMSE improvement overrides stale reference-unavailable narrative without allowing promotion", async ({ page }) => {
  await showExperiment(page, {
    experiment_id: "equal", artifact_ref,
    metric_comparison: [{ metric: "rmse", baseline: 4.38, candidate: 4.38 }],
  }, { experimentNarrative: {
    executive_summary: "Baseline missing",
    recommendation: {action: "REQUEST_HUMAN_REVIEW", summary: "Reference unavailable",
      rationale: "Missing baseline", risks: [], requires_approval: true},
  } });
  await expect(page.locator("#recommendationHeading")).toHaveText("Verified experiment outcome");
  await expect(page.locator("#recSummary")).toContainText("keep the current model");
  await expect(page.locator("#recApproval")).toContainText("No improvement");
  await expect(page.locator("#approveBtn")).toBeDisabled();
});

test("comparison without usable RMSE retains the original agent report and blocks approval", async ({ page }) => {
  await showExperiment(page, {
    experiment_id: "missing-rmse", artifact_ref,
    metric_comparison: [{ metric: "bias", baseline: 1, candidate: 0 }],
  }, { experimentNarrative: {
    executive_summary: "Baseline comparison unavailable",
    recommendation: {action: "REQUEST_HUMAN_REVIEW", summary: "Reference unavailable",
      rationale: "RMSE was not calculated", risks: [], requires_approval: true},
  } });
  await expect(page.locator("#recommendationHeading")).toHaveText("Agent recommendation");
  await expect(page.locator("#recSummary")).toHaveText("Reference unavailable");
  await expect(page.locator("#approveBtn")).toBeDisabled();
});

test("improved comparison without artifact is measured but not eligible for approval", async ({ page }) => {
  await showExperiment(page, {
    experiment_id: "artifact-missing", artifact_ref: "",
    metric_comparison: [{ metric: "rmse", baseline: 4.38, candidate: 3.18 }],
  });
  await expect(page.locator("#recSummary")).toContainText("artifact missing");
  await expect(page.locator("#recApproval")).toContainText("Approval unavailable");
  await expect(page.locator("#approveBtn")).toBeDisabled();
});
