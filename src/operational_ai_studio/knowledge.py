"""Dependency-free retrieval over a small, curated operations knowledge base."""

import math
import re
from dataclasses import dataclass

from operational_ai_studio.models import BusinessArea, GroundedAnswer, GroundedEvidence
from operational_ai_studio.privacy import PrivacyGuard


@dataclass(frozen=True)
class KnowledgeArticle:
    document_id: str
    title: str
    areas: tuple[BusinessArea, ...]
    content: str


ARTICLES = (
    KnowledgeArticle(
        "HR-ONBOARD-01",
        "Employee onboarding controls",
        (BusinessArea.HR,),
        "Use a checklist with named owners for access, payroll, equipment, and policy tasks. "
        "Keep employee identifiers out of automation logs. Require human approval before any "
        "employment-status or compensation change.",
    ),
    KnowledgeArticle(
        "FIN-AP-01",
        "Invoice exception triage",
        (BusinessArea.FINANCE,),
        "Classify invoice exceptions by missing purchase order, amount mismatch, duplicate risk, "
        "or vendor detail issue. Automation may prepare a queue, but payment release and "
        "bank-detail changes require an authorized reviewer.",
    ),
    KnowledgeArticle(
        "CS-ESC-01",
        "Customer escalation handoff",
        (BusinessArea.CUSTOMER_SUCCESS,),
        "Summarize the customer impact, urgency, prior attempts, owner, and promised next update. "
        "Create one tracked task and preserve source references so the receiving team can validate "
        "the context without asking the customer to repeat it.",
    ),
    KnowledgeArticle(
        "OPS-UAT-01",
        "Operational prototype UAT",
        (BusinessArea.HR, BusinessArea.FINANCE, BusinessArea.CUSTOMER_SUCCESS),
        "Run a small representative sample with business owners. Capture acceptance, satisfaction, "
        "minutes saved, exceptions, and false positives. Expand only after the acceptance criteria "
        "and a manual fallback are demonstrated.",
    ),
    KnowledgeArticle(
        "OPS-AUDIT-01",
        "Audit and human review baseline",
        (BusinessArea.HR, BusinessArea.FINANCE, BusinessArea.CUSTOMER_SUCCESS),
        "Every automated recommendation should record the input class, evidence, route, rationale, "
        "state change, actor, and downstream reference. Restricted data or irreversible actions "
        "must pause for explicit human review.",
    ),
)


class KnowledgeRetriever:
    def __init__(self, articles: tuple[KnowledgeArticle, ...] = ARTICLES) -> None:
        self.articles = articles

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {
            token
            for token in re.findall(r"[a-z0-9]+", text.lower())
            if len(token) > 2
        }

    def search(
        self, query: str, business_area: BusinessArea | None = None, limit: int = 3
    ) -> list[GroundedEvidence]:
        query_tokens = self._tokens(query)
        ranked: list[tuple[float, KnowledgeArticle]] = []
        for article in self.articles:
            article_tokens = self._tokens(f"{article.title} {article.content}")
            overlap = len(query_tokens & article_tokens)
            lexical_score = overlap / math.sqrt(max(1, len(query_tokens) * len(article_tokens)))
            area_bonus = 0.18 if business_area and business_area in article.areas else 0.0
            ranked.append((lexical_score + area_bonus, article))

        ranked.sort(key=lambda item: (-item[0], item[1].document_id))
        selected = [item for item in ranked if item[0] > 0][:limit]
        if not selected:
            fallback = next(
                article for article in self.articles if article.document_id == "OPS-UAT-01"
            )
            selected = [(0.01, fallback)]
        return [
            GroundedEvidence(
                document_id=article.document_id,
                title=article.title,
                excerpt=article.content,
                score=round(score, 4),
            )
            for score, article in selected
        ]

    def answer(
        self,
        question: str,
        business_area: BusinessArea | None,
        limit: int,
        privacy: PrivacyGuard,
    ) -> GroundedAnswer:
        safe_question = privacy.redact_text(question)
        evidence = self.search(safe_question.value, business_area, limit)
        source_summary = " ".join(item.excerpt for item in evidence)
        answer = (
            f"Recommended operating approach: {source_summary} "
            f"Sources: {', '.join(item.document_id for item in evidence)}."
        )
        return GroundedAnswer(
            answer=answer,
            evidence=evidence,
            redactions=list(safe_question.categories),
        )
