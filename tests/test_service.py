import asyncio

import pytest

from operational_ai_studio.connectors import DeterministicMockConnector
from operational_ai_studio.knowledge import KnowledgeRetriever
from operational_ai_studio.models import (
    BusinessArea,
    DataSensitivity,
    UATFeedback,
    WorkflowAssessmentRequest,
    WorkflowCreate,
    WorkflowEvent,
    WorkflowEventType,
    WorkflowState,
)
from operational_ai_studio.service import InvalidTransitionError, WorkflowService


def assessment_request(
    area: BusinessArea = BusinessArea.FINANCE,
    sensitivity: DataSensitivity = DataSensitivity.INTERNAL,
) -> WorkflowAssessmentRequest:
    return WorkflowAssessmentRequest(
        workflow_name="Exception review",
        business_area=area,
        business_owner="Operations Manager",
        current_process="An analyst reads each exception and prepares a task for another team.",
        pain_points=["Repeated review", "Slow handoff"],
        monthly_volume=600,
        minutes_per_item=10,
        error_rate_percent=9,
        systems=["source system", "task queue"],
        data_sensitivity=sensitivity,
        desired_outcome="route each exception to the right owner",
        success_metric="85% correct routing on first review",
    )


def workflow_request(
    area: BusinessArea = BusinessArea.FINANCE,
    sensitivity: DataSensitivity = DataSensitivity.INTERNAL,
    action: str = "create_task",
) -> WorkflowCreate:
    return WorkflowCreate(
        assessment=assessment_request(area, sensitivity),
        case_description="Send details to analyst@example.com for review of case 415-555-0134.",
        requested_action=action,
        action_inputs={
            "queue": "operations",
            "customer_name": "Private Person",
            "summary": "Follow up with analyst@example.com",
        },
    )


def test_assessment_builds_quantified_business_case_and_rapid_plan() -> None:
    result = WorkflowService.assess(assessment_request())

    assert result.priority_score >= 50
    assert result.estimated_hours_saved_monthly > 0
    assert "hours" in result.business_case
    assert result.prototype_plan.total_days == 8
    assert [phase.name for phase in result.prototype_plan.phases] == [
        "Map and baseline",
        "Build thin slice",
        "Business UAT",
        "Adoption decision",
    ]


def test_connector_lifecycle_redacts_boundaries_and_builds_audit_handoff() -> None:
    async def scenario() -> None:
        class CapturingRetriever(KnowledgeRetriever):
            last_query = ""

            def search(self, query, business_area=None, limit=3):
                self.last_query = query
                return super().search(query, business_area, limit)

        retriever = CapturingRetriever()
        service = WorkflowService(retriever=retriever)
        created = await service.create_workflow(workflow_request())

        assert created.state == WorkflowState.READY_FOR_ACTION
        assert "analyst@example.com" not in created.sanitized_case
        assert "analyst@example.com" not in retriever.last_query
        assert "analyst@example.com" not in str(created.request.model_dump())
        assert created.audit_log[0].redactions == ["customer_name", "email", "phone"]

        approved = await service.apply_event(
            created.id,
            WorkflowEvent(event=WorkflowEventType.APPROVE, actor="Finance Manager"),
        )
        assert approved.state == WorkflowState.IN_PROGRESS
        receipt = approved.connector_receipts[0]
        assert receipt.status == "simulated_success"
        assert receipt.safe_payload["customer_name"] == "[REDACTED:CUSTOMER_NAME]"
        assert "analyst@example.com" not in str(receipt.safe_payload)
        assert receipt.external_id in approved.handoff.connector_references

        completed = await service.apply_event(
            created.id,
            WorkflowEvent(event=WorkflowEventType.COMPLETE, actor="Finance Manager"),
        )
        assert completed.state == WorkflowState.COMPLETED
        assert [entry.sequence for entry in completed.audit_log] == [1, 2, 3]
        assert completed.handoff.next_action.startswith("Submit UAT")

        with pytest.raises(InvalidTransitionError):
            await service.apply_event(
                created.id,
                WorkflowEvent(event=WorkflowEventType.COMPLETE, actor="Finance Manager"),
            )

    asyncio.run(scenario())


def test_mock_connector_reference_is_deterministic_and_payload_sensitive() -> None:
    async def scenario() -> None:
        connector = DeterministicMockConnector()
        payload = {"queue": "operations", "case": "safe summary"}

        first = await connector.execute("create_task", payload)
        repeated = await connector.execute("create_task", payload)
        changed = await connector.execute("create_task", {**payload, "case": "other summary"})

        assert first.external_id == repeated.external_id
        assert first.external_id != changed.external_id
        assert first.safe_payload == payload

    asyncio.run(scenario())


def test_concurrent_workflows_hold_independent_states() -> None:
    async def scenario() -> None:
        service = WorkflowService()
        requests = [
            workflow_request(BusinessArea.HR, DataSensitivity.RESTRICTED),
            workflow_request(BusinessArea.FINANCE),
            workflow_request(BusinessArea.CUSTOMER_SUCCESS, action="research_only"),
        ]
        records = await asyncio.gather(
            *(service.create_workflow(request) for request in requests)
        )

        assert {record.state for record in records} == {
            WorkflowState.HUMAN_REVIEW,
            WorkflowState.READY_FOR_ACTION,
            WorkflowState.COMPLETED,
        }
        assert len({record.id for record in records}) == 3
        assert len(await service.list_workflows()) == 3
        assert len(await service.list_workflows(WorkflowState.HUMAN_REVIEW)) == 1

    asyncio.run(scenario())


def test_uat_feedback_updates_adoption_metrics_and_redacts_comment() -> None:
    async def scenario() -> None:
        service = WorkflowService()
        created = await service.create_workflow(workflow_request())
        updated = await service.add_uat_feedback(
            created.id,
            UATFeedback(
                participant_role="Operations Analyst",
                accepted=True,
                satisfaction=4,
                time_saved_minutes=6,
                feedback="Useful result; contact analyst@example.com for the exception detail.",
            ),
        )
        metrics = await service.metrics()

        assert "analyst@example.com" not in updated.uat_feedback[0].feedback
        assert updated.uat_feedback[0].redactions == ["email"]
        assert metrics.uat_responses == 1
        assert metrics.uat_adoption_rate_percent == 100
        assert metrics.uat_acceptance_rate_percent == 100
        assert metrics.average_satisfaction == 4
        assert metrics.validated_hours_saved_monthly == 60

    asyncio.run(scenario())
