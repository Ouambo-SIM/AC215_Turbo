// A fake Turbo API for the browser tests.
// It answers the same endpoints as src/api/turbo_api.py, so the dashboard
// can be tested without the real agent, OpenAI, Supabase or Google Cloud.

const EVALUATION = {
  incident_id: "inc-1",
  model_version: "production_latest",
  executive_summary: "Drift found in month and event_name_1. MAE is up 8.75%.",
  findings: [
    { severity: "warning", category: "data_drift", summary: "Feature drift in month.", evidence_refs: ["drift_report.json"] },
    { severity: "info", category: "performance", summary: "MAE rose slightly.", evidence_refs: [] },
  ],
  experiments: [],
  recommendation: {
    action: "RUN_EXPERIMENT",
    summary: "Retrain the model on recent data.",
    rationale: "Drift is hurting accuracy.",
    expected_benefit: "About 9% lower MAE.",
    risks: ["Training takes a few minutes"],
    requires_approval: true,
  },
};

const GOOD_EXPERIMENT = {
  experiment_id: "exp-1",
  experiment_type: "retrain",
  status: "completed",
  baseline_metrics: { mae: 10.0, wape: 0.2, bias: -1.5 },
  candidate_metrics: { mae: 9.1, wape: 0.18, bias: -0.5 },
  mae_improvement_pct: 9.0,
};

const FAILED_EXPERIMENT = { experiment_id: "exp-1", experiment_type: "retrain", status: "failed", error: "training crashed" };

const experimentResult = (exp) => ({ ...EVALUATION, incident_id: "inc-2", experiments: [exp] });

/**
 * Install the fake API on a Playwright page.
 * Options:
 *   uploadDelayMs      wait this long before answering the upload (to see the loading screen)
 *   uploadError        {status, detail}: make the upload fail
 *   serverDown         true: every call fails like an unreachable server
 *   experiment         the experiment the agent returns (default: a good one)
 *   modelPromoted      value of model_promoted in the decision answer (default: true on approve)
 * Returns {calls}: every request the page made, so tests can check them.
 */
async function installFakeApi(page, opts = {}) {
  const calls = [];

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api/, "");
    const method = request.method();
    const json = (body, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (opts.serverDown) return route.abort("connectionrefused");

    let body = null;
    if (method === "POST" && request.headers()["content-type"]?.includes("json")) body = request.postDataJSON();
    calls.push({ method, path, body });

    if (method === "POST" && path === "/models/upload") {
      if (opts.uploadDelayMs) await new Promise((r) => setTimeout(r, opts.uploadDelayMs));
      if (opts.uploadError) return json({ detail: opts.uploadError.detail }, opts.uploadError.status);
      return json({ model_version: "production_latest", model_uri: "local" });
    }
    if (method === "POST" && path === "/evaluations") return json({ job_id: "job-eval" });
    if (method === "POST" && path === "/experiments") return json({ job_id: "job-exp" });
    if (method === "GET" && path === "/jobs/job-eval") return json({ status: "done", result: EVALUATION });
    if (method === "GET" && path === "/jobs/job-exp") {
      return json({ status: "done", result: experimentResult(opts.experiment || GOOD_EXPERIMENT) });
    }
    if (method === "POST" && path === "/decisions") {
      const approved = body.decision === "approve";
      const promoted = opts.modelPromoted ?? approved;
      return json({
        production_model_version: promoted ? `${body.incident_id}/${body.experiment_id}` : "production_latest",
        decision: body.decision,
        model_promoted: promoted,
      });
    }
    return json({ detail: "Not found" }, 404);
  });

  return { calls };
}

const modelFile = (name = "model.joblib") => ({ name, mimeType: "application/octet-stream", buffer: Buffer.from("fake model") });

module.exports = { installFakeApi, modelFile, GOOD_EXPERIMENT, FAILED_EXPERIMENT };
