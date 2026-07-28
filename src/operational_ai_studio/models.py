"""Typed contracts shared by the API and workflow service."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BusinessArea(StrEnum):
    HR = "hr"
    FINANCE = "finance"
    CUSTOMER_SUCCESS = "customer_success"


class DataSensitivity(StrEnum):
    LOW = "low"
    INTERNAL = "internal"
    RESTRICTED = "restricted"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class WorkflowState(StrEnum):
    READY_FOR_ACTION = "ready_for_action"
    HUMAN_REVIEW = "human_review"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    BLOCKED = "blocked"


class AgentRoute(StrEnum):
    KNOWLEDGE = "knowledge"
    CONNECTOR = "connector"
    HUMAN_REVIEW = "human_review"


class WorkflowEventType(StrEnum):
    APPROVE = "approve"
    COMPLETE = "complete"
    REJECT = "reject"
    REOPEN = "reopen"


class WorkflowAssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    workflow_name: str = Field(min_length=3, max_length=100)
    business_area: BusinessArea
    business_owner: str = Field(min_length=2, max_length=80)
    current_process: str = Field(min_length=10, max_length=1500)
    pain_points: list[str] = Field(min_length=1, max_length=8)
    monthly_volume: int = Field(ge=0, le=1_000_000)
    minutes_per_item: float = Field(ge=0, le=10_000)
    error_rate_percent: float = Field(ge=0, le=100)
    systems: list[str] = Field(default_factory=list, max_length=12)
    data_sensitivity: DataSensitivity = DataSensitivity.INTERNAL
    desired_outcome: str = Field(min_length=5, max_length=500)
    success_metric: str = Field(min_length=3, max_length=250)


class PrototypePhase(BaseModel):
    name: str
    days: int
    owner: str
    exit_criteria: str


class PrototypePlan(BaseModel):
    hypothesis: str
    recommended_scope: list[str]
    out_of_scope: list[str]
    phases: list[PrototypePhase]
    total_days: int


class WorkflowAssessment(BaseModel):
    priority_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    feasibility: str
    estimated_hours_saved_monthly: float
    recommendation: str
    business_case: str
    prototype_plan: PrototypePlan


class GroundedEvidence(BaseModel):
    document_id: str
    title: str
    excerpt: str
    score: float


class KnowledgeQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=3, max_length=1000)
    business_area: BusinessArea | None = None
    limit: int = Field(default=3, ge=1, le=5)


class GroundedAnswer(BaseModel):
    answer: str
    evidence: list[GroundedEvidence]
    redactions: list[str]


class AgentDecision(BaseModel):
    route: AgentRoute
    confidence: float = Field(ge=0, le=1)
    reason: str
    cited_document_ids: list[str]


class ConnectorReceipt(BaseModel):
    connector: str
    operation: str
    external_id: str
    status: str
    safe_payload: dict[str, Any]


class AuditEntry(BaseModel):
    sequence: int
    occurred_at: datetime
    actor: str
    action: str
    rationale: str
    from_state: WorkflowState | None = None
    to_state: WorkflowState | None = None
    redactions: list[str] = Field(default_factory=list)


class HandoffArtifact(BaseModel):
    title: str
    business_summary: str
    owner: str
    current_status: str
    next_action: str
    acceptance_criteria: list[str]
    evidence: list[str]
    connector_references: list[str]
    audit_reference: str
    updated_at: datetime


class WorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment: WorkflowAssessmentRequest
    case_description: str = Field(min_length=5, max_length=3000)
    requested_action: str = Field(default="create_task", min_length=3, max_length=80)
    action_inputs: dict[str, Any] = Field(default_factory=dict)


class UATFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    participant_role: str = Field(min_length=2, max_length=80)
    accepted: bool
    satisfaction: int = Field(ge=1, le=5)
    time_saved_minutes: float = Field(ge=0, le=10_000)
    feedback: str = Field(min_length=2, max_length=1000)


class StoredUATFeedback(UATFeedback):
    submitted_at: datetime
    redactions: list[str] = Field(default_factory=list)


class WorkflowRecord(BaseModel):
    id: str
    created_at: datetime
    updated_at: datetime
    state: WorkflowState
    request: WorkflowCreate
    assessment_result: WorkflowAssessment
    sanitized_case: str
    safe_action_inputs: dict[str, Any]
    decision: AgentDecision
    evidence: list[GroundedEvidence]
    connector_receipts: list[ConnectorReceipt] = Field(default_factory=list)
    uat_feedback: list[StoredUATFeedback] = Field(default_factory=list)
    audit_log: list[AuditEntry]
    handoff: HandoffArtifact


class WorkflowEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event: WorkflowEventType
    actor: str = Field(min_length=2, max_length=80)
    note: str = Field(default="", max_length=500)


class AdoptionMetrics(BaseModel):
    total_workflows: int
    by_state: dict[str, int]
    represented_business_areas: int
    connector_actions: int
    uat_responses: int
    workflows_with_uat: int
    uat_adoption_rate_percent: float
    uat_acceptance_rate_percent: float
    average_satisfaction: float
    validated_hours_saved_monthly: float


class HealthResponse(BaseModel):
    status: str
    mode: str
    external_dependencies: int


class ConnectorSummary(BaseModel):
    name: str
    operations: list[str]
