import re

from router.models import RetrievalPlan


#These are starter rules, not a universal financial identifier parser.
#  For production, use instrument-specific validation and exact database lookups for trade IDs, ISINs and CUSIPs. 
# In particular, a nine-character CUSIP-shaped string is not necessarily a valid CUSIP.


TRADE_ID_PATTERN = re.compile(
    r"\bTRD[-_]?\d{6,}\b",
    re.IGNORECASE
)

ISIN_PATTERN = re.compile(
    r"\b[A-Z]{2}[A-Z0-9]{10}\b",
    re.IGNORECASE
)

CUSIP_PATTERN = re.compile(
    r"\b[A-Z0-9]{9}\b",
    re.IGNORECASE
)


def deterministic_route(question: str):

    q = question.lower()

    # Exact financial identifiers
    if (
        TRADE_ID_PATTERN.search(question)
        or ISIN_PATTERN.search(question)
        or CUSIP_PATTERN.search(question)
    ):
        return RetrievalPlan(
            strategy="hybrid",
            confidence=0.99,
            reason="Financial identifier detected",
            top_k=5
        )

    # Comparison questions
    if any(
        word in q
        for word in ["compare", "comparison", "difference"]
    ):
        return RetrievalPlan(
            strategy="hybrid_rerank",
            confidence=0.95,
            reason="Comparison query",
            top_k=10,
            rerank=True,
            query_rewrite=True
        )

    # Questions requiring broad document context
    if any(
        word in q
        for word in [
            "entire procedure",
            "complete process",
            "full policy",
            "whole document"
        ]
    ):
        return RetrievalPlan(
            strategy="parent_child",
            confidence=0.95,
            reason="Broad document context required",
            top_k=5
        )

    # Broad or ambiguous explanatory questions
    if any(
        word in q
        for word in [
            "different reasons",
            "various reasons",
            "explain in detail",
            "why does"
        ]
    ):
        return RetrievalPlan(
            strategy="multi_query",
            confidence=0.85,
            reason="Broad explanatory question",
            top_k=8,
            query_rewrite=True
        )

    return None