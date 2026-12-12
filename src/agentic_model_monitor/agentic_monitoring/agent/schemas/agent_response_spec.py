from typing import Literal
from pydantic import BaseModel, Field
from .experiment_spec import ExperimentSummary

class Finding(BaseModel):
    category: str
    summary: str
    severity: Literal["info", "warning", "critical"] = "info"
    evidence_refs: list[str] = Field(default_factory=list)

class PlotSpec(BaseModel):
    plot_type: Literal[
        "time_series",
        "bar",
        "histogram",
        "boxplot",
        "scatter",
    ]
    title: str
    artifact_ref: str
    description: str


class Recommendation(BaseModel):
    action: Literal[
        "NO_ACTION",
        "CONTINUE_MONITORING",
        "REPAIR_DATA",
        "RUN_EXPERIMENT",
        "REQUEST_HUMAN_REVIEW",
        "ESCALATE",
    ]
    summary: str
    rationale: str
    expected_benefit: str | None = None
    risks: list[str] = Field(default_factory=list)
    requires_approval: bool = False


class AgentResponse(BaseModel):
    incident_id: str
    model_version: str

    # Human-facing explanation
    executive_summary: str
    findings: list[Finding] = Field(default_factory=list)

    # Experiment details
    experiments: list[ExperimentSummary] = Field(
    default_factory=list
)

    # Dashboard visualizations
    plots: list[PlotSpec] = Field(default_factory=list)

    # Agent recommendation
    recommendation: Recommendation

    # Traceability
    evidence_refs: list[str] = Field(default_factory=list)

class AgentNarrative(BaseModel):
    executive_summary: str

    findings: list[Finding] = Field(
        default_factory=list
    )

    plots: list[PlotSpec] = Field(
        default_factory=list
    )

    recommendation: Recommendation

    evidence_refs: list[str] = Field(
        default_factory=list
    )