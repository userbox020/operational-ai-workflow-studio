"""Assessment, routing, state management, audit, and adoption metrics."""

import asyncio
from collections import Counter
from datetime import UTC, datetime
from uuid import uuid4

from operational_ai_studio.connectors import ConnectorRegistry
from operational_ai_studio.knowledge import KnowledgeRetriever
from operational_ai_studio.models import (
    AdoptionMetrics,
    AgentDecision,
    AgentRoute,
    AuditEntry,
    ConnectorReceipt,
    ConnectorSummary,
    DataSensitivity,
    GroundedAnswer,
    GroundedEvidence,
    HandoffArtifact,
    KnowledgeQuery,
    PrototypePhase,
    PrototypePlan,
    RiskLevel,
    StoredUATFeedback,
    UATFeedback,
    WorkflowAssessment,
    WorkflowAssessmentRequest,
    WorkflowCreate,
    WorkflowEvent,
    WorkflowEventType,
    WorkflowRecord,
    WorkflowState,
)
from operational_ai_studio.privacy import PrivacyGuard


class WorkflowNotFoundError(KeyError):
    pass


class InvalidTransitionError(ValueError):
    pass


class WorkflowService:
    def __init__(
        self,
        retriever: KnowledgeRetriever | None = None,
        connectors: ConnectorRegistry | None = None,
        privacy: PrivacyGuard | None = None,
    ) -> None:
        self.retriever = retriever or KnowledgeRetriever()
        self.connectors = connectors or ConnectorRegistry()
        self.privacy = privacy or PrivacyGuard()
        self._records: dict[str, WorkflowRecord] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def assess(request: WorkflowAssessmentRequest) -> WorkflowAssessment:
        monthly_hours = request.monthly_volume * request.minutes_per_item / 60
        automation_share = 0.55
        if request.data_sensitivity == DataSensitivity.RESTRICTED:
            automation_share -= 0.2
        if len(request.systems) > 3:
            automation_share -= 0.1
        estimated_savings = round(monthly_hours * max(0.2, automation_share), 1)

        impact = min(45, int(monthly_hours / 8) + int(request.error_rate_percent / 5))
        feasibility_points = 35 - min(15, len(request.systems) * 3)
        if request.data_sensitivity == DataSensitivity.RESTRICTED:
            feasibility_points -= 10
        priority_score = max(0, min(100, 20 + impact + feasibility_points))

        if request.data_sensitivity == DataSensitivity.RESTRICTED:
            risk = RiskLevel.HIGH
            feasibility = (
                "Feasible with a mandatory human decision gate and restricted-data controls."
            )
        elif len(request.systems) > 4 or request.error_rate_percent >= 20:
            risk = RiskLevel.MEDIUM
            feasibility = "Feasible after validating system fields and exception ownership."
        else:
            risk = RiskLevel.LOW
            feasibility = "Suitable for a narrow prototype using representative cases."

        phases = [
            PrototypePhase(
                name="Map and baseline",
                days=2,
                owner="Business owner + workflow engineer",
                exit_criteria=(
                    "Current steps, baseline volume, exceptions, and decision owners are confirmed."
                ),
            ),
            PrototypePhase(
                name="Build thin slice",
                days=3,
                owner="Workflow engineer",
                exit_criteria="One safe path produces a cited recommendation and handoff artifact.",
            ),
            PrototypePhase(
                name="Business UAT",
                days=2,
                owner="Business owner",
                exit_criteria=(
                    f"A representative sample is reviewed against: {request.success_metric}"
                ),
            ),
            PrototypePhase(
                name="Adoption decision",
                days=1,
                owner="Business owner + operations lead",
                exit_criteria=(
                    "Results, exceptions, owner training, and rollback path are documented."
                ),
            ),
        ]
        plan = PrototypePlan(
            hypothesis=(
                f"A guided workflow can reduce effort in {request.workflow_name} while preserving "
                "business-owner control over exceptions."
            ),
            recommended_scope=[
                "One high-volume, repeatable case type",
                "Read-only retrieval plus a deterministic mock action",
                "Human review for restricted or irreversible decisions",
                "UAT measurement and an owner-ready handoff",
            ],
            out_of_scope=[
                "Autonomous policy or financial decisions",
                "Production credentials and live system writes",
                "Unreviewed processing of restricted personal data",
            ],
            phases=phases,
            total_days=sum(phase.days for phase in phases),
        )
        recommendation = (
            "Prototype now with a human gate."
            if risk == RiskLevel.HIGH
            else "Prototype now with a narrow sample and measured UAT."
        )
        business_case = (
            f"At {request.monthly_volume:,} items per month, the current workflow consumes about "
            f"{monthly_hours:,.1f} hours. A conservative prototype target is "
            f"{estimated_savings:,.1f} hours saved monthly, while measuring "
            f"{request.success_metric.lower()}."
        )
        return WorkflowAssessment(
            priority_score=priority_score,
            risk_level=risk,
            feasibility=feasibility,
            estimated_hours_saved_monthly=estimated_savings,
            recommendation=recommendation,
            business_case=business_case,
            prototype_plan=plan,
        )

    def search_knowledge(self, query: KnowledgeQuery) -> GroundedAnswer:
        return self.retriever.answer(
            query.question, query.business_area, query.limit, self.privacy
        )

    async def create_workflow(self, request: WorkflowCreate) -> WorkflowRecord:
        async with self._lock:
            now = datetime.now(UTC)
            workflow_id = str(uuid4())
            safe_request_result = self.privacy.redact_mapping(request.model_dump(mode="python"))
            safe_request = WorkflowCreate.model_validate(safe_request_result.value)
            redactions = list(safe_request_result.categories)
            query = " ".join(
                [
                    safe_request.assessment.workflow_name,
                    safe_request.case_description,
                    safe_request.assessment.current_process,
                    safe_request.assessment.desired_outcome,
                ]
            )
            evidence = self.retriever.search(
                query, safe_request.assessment.business_area, limit=3
            )
            assessment = self.assess(safe_request.assessment)
            state, decision = self._route(safe_request, assessment, evidence)
            audit = [
                AuditEntry(
                    sequence=1,
                    occurred_at=now,
                    actor="workflow_router",
                    action="workflow_created_and_routed",
                    rationale=decision.reason,
                    to_state=state,
                    redactions=redactions,
                )
            ]
            record = WorkflowRecord(
                id=workflow_id,
                created_at=now,
                updated_at=now,
                state=state,
                request=safe_request,
                assessment_result=assessment,
                sanitized_case=safe_request.case_description,
                safe_action_inputs=safe_request.action_inputs,
                decision=decision,
                evidence=evidence,
                audit_log=audit,
                handoff=self._handoff(
                    workflow_id, safe_request, state, evidence, [], len(audit), now
                ),
            )
            self._records[workflow_id] = record
            return record.model_copy(deep=True)

    def _route(
        self,
        request: WorkflowCreate,
        assessment: WorkflowAssessment,
        evidence: list[GroundedEvidence],
    ) -> tuple[WorkflowState, AgentDecision]:
        citation_ids = [item.document_id for item in evidence]
        if request.requested_action == "research_only":
            return WorkflowState.COMPLETED, AgentDecision(
                route=AgentRoute.KNOWLEDGE,
                confidence=0.96,
                reason=(
                    "The request only asks for grounded guidance, so no operational "
                    "action is needed."
                ),
                cited_document_ids=citation_ids,
            )
        if request.assessment.data_sensitivity == DataSensitivity.RESTRICTED:
            return WorkflowState.HUMAN_REVIEW, AgentDecision(
                route=AgentRoute.HUMAN_REVIEW,
                confidence=0.99,
                reason="Restricted data requires explicit review before any downstream action.",
                cited_document_ids=citation_ids,
            )
        if self.connectors.supports(request.requested_action):
            return WorkflowState.READY_FOR_ACTION, AgentDecision(
                route=AgentRoute.CONNECTOR,
                confidence=0.93 if assessment.risk_level == RiskLevel.LOW else 0.86,
                reason=(
                    "A supported reversible mock action is available; business approval "
                    "is required."
                ),
                cited_document_ids=citation_ids,
            )
        return WorkflowState.HUMAN_REVIEW, AgentDecision(
            route=AgentRoute.HUMAN_REVIEW,
            confidence=0.9,
            reason=(
                "No registered connector supports the requested action; an owner must "
                "choose a path."
            ),
            cited_document_ids=citation_ids,
        )

    async def list_workflows(
        self, state: WorkflowState | None = None
    ) -> list[WorkflowRecord]:
        async with self._lock:
            records = self._records.values()
            if state is not None:
                records = (record for record in records if record.state == state)
            return [record.model_copy(deep=True) for record in records]

    async def get_workflow(self, workflow_id: str) -> WorkflowRecord:
        async with self._lock:
            return self._copy_record(workflow_id)

    async def apply_event(self, workflow_id: str, event: WorkflowEvent) -> WorkflowRecord:
        async with self._lock:
            record = self._require_record(workflow_id)
            from_state = record.state
            rationale = event.note or (
                f"{event.event.value.replace('_', ' ').title()} by {event.actor}."
            )
            redactions: list[str] = []
            safe_note = self.privacy.redact_text(rationale)
            redactions.extend(safe_note.categories)

            if event.event == WorkflowEventType.APPROVE:
                if record.state == WorkflowState.HUMAN_REVIEW:
                    if not self.connectors.supports(record.request.requested_action):
                        raise InvalidTransitionError(
                            "Approval cannot continue because no connector supports the action."
                        )
                    record.state = WorkflowState.READY_FOR_ACTION
                    action = "human_review_approved"
                elif record.state == WorkflowState.READY_FOR_ACTION:
                    # The connector sees only the already-sanitized boundary payload.
                    payload = {
                        **record.safe_action_inputs,
                        "workflow_id": record.id,
                        "business_area": record.request.assessment.business_area.value,
                        "case": record.sanitized_case,
                    }
                    guarded_payload = self.privacy.redact_mapping(payload)
                    redactions.extend(guarded_payload.categories)
                    receipt = await self.connectors.execute(
                        record.request.requested_action, guarded_payload.value
                    )
                    record.connector_receipts.append(receipt)
                    record.state = WorkflowState.IN_PROGRESS
                    action = "connector_action_simulated"
                    safe_note = self.privacy.redact_text(
                        f"Approved mock action produced reference {receipt.external_id}."
                    )
                else:
                    raise InvalidTransitionError(f"Cannot approve from {record.state.value}.")
            elif event.event == WorkflowEventType.COMPLETE:
                if record.state != WorkflowState.IN_PROGRESS:
                    raise InvalidTransitionError(f"Cannot complete from {record.state.value}.")
                record.state = WorkflowState.COMPLETED
                action = "workflow_completed"
            elif event.event == WorkflowEventType.REJECT:
                if record.state not in {
                    WorkflowState.HUMAN_REVIEW,
                    WorkflowState.READY_FOR_ACTION,
                }:
                    raise InvalidTransitionError(f"Cannot reject from {record.state.value}.")
                record.state = WorkflowState.BLOCKED
                action = "workflow_blocked"
            elif event.event == WorkflowEventType.REOPEN:
                if record.state not in {WorkflowState.COMPLETED, WorkflowState.BLOCKED}:
                    raise InvalidTransitionError(f"Cannot reopen from {record.state.value}.")
                record.state = WorkflowState.HUMAN_REVIEW
                action = "workflow_reopened"
            else:  # pragma: no cover - protected by the enum
                raise InvalidTransitionError("Unknown workflow event.")

            now = datetime.now(UTC)
            record.updated_at = now
            record.audit_log.append(
                AuditEntry(
                    sequence=len(record.audit_log) + 1,
                    occurred_at=now,
                    actor=event.actor,
                    action=action,
                    rationale=safe_note.value,
                    from_state=from_state,
                    to_state=record.state,
                    redactions=sorted(set(redactions)),
                )
            )
            record.handoff = self._handoff(
                record.id,
                record.request,
                record.state,
                record.evidence,
                record.connector_receipts,
                len(record.audit_log),
                now,
            )
            return record.model_copy(deep=True)

    async def add_uat_feedback(
        self, workflow_id: str, feedback: UATFeedback
    ) -> WorkflowRecord:
        async with self._lock:
            record = self._require_record(workflow_id)
            safe_feedback = self.privacy.redact_text(feedback.feedback)
            now = datetime.now(UTC)
            stored = StoredUATFeedback(
                **feedback.model_dump(exclude={"feedback"}),
                feedback=safe_feedback.value,
                submitted_at=now,
                redactions=list(safe_feedback.categories),
            )
            record.uat_feedback.append(stored)
            record.updated_at = now
            record.audit_log.append(
                AuditEntry(
                    sequence=len(record.audit_log) + 1,
                    occurred_at=now,
                    actor=feedback.participant_role,
                    action="uat_feedback_recorded",
                    rationale=(
                        f"UAT {'accepted' if feedback.accepted else 'did not accept'} "
                        "the workflow; "
                        f"satisfaction {feedback.satisfaction}/5."
                    ),
                    from_state=record.state,
                    to_state=record.state,
                    redactions=list(safe_feedback.categories),
                )
            )
            record.handoff = self._handoff(
                record.id,
                record.request,
                record.state,
                record.evidence,
                record.connector_receipts,
                len(record.audit_log),
                now,
            )
            return record.model_copy(deep=True)

    async def metrics(self) -> AdoptionMetrics:
        async with self._lock:
            records = list(self._records.values())
            state_counts = Counter(record.state.value for record in records)
            feedback = [item for record in records for item in record.uat_feedback]
            workflows_with_uat = sum(bool(record.uat_feedback) for record in records)
            accepted = sum(item.accepted for item in feedback)
            satisfaction = sum(item.satisfaction for item in feedback)
            validated_hours = sum(
                item.time_saved_minutes * record.request.assessment.monthly_volume / 60
                for record in records
                for item in record.uat_feedback
                if item.accepted
            )
            total = len(records)
            feedback_count = len(feedback)
            return AdoptionMetrics(
                total_workflows=total,
                by_state={state.value: state_counts.get(state.value, 0) for state in WorkflowState},
                represented_business_areas=len(
                    {record.request.assessment.business_area for record in records}
                ),
                connector_actions=sum(len(record.connector_receipts) for record in records),
                uat_responses=feedback_count,
                workflows_with_uat=workflows_with_uat,
                uat_adoption_rate_percent=round(
                    workflows_with_uat / total * 100 if total else 0, 1
                ),
                uat_acceptance_rate_percent=round(
                    accepted / feedback_count * 100 if feedback_count else 0, 1
                ),
                average_satisfaction=round(
                    satisfaction / feedback_count if feedback_count else 0, 2
                ),
                validated_hours_saved_monthly=round(validated_hours, 1),
            )

    def connector_summaries(self) -> list[ConnectorSummary]:
        return self.connectors.summaries()

    def _require_record(self, workflow_id: str) -> WorkflowRecord:
        try:
            return self._records[workflow_id]
        except KeyError as exc:
            raise WorkflowNotFoundError(workflow_id) from exc

    def _copy_record(self, workflow_id: str) -> WorkflowRecord:
        return self._require_record(workflow_id).model_copy(deep=True)

    @staticmethod
    def _handoff(
        workflow_id: str,
        request: WorkflowCreate,
        state: WorkflowState,
        evidence: list[GroundedEvidence],
        receipts: list[ConnectorReceipt],
        audit_count: int,
        now: datetime,
    ) -> HandoffArtifact:
        status_text = {
            WorkflowState.READY_FOR_ACTION: (
                "Ready for the business owner to approve the mock action."
            ),
            WorkflowState.HUMAN_REVIEW: "Paused for a business-owner decision.",
            WorkflowState.IN_PROGRESS: "Mock action recorded; outcome confirmation is pending.",
            WorkflowState.COMPLETED: "Workflow complete and ready for results review.",
            WorkflowState.BLOCKED: "Stopped by a reviewer; no further action will occur.",
        }[state]
        next_action = {
            WorkflowState.READY_FOR_ACTION: "Approve or reject the proposed action.",
            WorkflowState.HUMAN_REVIEW: "Review the evidence, sensitivity, and requested action.",
            WorkflowState.IN_PROGRESS: (
                "Confirm the simulated result and mark the workflow complete."
            ),
            WorkflowState.COMPLETED: "Submit UAT feedback and decide whether to expand the sample.",
            WorkflowState.BLOCKED: "Document a revised approach or leave the workflow stopped.",
        }[state]
        return HandoffArtifact(
            title=f"Handoff: {request.assessment.workflow_name}",
            business_summary=(
                f"{request.assessment.business_area.value.replace('_', ' ').title()} workflow for "
                f"{request.assessment.desired_outcome.lower()}"
            ),
            owner=request.assessment.business_owner,
            current_status=status_text,
            next_action=next_action,
            acceptance_criteria=[
                request.assessment.success_metric,
                "Business owner can trace the recommendation to cited guidance.",
                "Exceptions retain a manual path and named owner.",
            ],
            evidence=[f"{item.document_id}: {item.title}" for item in evidence],
            connector_references=[item.external_id for item in receipts],
            audit_reference=f"workflow:{workflow_id}:entries:1-{audit_count}",
            updated_at=now,
        )
