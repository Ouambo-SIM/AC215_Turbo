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
    const ok = !!bestExperiment(result);
    toast(ok ? "Experiment evaluated. Review the comparison before approving."
             : "Candidate comparison is incomplete. Approval is disabled; check the experiment details or re-run.",
          ok ? "success" : "error");
    renderEvaluation(result);
    $("experimentControls").classList.add("hidden");
    $("decisionControls").classList.remove("hidden");
    $("approveBtn").disabled = !ok;
    $("approveBtn").title = ok
        ? "Promote the evaluated candidate model to the active reference model"
        : "Unavailable until a trained candidate has a valid baseline comparison and model artifact";
    $("approvalHint").textContent = ok
        ? "Approve replaces the active reference model with the evaluated candidate."
        : "Approval unavailable: no verified baseline–candidate comparison and model artifact. You can re-run or keep the current model.";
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
        state.decision = decision;
        t.close();
        const notPromoted = decision === "approve" && r.model_promoted === false;
        toast(notPromoted ? "Approval saved, but the candidate model file was not found."
            : decision === "approve" ? "Approved." : "Not approved. Current model kept.",
            notPromoted ? "error" : "success");
        $("decisionControls").classList.add("hidden");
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
