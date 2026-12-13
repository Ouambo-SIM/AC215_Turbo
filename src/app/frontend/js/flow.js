// The user flow: evaluate a model, run an experiment, approve or reject. Wires the buttons.

// source: {file: File} to upload a trusted model, or {demo: true} for the pre-approved demo model.
async function runEvaluation(source) {
    if (!requireConnection()) return;
    const demo = !source || source.demo;
    setStep(2);
    $("experimentControls").classList.add("hidden");
    $("decisionControls").classList.add("hidden");
    const label = demo ? "Preparing the demo model…" : "Uploading model…";
    showLoading(true, label, demo ? "Copying the pre-approved reference model into your workspace." : source.file.name);
    const t = toast(label, "loading", { sticky: true });
    try {
        const up = demo ? await backend.useDemoModel() : await backend.upload(source.file);
        state.modelVersion = up.model_version;
        refreshSession();
        t.update("Evaluating model… the agent is checking the data and looking for drift.");
        showLoading(true, "Evaluating model…", "The agent is checking the data and looking for drift.");
        const result = await backend.evaluate(up.model_version, (s) => t.update(`Evaluating model… ${s} s`));
        t.close();
        showEvaluationResult(result);
    } catch (e) {
        t.close();
        showLoading(false);
        if (state.evaluation) { $("evaluationView").classList.remove("hidden"); $("experimentControls").classList.remove("hidden"); }
        else $("emptyState").classList.remove("hidden");
        toast("Evaluation failed: " + e.message, "error");
        setStep(state.evaluation ? 3 : 1);
    }
}

function showEvaluationResult(result) {
    state.evaluation = result; state.experiment = null; state.decision = null; experimentRun = 0;
    showLoading(false);
    toast("Evaluation finished.", "success");
    renderEvaluation(result);
    $("finalSection").classList.add("hidden");
    $("decisionControls").classList.add("hidden");
    $("experimentControls").classList.remove("hidden");
    const suggested = /EXPERIMENT|RETRAIN/i.test(result.recommendation?.action || "");
    $("experimentHint").textContent = suggested
        ? "The agent suggests running an experiment."
        : "The agent did not ask for an experiment, but you can run one.";
    setStep(3);
}

let experimentRun = 0;
async function runExperiment() {
    experimentRun += 1;
    $("startExperimentBtn").disabled = true;
    $("decisionControls").classList.add("hidden");
    $("finalSection").classList.add("hidden");
    const t = toast("Running the suggested experiment…", "loading", { sticky: true });
    try {
        const result = await backend.experiment(state.evaluation.incident_id, experimentRun,
            (s) => t.update(`Training and comparing the candidate… ${s} s`));
        t.close();
        showExperimentResult(result);
    } catch (e) {
        t.close();
        toast("Experiment failed: " + e.message, "error");
    }
    $("startExperimentBtn").disabled = false;
}

function showExperimentResult(result) {
    state.experiment = result;
    showLoading(false);
    const selected = bestExperiment(result);
    const ok = !!selected;
    const recovery = ok && recoveryEligible(selected);
    // A fully evaluated candidate may simply fail to improve production.
    // Do not misreport this as an incomplete model comparison.
    const hasVerifiedComparison = (result.experiments || []).some((e) =>
        e && !failed(e) && typeof e.artifact_ref === "string" && e.artifact_ref.startsWith("gs://") &&
        Array.isArray(e.metric_comparison) &&
        e.metric_comparison.some((m) => m.metric === "rmse" &&
            Number.isFinite(m.baseline) && Number.isFinite(m.candidate) &&
            m.baseline >= 0 && m.candidate >= 0));
    const noImprovement = !ok && hasVerifiedComparison;
    const statusMessage = ok
        ? (recovery ? "Recovery candidate evaluated. Review the persistence benchmark before approving." : "Experiment evaluated. Review the comparison before approving.")
        : noImprovement
            ? "Comparison completed: the candidate did not improve RMSE. Keep the current production model."
            : "Candidate comparison is incomplete. Approval is disabled; inspect the experiment error.";
    toast(statusMessage, ok ? "success" : noImprovement ? "info" : "error");
    renderEvaluation(result);
    $("experimentControls").classList.add("hidden");
    $("decisionControls").classList.remove("hidden");
    $("approveBtn").disabled = !ok;
    $("approveBtn").title = ok
        ? (recovery ? "Approve verified inference recovery" : "Promote the candidate with verified lower RMSE")
        : noImprovement
            ? "Candidate has no verified RMSE improvement over production"
            : "Candidate comparison lacks verified metrics or an artifact";
    $("approvalHint").textContent = ok
        ? (recovery ? "Approve replaces the failing reference with a candidate that beat persistence. Production RMSE is unavailable." : "Approve replaces the active reference model with a candidate that has lower evaluated RMSE.")
        : noImprovement
            ? "Comparison complete; candidate RMSE is equal to or worse than production. Keep the current model."
            : "Approval unavailable: candidate must have an artifact and a verified, strictly lower RMSE than production. You can keep the current model.";
    if (noImprovement) {
        $("recApproval").textContent = "No improvement — keep current model";
        $("recApproval").style.color = "var(--text-muted)";
    }
    setStep(4);
    (ok ? $("experimentsSection") : $("evaluationView")).scrollIntoView({ behavior: "smooth", block: "start" });
}

// After a page reload (or with any backend replica answering) a run that is still going
// is picked up again: its state is kept on the server, not in this page.
async function resumeActiveJob(active) {
    const kind = active.kind === "experiment" ? "experiment" : "evaluation";
    setStep(kind === "experiment" ? 3 : 2);
    showLoading(true, kind === "experiment" ? "Experiment in progress…" : "Evaluation in progress…",
        "Your run continues on the server. Results appear here when it finishes.");
    const t = toast(`Resuming your ${kind}…`, "loading", { sticky: true });
    try {
        const result = await waitForJob(active.job_id, (s) => t.update(`Resuming your ${kind}… ${s} s`));
        t.close();
        if (kind === "experiment") { state.evaluation = state.evaluation || result; showExperimentResult(result); }
        else showEvaluationResult(result);
    } catch (e) {
        t.close();
        showLoading(false);
        $("emptyState").classList.remove("hidden");
        toast(`The ${kind} failed: ` + e.message, "error");
        setStep(1);
    }
}

async function decide(decision) {
    const best = bestExperiment(state.experiment);
    if (decision === "approve" && !best) {
        toast("Approval is unavailable without a verified candidate comparison.", "error");
        return;
    }
    ["approveBtn", "rejectBtn", "rerunBtn"].forEach((id) => ($(id).disabled = true));
    const t = toast(decision === "approve" ? "Approving the new model…" : "Keeping the current model…", "loading", { sticky: true });
    try {
        // Each agent run has its own incident id: use the experiment run's id
        const incidentId = (state.experiment || state.evaluation).incident_id;
        const r = await backend.decide(incidentId, best?.experiment_id, decision);
        const notPromoted = decision === "approve" && r.model_promoted === false;
        state.decision = notPromoted ? "not_promoted" : decision;
        t.close();
        toast(notPromoted ? "Approval saved, but the candidate model file was not found."
            : decision === "approve" ? "Approved." : "Not approved. Current model kept.",
            notPromoted ? "error" : "success");
        $("decisionControls").classList.add("hidden");
        // Immediately reflect the completed human decision in the report / PDF.
        renderEvaluation(state.experiment);
        renderFinal(notPromoted ? "reject" : decision, r.production_model_version || state.modelVersion, notPromoted);
        setStep(6);
    } catch (e) {
        t.close();
        toast("Could not save the decision: " + e.message, "error");
    }
    ["approveBtn", "rejectBtn", "rerunBtn"].forEach((id) => ($(id).disabled = false));
    $("approveBtn").disabled = !bestExperiment(state.experiment);
}

$("startExperimentBtn").addEventListener("click", runExperiment);
$("rerunBtn").addEventListener("click", runExperiment);
$("approveBtn").addEventListener("click", () => decide("approve"));
$("rejectBtn").addEventListener("click", () => decide("reject"));
$("printBtn").addEventListener("click", () => window.print());
