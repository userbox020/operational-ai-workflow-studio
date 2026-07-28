"""FastAPI entry point."""

from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, status

from operational_ai_studio.models import (
    AdoptionMetrics,
    ConnectorSummary,
    GroundedAnswer,
    HealthResponse,
    KnowledgeQuery,
    UATFeedback,
    WorkflowAssessment,
    WorkflowAssessmentRequest,
    WorkflowCreate,
    WorkflowEvent,
    WorkflowRecord,
    WorkflowState,
)
from operational_ai_studio.service import (
    InvalidTransitionError,
    WorkflowNotFoundError,
    WorkflowService,
)


def create_app(service: WorkflowService | None = None) -> FastAPI:
    workflow_service = service or WorkflowService()
    app = FastAPI(
        title="Operational AI Workflow Studio",
        version="0.1.0",
        description=(
            "A deterministic API for assessing, prototyping, routing, and measuring "
            "business workflows."
        ),
    )

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", mode="deterministic_local", external_dependencies=0)

    @app.post("/assessments", response_model=WorkflowAssessment, tags=["assessment"])
    async def assess(request: WorkflowAssessmentRequest) -> WorkflowAssessment:
        return workflow_service.assess(request)

    @app.post("/knowledge/search", response_model=GroundedAnswer, tags=["knowledge"])
    async def search_knowledge(query: KnowledgeQuery) -> GroundedAnswer:
        return workflow_service.search_knowledge(query)

    @app.get("/connectors", response_model=list[ConnectorSummary], tags=["system"])
    async def connectors() -> list[ConnectorSummary]:
        return workflow_service.connector_summaries()

    @app.post(
        "/workflows",
        response_model=WorkflowRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["workflows"],
    )
    async def create_workflow(request: WorkflowCreate) -> WorkflowRecord:
        return await workflow_service.create_workflow(request)

    @app.get("/workflows", response_model=list[WorkflowRecord], tags=["workflows"])
    async def list_workflows(
        state_filter: Annotated[WorkflowState | None, Query(alias="state")] = None,
    ) -> list[WorkflowRecord]:
        return await workflow_service.list_workflows(state_filter)

    @app.get("/workflows/{workflow_id}", response_model=WorkflowRecord, tags=["workflows"])
    async def get_workflow(workflow_id: str) -> WorkflowRecord:
        try:
            return await workflow_service.get_workflow(workflow_id)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Workflow not found.") from exc

    @app.post(
        "/workflows/{workflow_id}/events",
        response_model=WorkflowRecord,
        tags=["workflows"],
    )
    async def apply_event(workflow_id: str, event: WorkflowEvent) -> WorkflowRecord:
        try:
            return await workflow_service.apply_event(workflow_id, event)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Workflow not found.") from exc
        except InvalidTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post(
        "/workflows/{workflow_id}/uat",
        response_model=WorkflowRecord,
        tags=["adoption"],
    )
    async def add_uat_feedback(workflow_id: str, feedback: UATFeedback) -> WorkflowRecord:
        try:
            return await workflow_service.add_uat_feedback(workflow_id, feedback)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Workflow not found.") from exc

    @app.get("/metrics", response_model=AdoptionMetrics, tags=["adoption"])
    async def metrics() -> AdoptionMetrics:
        return await workflow_service.metrics()

    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("operational_ai_studio.api:app", host="127.0.0.1", port=8000, reload=False)
