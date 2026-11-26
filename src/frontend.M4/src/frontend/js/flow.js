// The user flow: evaluate a model, run an experiment, approve or reject. Wires the buttons.

async function runEvaluation(file) {
    setStep(2);
    $("experimentControls").classList.add("hidden");
    $("decisionControls").classList.add("hidden");
    showLoading(true, "Uploading model…", file.name);
    const t = toast("Uploading model…", "loading", { sticky: true });
    try {
        const up = await backend.upload(file);
        state.modelVersion = up.model_version;
        t.update("Evaluating model… the agent is checking the data and looking for drift.");
        showLoading(true, "Evaluating model…", "The agent is checking the data and looking for drift.");
        const result = await backend.evaluate(up.model_version, (s) => t.update(`Evaluating model… ${s} s`));
        state.evaluation = result; state.experiment = null; state.decision = null; experimentRun = 0;
        showLoading(false);
        t.close();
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
    } catch (e) {
        t.close();
        showLoading(false);
        if (state.evaluation) { $("evaluationView").classList.remove("hidden"); $("experimentControls").classList.remove("hidden"); }
        else $("emptyState").classList.remove("hidden");
        toast("Evaluation failed: " + e.message, "error");
        setStep(state.evaluation ? 3 : 1);
    }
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
        state.experiment = result;
        t.close();
        const ok = !!bestExperiment(result);
        toast(ok ? "Experiment finished. Review it and decide."
                 : "The experiment did not produce a new model. Read the summary, then Re-run or keep the current model.",
              ok ? "success" : "error");
        renderEvaluation(result);
        $("experimentControls").classList.add("hidden");
        $("decisionControls").classList.remove("hidden");
        $("approveBtn").disabled = !ok;
        setStep(4);
        (ok ? $("experimentsSection") : $("evaluationView")).scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
        t.close();
        toast("Experiment failed: " + e.message, "error");
    }
    $("startExperimentBtn").disabled = false;
}

async function decide(decision) {
    const best = bestExperiment(state.experiment);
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
}

$("startExperimentBtn").addEventListener("click", runExperiment);
$("rerunBtn").addEventListener("click", runExperiment);
$("approveBtn").addEventListener("click", () => decide("approve"));
$("rejectBtn").addEventListener("click", () => decide("reject"));
$("printBtn").addEventListener("click", () => window.print());
