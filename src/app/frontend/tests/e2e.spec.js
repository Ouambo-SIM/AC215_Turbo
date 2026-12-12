// End-to-end tests: a real browser clicks through the dashboard, talking to a fake API.
const { test, expect } = require("@playwright/test");
const { installFakeApi, modelFile, FAILED_EXPERIMENT } = require("./fakeApi");

// Upload a model through the upload window, like a user would.
async function uploadModel(page, file = modelFile()) {
  await page.click("#openUploadModalBtn");
  await page.setInputFiles("#fileInput", file);
  await page.click("#submitUploadBtn");
}

test.describe("start screen", () => {
  test("shows the empty state before any model is uploaded", async ({ page }) => {
    await installFakeApi(page);
    await page.goto("/index.html");

    await expect(page.locator("#emptyState")).toBeVisible();
    await expect(page.locator("#recEmpty")).toBeVisible();
    await expect(page.locator("#recBody")).toBeHidden();
    await expect(page.locator("#evaluationView")).toBeHidden();
  });
});

test.describe("upload window", () => {
  test.beforeEach(async ({ page }) => {
    await installFakeApi(page);
    await page.goto("/index.html");
    await page.click("#openUploadModalBtn");
  });

  test("starts with the upload button disabled", async ({ page }) => {
    await expect(page.locator("#uploadModal")).toHaveClass(/active/);
    await expect(page.locator("#submitUploadBtn")).toBeDisabled();
  });

  test("rejects a wrong file type with an error message", async ({ page }) => {
    await page.setInputFiles("#fileInput", { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hi") });

    await expect(page.locator("#validationFeedback")).toContainText("Invalid format");
    await expect(page.locator("#submitUploadBtn")).toBeDisabled();
  });

  test("accepts a .joblib file", async ({ page }) => {
    await page.setInputFiles("#fileInput", modelFile());

    await expect(page.locator("#validationFeedback")).toContainText("Ready");
    await expect(page.locator("#submitUploadBtn")).toBeEnabled();
  });

  test("closes with the Cancel button", async ({ page }) => {
    await page.click("#cancelUploadBtn");

    await expect(page.locator("#uploadModal")).not.toHaveClass(/active/);
  });
});

test.describe("main flow", () => {
  test("shows a loading screen while the model is uploaded and evaluated", async ({ page }) => {
    await installFakeApi(page, { uploadDelayMs: 1000 });
    await page.goto("/index.html");
    await uploadModel(page);

    await expect(page.locator("#loadingState")).toBeVisible();
    await expect(page.locator("#loadingTitle")).toHaveText("Uploading model…");
    await expect(page.locator("#evaluationView")).toBeVisible();
    await expect(page.locator("#loadingState")).toBeHidden();
  });

  test("shows the evaluation results and the recommendation", async ({ page }) => {
    await installFakeApi(page);
    await page.goto("/index.html");
    await uploadModel(page);

    await expect(page.locator("#evaluationView")).toBeVisible();
    await expect(page.locator("#kpiIncident")).toHaveText("inc-1");
    await expect(page.locator("#kpiFindings")).toHaveText("2");
    await expect(page.locator("#kpiWarnings")).toHaveText("1");
    await expect(page.locator("#execSummary")).toContainText("Drift found");
    await expect(page.locator("#recAction")).toHaveText("Run experiment");
    await expect(page.locator("#recApproval")).toContainText("Requires human approval");
    await expect(page.locator("#startExperimentBtn")).toBeVisible();
  });

  test("runs an experiment, then approves the new model", async ({ page }) => {
    const { calls } = await installFakeApi(page);
    await page.goto("/index.html");
    await uploadModel(page);
    await page.click("#startExperimentBtn");

    await expect(page.locator("#experimentsList")).toContainText("exp-1");
    await expect(page.locator("#experimentsList")).toContainText("MAE");
    await expect(page.locator("#approveBtn")).toBeEnabled();

    await page.click("#approveBtn");

    await expect(page.locator("#finalCard")).toContainText("New model approved");
    await expect(page.locator("#finalCard")).toContainText("inc-2/exp-1");
    const decision = calls.find((c) => c.path === "/decisions");
    expect(decision.body).toEqual({ decision: "approve", incident_id: "inc-2", experiment_id: "exp-1" });
  });

  test("keeps the current model when the user does not approve", async ({ page }) => {
    const { calls } = await installFakeApi(page);
    await page.goto("/index.html");
    await uploadModel(page);
    await page.click("#startExperimentBtn");
    await page.click("#rejectBtn");

    await expect(page.locator("#finalCard")).toContainText("Current model kept");
    expect(calls.find((c) => c.path === "/decisions").body.decision).toBe("reject");
  });
});

test.describe("error states", () => {
  test("shows the server's message when the upload fails", async ({ page }) => {
    await installFakeApi(page, { uploadError: { status: 400, detail: "Upload a .joblib or .pkl model file." } });
    await page.goto("/index.html");
    await uploadModel(page);

    await expect(page.locator("#toastWrap")).toContainText("Evaluation failed: Upload a .joblib or .pkl model file.");
    await expect(page.locator("#emptyState")).toBeVisible();
  });

  test("tells the user when the server cannot be reached", async ({ page }) => {
    await installFakeApi(page, { serverDown: true });
    await page.goto("/index.html");

    await expect(page.locator("#loginScreen")).toBeVisible();
    await expect(page.locator("#loginError")).toContainText("reach the EverFit.ai server");
  });

  test("disables Approve when the experiment did not produce a model", async ({ page }) => {
    await installFakeApi(page, { experiment: FAILED_EXPERIMENT });
    await page.goto("/index.html");
    await uploadModel(page);
    await page.click("#startExperimentBtn");

    await expect(page.locator("#decisionControls")).toBeVisible();
    await expect(page.locator("#approveBtn")).toBeDisabled();
    await expect(page.locator("#toastWrap")).toContainText("Candidate comparison is incomplete");
    await expect(page.locator("#approvalHint")).toContainText("Approval unavailable");
    await expect(page.locator("#recBenefit")).not.toBeEmpty();
  });

  test("warns when an approved model could not be replaced", async ({ page }) => {
    await installFakeApi(page, { modelPromoted: false });
    await page.goto("/index.html");
    await uploadModel(page);
    await page.click("#startExperimentBtn");
    await page.click("#approveBtn");

    await expect(page.locator("#finalCard")).toContainText("the model was not replaced");
  });
});

// The real agent returns metric_comparison[] and artifact_ref, unlike earlier mock screens.
test("accepts actual AgentResponse experiment format", async ({ page }) => {
  const realFormat = {
    experiment_id: "actual-exp-1",
    experiment: { experiment_type: "same_model_retraining" },
    summary: "Candidate evaluated on held-out observations.",
    metric_comparison: [
      { metric: "rmse", baseline: 11.0, candidate: 9.5, improvement_pct: 13.6 },
      { metric: "bias", baseline: -1.0, candidate: -0.5, improvement_pct: null },
    ],
    artifact_ref: "gs://example-test-bucket/training/model.joblib",
  };
  const { calls } = await installFakeApi(page, { experiment: realFormat });
  await page.goto("/index.html");
  await uploadModel(page);
  await page.click("#startExperimentBtn");
  await expect(page.locator("#experimentsList")).toContainText("RMSE");
  await expect(page.locator("#approveBtn")).toBeEnabled();
  await page.click("#approveBtn");
  expect(calls.find((c) => c.path === "/decisions").body.experiment_id).toBe("actual-exp-1");
});

// Real agent response with artifact but no evaluation metrics cannot be promoted.
test("blocks approval for an unverified real agent experiment", async ({ page }) => {
  const incomplete = {
    experiment_id: "unverified-1",
    summary: "Training completed but baseline evaluation failed.",
    metric_comparison: [],
    artifact_ref: "gs://example-bucket/candidate.joblib",
  };
  const { calls } = await installFakeApi(page, { experiment: incomplete });
  await page.goto("/index.html");
  await uploadModel(page);
  await page.click("#startExperimentBtn");
  await expect(page.locator("#approveBtn")).toBeDisabled();
  await expect(page.locator("#approvalHint")).toContainText("Approval unavailable");
  expect(calls.some((c) => c.path === "/decisions")).toBe(false);
});
