"""Connector contracts and a deterministic local implementation."""

import hashlib
import json
from typing import Any, Protocol

from operational_ai_studio.models import ConnectorReceipt, ConnectorSummary


class Connector(Protocol):
    name: str
    operations: frozenset[str]

    async def execute(self, operation: str, payload: dict[str, Any]) -> ConnectorReceipt: ...


class DeterministicMockConnector:
    name = "deterministic_mock"
    operations = frozenset({"create_task", "lookup_record", "send_notification"})

    async def execute(self, operation: str, payload: dict[str, Any]) -> ConnectorReceipt:
        if operation not in self.operations:
            raise ValueError(f"Unsupported connector operation: {operation}")
        canonical = json.dumps(
            {"operation": operation, "payload": payload}, sort_keys=True, separators=(",", ":")
        )
        external_id = f"mock-{hashlib.sha256(canonical.encode()).hexdigest()[:12]}"
        return ConnectorReceipt(
            connector=self.name,
            operation=operation,
            external_id=external_id,
            status="simulated_success",
            safe_payload=payload,
        )


class ConnectorRegistry:
    def __init__(self, connectors: list[Connector] | None = None) -> None:
        available = connectors or [DeterministicMockConnector()]
        self._connectors = {connector.name: connector for connector in available}

    def supports(self, operation: str) -> bool:
        return any(operation in connector.operations for connector in self._connectors.values())

    async def execute(self, operation: str, payload: dict[str, Any]) -> ConnectorReceipt:
        for connector in self._connectors.values():
            if operation in connector.operations:
                return await connector.execute(operation, payload)
        raise ValueError(f"No connector supports operation: {operation}")

    def summaries(self) -> list[ConnectorSummary]:
        return [
            ConnectorSummary(name=connector.name, operations=sorted(connector.operations))
            for connector in sorted(self._connectors.values(), key=lambda item: item.name)
        ]
