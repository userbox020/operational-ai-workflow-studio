import json
from pathlib import Path

from fastapi.testclient import TestClient

from operational_ai_studio.api import create_app
from operational_ai_studio.service import WorkflowService

EXAMPLES = Path(__file__).parents[1] / "examples" / "workflows.json"


def test_health_assessment_knowledge_and_connectors() -> None:
    client = TestClient(create_app(WorkflowService()))
    example = json.loads(EXAMPLES.read_text(encoding="utf-8"))[1]

    assert client.get("/health").json() == {
        "status": "ok",
        "mode": "deterministic_local",
        "external_dependencies": 0,
    }
    assessment = client.post("/assessments", json=example["assessment"])
    assert assessment.status_code == 200
    assert assessment.json()["prototype_plan"]["total_days"] == 8

    knowledge = client.post(
        "/knowledge/search",
        json={
            "question": "How should an invoice amount mismatch be triaged?",
            "business_area": "finance",
        },
    )
    assert knowledge.status_code == 200
    assert knowledge.json()["evidence"][0]["document_id"] == "FIN-AP-01"
    assert client.get("/connectors").json()[0]["operations"] == [
        "create_task",
        "lookup_record",
        "send_notification",
    ]


def test_api_workflow_lifecycle_filter_uat_and_errors() -> None:
    client = TestClient(create_app(WorkflowService()))
    example = json.loads(EXAMPLES.read_text(encoding="utf-8"))[1]

    created_response = client.post("/workflows", json=example)
    assert created_response.status_code == 201
    created = created_response.json()
    workflow_id = created["id"]
    assert created["state"] == "ready_for_action"

    active = client.get("/workflows", params={"state": "ready_for_action"})
    assert active.status_code == 200
    assert [item["id"] for item in active.json()] == [workflow_id]

    approved = client.post(
        f"/workflows/{workflow_id}/events",
        json={"event": "approve", "actor": "Accounts Payable Manager"},
    )
    assert approved.status_code == 200
    assert approved.json()["state"] == "in_progress"

    completed = client.post(
        f"/workflows/{workflow_id}/events",
        json={"event": "complete", "actor": "Accounts Payable Manager"},
    )
    assert completed.status_code == 200
    assert completed.json()["state"] == "completed"

    uat = client.post(
        f"/workflows/{workflow_id}/uat",
        json={
            "participant_role": "AP Analyst",
            "accepted": True,
            "satisfaction": 5,
            "time_saved_minutes": 4,
            "feedback": "Categories and handoff were clear.",
        },
    )
    assert uat.status_code == 200
    metrics = client.get("/metrics").json()
    assert metrics["total_workflows"] == 1
    assert metrics["connector_actions"] == 1
    assert metrics["uat_acceptance_rate_percent"] == 100

    conflict = client.post(
        f"/workflows/{workflow_id}/events",
        json={"event": "complete", "actor": "AP Analyst"},
    )
    assert conflict.status_code == 409
    assert client.get("/workflows/not-present").status_code == 404


def test_examples_cover_all_business_areas_and_validate_through_api() -> None:
    client = TestClient(create_app(WorkflowService()))
    examples = json.loads(EXAMPLES.read_text(encoding="utf-8"))

    responses = [client.post("/workflows", json=example) for example in examples]

    assert {example["assessment"]["business_area"] for example in examples} == {
        "hr",
        "finance",
        "customer_success",
    }
    assert all(response.status_code == 201 for response in responses)
    assert {response.json()["state"] for response in responses} == {
        "human_review",
        "ready_for_action",
        "completed",
    }
