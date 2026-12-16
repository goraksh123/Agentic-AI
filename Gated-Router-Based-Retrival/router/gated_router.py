from langchain_core.prompts import ChatPromptTemplate

from router.models import RetrievalPlan
from router.rules import deterministic_route


#Why this is gated: straightforward queries do not need an additional LLM call. 
# The classifier is only used when the rules cannot make a sufficiently confident decision.
#The confidence here is a routing score, not a statistically calibrated probability. 
# Calibrate thresholds using your own labelled query dataset.

ROUTER_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        """
        You are a retrieval strategy classifier.

        Select exactly one strategy:

        similarity:
            Simple semantic questions.

        mmr:
            Questions needing diverse, non-repetitive evidence.

        hybrid:
            Questions involving exact keywords, identifiers
            or a mixture of semantic and lexical search.

        multi_query:
            Broad, ambiguous or differently phrased questions.

        parent_child:
            Questions requiring broad context from long documents.

        hybrid_rerank:
            Complex comparisons requiring multiple sources
            and improved document ranking.

        Return a structured RetrievalPlan.

        Do not answer the user's question.
        Do not create access-control filters.
        Do not invent document permissions.
        """
    ),
    (
        "human",
        "Question: {question}"
    )
])


class GatedRetrievalRouter:

    def __init__(self, llm):

        self.classifier = llm.with_structured_output(
            RetrievalPlan
        )

    def route(self, question: str):

        # Gate 1: deterministic routing
        plan = deterministic_route(question)

        if plan and plan.confidence >= 0.90:
            return plan

        # Gate 2: LLM fallback
        try:

            result = (
                ROUTER_PROMPT
                | self.classifier
            ).invoke({
                "question": question
            })

            # Validate the returned decision
            if result.confidence >= 0.70:
                return result

        except Exception:
            pass

        # Safe fallback
        return RetrievalPlan(
            strategy="similarity",
            confidence=0.50,
            reason="Classifier unavailable or low confidence",
            top_k=5
        )