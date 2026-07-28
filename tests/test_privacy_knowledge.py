from operational_ai_studio.knowledge import KnowledgeRetriever
from operational_ai_studio.models import BusinessArea
from operational_ai_studio.privacy import PrivacyGuard


def test_privacy_guard_redacts_text_and_nested_sensitive_fields() -> None:
    guard = PrivacyGuard()

    result = guard.redact_mapping(
        {
            "customer_name": "Taylor Example",
            "details": {
                "message": "Contact taylor@example.com or 415-555-0199.",
                "safe_count": 42,
            },
        }
    )

    assert result.value["customer_name"] == "[REDACTED:CUSTOMER_NAME]"
    assert "taylor@example.com" not in result.value["details"]["message"]
    assert "415-555-0199" not in result.value["details"]["message"]
    assert result.value["details"]["safe_count"] == 42
    assert set(result.categories) == {"customer_name", "email", "phone"}


def test_retrieval_is_deterministic_relevant_and_cited() -> None:
    retriever = KnowledgeRetriever()
    query = "How should invoice amount mismatch exceptions be reviewed?"

    first = retriever.search(query, BusinessArea.FINANCE, limit=2)
    second = retriever.search(query, BusinessArea.FINANCE, limit=2)

    assert first == second
    assert first[0].document_id == "FIN-AP-01"
    assert all(item.excerpt and item.score > 0 for item in first)


def test_grounded_answer_redacts_question_before_retrieval() -> None:
    result = KnowledgeRetriever().answer(
        "Plan UAT and contact private.person@example.com",
        BusinessArea.CUSTOMER_SUCCESS,
        2,
        PrivacyGuard(),
    )

    assert result.redactions == ["email"]
    assert "private.person@example.com" not in result.answer
    assert "Sources:" in result.answer
    assert result.evidence
