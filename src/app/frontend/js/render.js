// Drawing the agent's results: findings, recommendation, experiments, final decision.

// ---------------------------------------------------------------- rendering
function actionClass(action) {
    const a = String(action || "").toUpperCase();
    if (/NO_ACTION|CONTINUE|MONITOR/.test(a)) return "good";
    if (/EXPERIMENT|RETRAIN|DEPLOY|PROMOTE/.test(a)) return "act";
    if (/REVIEW|APPROV/.test(a)) return "warn";
    if (/ESCALATE|REPAIR|ROLLBACK|BLOCK/.test(a)) return "bad";
    return "";
}

function renderEvaluation(r) {
    if (r) r = {...r, findings: recoveryDisplayFindings(r)};
    $("emptyState").classList.add("hidden");
    $("evaluationView").classList.remove("hidden");
    const findings = r.findings || [];
    const warnings = findings.filter((f) => /warn|crit|high|error/i.test(f.severity)).length;
    $("kpiModel").textContent = r.model_version || "–";
    $("kpiIncident").textContent = r.incident_id || "–";
    $("kpiFindings").textContent = findings.length;
    $("kpiWarnings").textContent = warnings;
    $("kpiWarnings").style.color = warnings ? "var(--warning)" : "var(--success)";
    // Experiment metrics are computed after the LLM's initial narrative. Give
    // verified comparison evidence precedence, including on saved old reports.
    const outcome = verifiedExperimentPresentation(r, state.decision);
    $("execSummary").textContent = outcome?.summary || r.executive_summary || "No summary.";
    $("recommendationHeading").textContent = outcome ? "Verified experiment outcome" : "Agent recommendation";

    $("findingsList").innerHTML = findings.length ? findings.map((f) => `
        <div class="finding">
            <span class="sev ${esc(String(f.severity).toLowerCase())}">${esc(f.severity || "info")}</span>
            <div>
                <div class="cat">${esc(words(f.category))}</div>
                <div class="body-text">${esc(f.summary)}</div>
                ${(f.evidence_refs || []).map((e) => `<span class="pill">${esc(e)}</span>`).join("")}
            </div>
        </div>`).join("") : '<p class="muted">No findings.</p>';

    renderRecommendation(outcome?.recommendation || r.recommendation || {});
    renderExperiments(r.experiments || []);
}

function renderRecommendation(rec) {
    $("recEmpty").classList.add("hidden");
    $("recBody").classList.remove("hidden");
    $("recAction").className = "action-badge " + actionClass(rec.action);
    $("recAction").textContent = words(rec.action || "No action");
    $("recSummary").textContent = rec.summary || "";
    $("recRationale").textContent = rec.rationale || "–";
    $("recBenefit").textContent = rec.expected_benefit ||
        "Not measured. A verified baseline–candidate comparison is required.";
    $("recRisks").innerHTML = (rec.risks || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li>None listed</li>";
    $("recApproval").textContent = rec.approval_status ||
        (rec.requires_approval ? "⚠️ Requires human approval" : "No approval required");
    $("recApproval").style.color = rec.approval_status && rec.approval_status.includes("completed")
        ? "var(--success)" : rec.requires_approval ? "var(--warning)" : "var(--text-muted)";
}

// A persisted agent narrative can predate the final Python model comparison.
// Never show a stale "reference unavailable" claim when that comparison exists.
// This is an evidence-derived display, NOT a second LLM decision or an approval.
// Recovery reports use a separate benchmark, never a fabricated production RMSE.
function recoveryMeasurement(e) {
    const v = e.recovery_evidence;
    const reduction = (1 - v.candidate_rmse / v.persistence_rmse) * 100;
    return `Candidate RMSE ${v.candidate_rmse.toFixed(4)} vs persistence RMSE ` +
        `${v.persistence_rmse.toFixed(4)} on ${v.evaluation_rows} held-out observations ` +
        `(${reduction.toFixed(1)}% lower error vs persistence). Production RMSE unavailable.`;
}

function recoveryDisplayFindings(result) {
    const recoveries = (result?.experiments || []).filter(recoveryEligible);
    const findings = result?.findings || [];
    if (!recoveries.length) return findings;
    const conflicting = new Set(["model_performance", "experiment_performance", "candidate_performance"]);
    const kept = findings.filter(f => !conflicting.has(String(f.category || "").toLowerCase().replace(/ /g, "_")) &&
        String(f.category || "").toLowerCase() !== "inference_recovery");
    return kept.concat(recoveries.map(e => ({
        category: "inference_recovery", severity: "info",
        summary: recoveryMeasurement(e),
        evidence_refs: [e.artifact_ref, e.recovery_evidence.reference_model_uri].filter(Boolean),
    })));
}

function recoveryPresentation(result, decision) {
    const selected = bestExperiment(result);
    if (!recoveryEligible(selected)) return null;
    const measured = recoveryMeasurement(selected);
    const risks = ["Production RMSE is unavailable; improvement over the original model is unknown.",
        "Historical evaluation does not guarantee future performance."];
    let summary = "Inference recovery candidate eligible for human review.";
    let suffix = " Explicit recovery approval required.";
    let action = "REQUEST_HUMAN_REVIEW";
    let approval_status;
    let requires_approval = true;
    if (decision === "approve") {
        summary = "Recovery candidate approved and promoted.";
        suffix = " Human approval completed. Verify the active model on the next evaluation.";
        action = "CONTINUE_MONITORING";
        approval_status = "Human approval completed — candidate promoted";
        requires_approval = false;
    } else if (decision === "reject") {
        summary = "Current production model retained by human decision.";
        suffix = " Candidate was not promoted; original inference failure may remain.";
        approval_status = "Human review completed — current model kept";
        requires_approval = false;
    } else if (decision === "not_promoted") {
        summary = "Recovery promotion did not complete.";
        suffix = " No production change was verified.";
        approval_status = "Promotion incomplete — review required";
        requires_approval = false;
    }
    return {summary: measured + suffix, recommendation: {
        action, summary, rationale: measured + suffix,
        expected_benefit: "Candidate outperformed the persistence benchmark on the held-out dataset.",
        risks, approval_status, requires_approval,
    }};
}

function recoveryExperimentCard(e) {
    const v = e.recovery_evidence;
    const pct = (1 - v.candidate_rmse / v.persistence_rmse) * 100;
    return `<div class="experiment" data-recovery-report="true">
        <strong>Same model retraining — inference recovery</strong><br><span class="muted">${esc(e.experiment_id)}</span>
        <p>Training and evaluation completed. Production RMSE: Unavailable (unseen categories).</p>
        <table class="exp-table"><thead><tr><th>Metric</th><th>Persistence benchmark</th><th>Candidate</th></tr></thead><tbody>
        <tr><td>RMSE</td><td>${esc(v.persistence_rmse.toFixed(4))}</td><td class="better">${esc(v.candidate_rmse.toFixed(4))}</td></tr>
        </tbody></table>
        <p class="muted">${esc(pct.toFixed(1))}% lower RMSE vs persistence · ${esc(v.evaluation_rows)} held-out observations · ${esc(v.inference_rows)} candidate inference checks. No numerical improvement over the original production model is claimed.</p>
    </div>`;
}

function recoveryFinalMetrics(e) {
    if (!recoveryEligible(e)) return "";
    const v = e.recovery_evidence;
    const pct = (1 - v.candidate_rmse / v.persistence_rmse) * 100;
    const rows = [
        ["Candidate RMSE", v.candidate_rmse.toFixed(4)],
        ["Persistence benchmark RMSE", v.persistence_rmse.toFixed(4)],
        ["RMSE reduction vs benchmark", `${pct.toFixed(1)}%`],
    ];
    return `<table class="exp-table" data-recovery-final="true">
        <thead><tr><th>Metric</th><th>Value</th></tr></thead>
        <tbody>${rows.map(([name, value]) =>
            `<tr><td>${esc(name)}</td><td>${esc(value)}</td></tr>`
        ).join("")}</tbody>
        </table>
        <p class="muted">Original model incompatible with current data.</p>
        <details data-recovery-details="true" style="margin-top:10px">
            <summary style="cursor:pointer">Technical details</summary>
            <p>Production RMSE: Unavailable</p>
            <p>Held-out observations: ${esc(v.evaluation_rows)}</p>
            <p>Candidate inference checks: ${esc(v.inference_rows)} rows</p>
        </details>`;
}

// The standard result renderer owns all decisions, status and existing layout.
// Add recovery metrics only to its already-rendered successful approval card.
function appendRecoveryFinalMetrics(decision) {
    if (decision !== "approve" || state.decision !== "approve") return;
    const selected = bestExperiment(state.experiment || state.evaluation);
    const table = recoveryFinalMetrics(selected);
    if (!table) return;
    const section = $("finalSection");
    if (!section) return;
    const card = Array.from(section.querySelectorAll("div, article")).reverse().find(el =>
        el.textContent.includes("New model approved") && el.textContent.includes("Model in production:"));
    if (!card || card.querySelector('[data-recovery-final="true"]')) return;
    card.insertAdjacentHTML("beforeend", table);
}

function verifiedExperimentPresentation(result, decision) {
    const recovery = recoveryPresentation(result, decision);
    if (recovery) return recovery;
    const eligible = (result?.experiments || []).flatMap((e) => {
        if (!e || failed(e) || !Array.isArray(e.metric_comparison)) return [];
        const rmse = e.metric_comparison.find((m) =>
            String(m.metric).toLowerCase() === "rmse" &&
            Number.isFinite(m.baseline) && Number.isFinite(m.candidate) &&
            m.baseline >= 0 && m.candidate >= 0);
        if (!rmse) return [];
        return [{ rmse, artifact: typeof e.artifact_ref === "string" && e.artifact_ref.startsWith("gs://") }];
    });
    if (!eligible.length) return null;

    const { rmse, artifact } = eligible.sort((a, b) => a.rmse.candidate - b.rmse.candidate)[0];
    const better = rmse.candidate < rmse.baseline;
    const pct = rmse.baseline > 0
        ? (rmse.baseline - rmse.candidate) / rmse.baseline * 100 : null;
    const measured = `Verified same-dataset comparison: production RMSE ${rmse.baseline.toFixed(4)}; ` +
        `candidate RMSE ${rmse.candidate.toFixed(4)}.`;
    const reduction = pct === null ? "a lower RMSE" : `${pct.toFixed(1)}% lower RMSE`;
    const risks = ["Past evaluation performance does not guarantee future results."];

    if (decision === "approve" && better && artifact) return {
        summary: measured + ` Candidate achieved ${reduction} and was promoted following human approval.`,
        recommendation: {
            action: "CONTINUE_MONITORING", summary: "Improved candidate approved and promoted.",
            rationale: measured + " The human approval step was completed.",
            expected_benefit: `Observed ${reduction} on the evaluation dataset.`, risks,
            requires_approval: false, approval_status: "✓ Human approval completed — candidate promoted",
        },
    };
    if (decision === "reject") return {
        summary: measured + " Human reviewer retained the current production model.",
        recommendation: {
            action: "CONTINUE_MONITORING", summary: "Current production model retained by human decision.",
            rationale: measured + " The candidate was not promoted.",
            expected_benefit: "No replacement was made.", risks,
            requires_approval: false, approval_status: "Human review completed — current model kept",
        },
    };
    if (decision === "not_promoted") return {
        summary: measured + " Approval was attempted, but promotion did not complete.",
        recommendation: {
            action: "REQUEST_HUMAN_REVIEW", summary: "Model promotion did not complete.",
            rationale: measured + " The existing production model remains active.",
            expected_benefit: "No production change was verified.", risks,
            requires_approval: false, approval_status: "Promotion incomplete — review required",
        },
    };
    if (better && artifact) return {
        summary: measured + ` Candidate achieved ${reduction}. Human approval is required before promotion.`,
        recommendation: {
            action: "REQUEST_HUMAN_REVIEW", summary: "Candidate improved RMSE; request human approval.",
            rationale: measured + " The candidate model artifact reference is present.",
            expected_benefit: `Observed ${reduction} on the shared evaluation dataset.`, risks,
            requires_approval: true,
        },
    };
    if (better) return {
        summary: measured + " Candidate improved RMSE, but its model artifact is unavailable; promotion is blocked.",
        recommendation: {
            action: "REQUEST_HUMAN_REVIEW", summary: "Candidate improvement measured, but artifact missing.",
            rationale: measured + " No promotable candidate model artifact was returned.",
            expected_benefit: "Improvement measured; promotion unavailable without artifact.", risks,
            requires_approval: false, approval_status: "Approval unavailable — artifact missing",
        },
    };
    return {
        summary: measured + " Candidate did not improve RMSE. Keep current production model.",
        recommendation: {
            action: "CONTINUE_MONITORING", summary: "Comparison complete; keep the current model.",
            rationale: measured + " The candidate did not reduce RMSE.",
            expected_benefit: "No verified accuracy improvement.", risks,
            requires_approval: false, approval_status: "No improvement — keep current model",
        },
    };
}

// Experiment summaries: read the common field names, show anything else as key/value.
const pick = (o, keys) => keys.map((k) => o?.[k]).find((v) => v != null);
function metricsOf(e) {
    // Actual AgentResponse.experiments[] has metric_comparison[], unlike legacy UI mocks.
    const comparisons = Array.isArray(e?.metric_comparison) ? e.metric_comparison : [];
    if (comparisons.length) {
        const base = {}, cand = {};
        for (const row of comparisons) {
            if (!row.metric) continue;
            if (typeof row.baseline === "number") base[row.metric] = row.baseline;
            if (typeof row.candidate === "number") cand[row.metric] = row.candidate;
        }
        return { base, cand };
    }
    return {
        base: pick(e, ["baseline_metrics", "baseline", "production_metrics", "production"]) || {},
        cand: pick(e, ["candidate_metrics", "candidate", "metrics"]) || {}
    };
}
// An experiment counts only if it did not fail and returned candidate metrics.
const failed = (e) => /fail|error|cancel/i.test(e?.status || "") || !!e?.error;
const score = (m) => m.mae ?? m.best_test_rmse ?? m.rmse ?? m.best_cv_rmse ?? Infinity;
function recoveryEligible(e) {
    const v = e && e.recovery_evidence;
    return !!(v && v.policy === "unknown_category_persistence_v1" &&
        v.experiment_id === e.experiment_id && v.artifact_uri === e.artifact_ref &&
        typeof e.artifact_ref === "string" && e.artifact_ref.startsWith("gs://") &&
        /^[0-9a-f]{64}$/.test(v.artifact_sha256 || "") &&
        v.evaluation_split === "chronological_holdout_20_percent" &&
        Number.isInteger(v.evaluation_rows) && v.evaluation_rows >= 30 &&
        Number.isInteger(v.inference_rows) && v.evaluation_rows === Math.ceil(v.inference_rows * 0.2) &&
        Number.isFinite(v.candidate_rmse) && Number.isFinite(v.persistence_rmse) &&
        v.candidate_rmse >= 0 && v.candidate_rmse < v.persistence_rmse &&
        Array.isArray(e.metric_comparison) && e.metric_comparison.length === 0);
}
function bestExperiment(r) {
    const exps = ((r && r.experiments) || []).filter((e) => {
        if (e && e.recovery_evidence != null) return recoveryEligible(e);
        if (failed(e)) return false;
        const { base, cand } = metricsOf(e);
        if (!Object.keys(base).length || !Object.keys(cand).length) return false;
        // Real agent responses must carry comparable finite RMSE measurements
        // and an actual model artifact. Never use W&B training metrics alone.
        if (Array.isArray(e.metric_comparison)) {
            return typeof e.artifact_ref === "string" && e.artifact_ref.startsWith("gs://") &&
                e.metric_comparison.some((m) => m.metric === "rmse" &&
                    Number.isFinite(m.baseline) && Number.isFinite(m.candidate) &&
                    m.baseline >= 0 && m.candidate >= 0 && m.candidate < m.baseline);
        }
        return true; // Legacy simulated API fixtures used by browser tests.
    });
    const selectionScore = (e) => recoveryEligible(e) ? e.recovery_evidence.candidate_rmse : score(metricsOf(e).cand);
    return exps.sort((a, b) => selectionScore(a) - selectionScore(b))[0];
}
function fmt(v) { return typeof v === "number" ? (Math.abs(v) < 1 ? v.toFixed(3) : v.toFixed(2)) : (v ?? "–"); }

function renderExperiments(exps) {
    $("experimentsSection").classList.toggle("hidden", !exps.length);
    if (!exps.length) return;
    const known = new Set(["experiment_id", "experiment_type", "status", "baseline_metrics", "baseline", "production_metrics", "production", "candidate_metrics", "candidate", "metrics", "metric_comparison", "artifact_ref", "experiment", "summary", "recovery_evidence"]);
    $("experimentsList").innerHTML = exps.map((e) => {
        if (recoveryEligible(e)) return recoveryExperimentCard(e);
        const { base, cand } = metricsOf(e);
        const names = [...new Set([...Object.keys(base), ...Object.keys(cand)])];
        const rows = names.map((m) => {
            const b = base[m], c = cand[m];
            // lower is better for errors; for bias, closer to zero is better
            let cls = "";
            if (typeof b === "number" && typeof c === "number") {
                const better = /bias/i.test(m) ? Math.abs(c) < Math.abs(b) : c < b;
                cls = c === b ? "" : better ? "better" : "worse";
            }
            return `<tr><td>${esc(m.toUpperCase())}</td><td>${esc(fmt(b))}</td><td class="${cls}">${esc(fmt(c))}</td></tr>`;
        }).join("");
        const extra = Object.entries(e).filter(([k, v]) => !known.has(k) && (typeof v !== "object" || v === null));
        const expType = e.experiment_type || e.experiment?.experiment_type || "experiment";
        return `<div class="exp-block">
            <div class="exp-head">
                <div><div class="cat">${esc(words(expType))}</div><strong>${esc(e.experiment_id || "")}</strong></div>
                <span class="pill"${failed(e) ? ' style="background:#fef2f2;color:#b91c1c;"' : ""}>${esc(e.status || (failed(e) ? "failed" : ""))}</span>
            </div>
            ${e.summary ? `<p class="muted">${esc(e.summary)}</p>` : ""}
            ${rows ? `<table class="exp-table"><thead><tr><th>Metric</th><th>Production</th><th>Candidate</th></tr></thead><tbody>${rows}</tbody></table>`
                   : '<p class="muted">No metrics returned.</p>'}
            ${extra.length ? `<dl class="kv">${extra.map(([k, v]) => `<dt>${esc(words(k))}</dt><dd>${esc(fmt(v))}</dd>`).join("")}</dl>` : ""}
        </div>`;
    }).join("");
}

function renderFinalOriginal(decision, productionVersion, notPromoted = false) {
    const best = bestExperiment(state.experiment);
    const approved = decision === "approve";
    const { base, cand } = best ? metricsOf(best) : { base: {}, cand: {} };
    const shown = approved ? cand : base;
    $("finalSection").classList.remove("hidden");
    $("finalCard").className = "card final-card" + (approved ? "" : " kept");
    $("finalCard").innerHTML = `
        <div class="final-title">${approved ? "✅ New model approved" : notPromoted ? "⚠️ Approved, but the model was not replaced" : "↩️ Current model kept"}</div>
        ${notPromoted ? '<p class="muted" style="margin-bottom:8px;">The candidate model file was not found, so production did not change.</p>' : ""}
        <p class="muted" style="margin-bottom:12px;">Model in production: <strong>${esc(productionVersion)}</strong> · incident ${esc((state.experiment || state.evaluation).incident_id)}</p>
        ${Object.keys(shown).length ? `<table class="exp-table"><thead><tr><th>Metric</th><th>Value</th></tr></thead><tbody>
            ${Object.entries(shown).map(([k, v]) => `<tr><td>${esc(k.toUpperCase())}</td><td>${esc(fmt(v))}</td></tr>`).join("")}
        </tbody></table>` : ""}
        ${approved && best && best.mae_improvement_pct != null ? `<p class="better" style="margin-top:12px;">MAE ${best.mae_improvement_pct}% better than the previous model.</p>` : ""}`;
    $("finalSection").scrollIntoView({ behavior: "smooth", block: "start" });
}

// Preserve the original result renderer and only extend its recovery presentation.
function renderFinal(decision, ...args) {
    const result = renderFinalOriginal(decision, ...args);
    if (args[1] !== true) appendRecoveryFinalMetrics(decision);
    return result;
}
