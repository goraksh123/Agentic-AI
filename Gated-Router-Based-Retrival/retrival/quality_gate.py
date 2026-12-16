'''
This is a simple availability check, not a relevance evaluator. In production, add one or more of:
- Similarity score thresholds, if your vector backend returns meaningful scores.
- A cross-encoder reranker.
- A query-document relevance classifier.
- A minimum evidence coverage check for multi-part questions.
'''



def retrieval_quality_gate(
    documents,
    minimum_documents=2
):

    if not documents:
        return {
            "passed": False,
            "reason": "No documents retrieved"
        }

    if len(documents) < minimum_documents:
        return {
            "passed": False,
            "reason": "Insufficient retrieval results"
        }

    return {
        "passed": True,
        "reason": "Retrieval returned sufficient documents"
    }