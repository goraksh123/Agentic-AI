from router.models import RetrievalPlan
from retrival.quality_gate import retrieval_quality_gate


def retrieve_with_fallback(
    executor,
    question,
    plan,
    metadata_filter
):

    docs = executor.retrieve(
        question,
        plan,
        metadata_filter
    )

    quality = retrieval_quality_gate(docs)

    if quality["passed"]:
        return docs, plan.strategy

    # Escalate only when the initial strategy fails.
    fallback_plan = RetrievalPlan(
        strategy="hybrid",
        confidence=0.80,
        reason="Fallback after weak initial retrieval",
        top_k=10
    )

    fallback_docs = executor.retrieve(
        question,
        fallback_plan,
        metadata_filter
    )

    return fallback_docs, "hybrid_fallback"