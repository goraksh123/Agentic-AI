from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser


'''
This executor handles the primary retrieval paths.
 Parent-child retrieval is intentionally injected as a separately configured component: 
 it needs its own child index, parent document store and lifecycle management.
  Do not silently pretend that ordinary vector similarity is parent-child retrieval.

For multi-query retrieval, 
each generated query must use the same user-authorisation scope.
 The code above achieves that by using the same scoped retriever factory.


'''


QUERY_EXPANSION_PROMPT = ChatPromptTemplate.from_template(
    """
    Generate three alternative search queries for the
    following enterprise knowledge-base question.

    Preserve exact identifiers and important terminology.

    Return only one query per line.

    Question:
    {question}
    """
)


class RetrievalExecutor:

    def __init__(
        self,
        factory,
        llm,
        parent_retriever=None
    ):

        self.factory = factory
        self.llm = llm
        self.parent_retriever = parent_retriever

        self.query_chain = (
            QUERY_EXPANSION_PROMPT
            | llm
            | StrOutputParser()
        )

    @staticmethod
    def deduplicate(documents):

        unique = {}
        for doc in documents:

            key = (
                doc.metadata.get("chunk_id")
                or (
                    doc.metadata.get("source"),
                    doc.metadata.get("page"),
                    doc.page_content[:100]
                )
            )

            unique[key] = doc

        return list(unique.values())

    def retrieve(
        self,
        question,
        plan,
        metadata_filter=None
    ):

        # Parent-child retrieval
        if plan.strategy == "parent_child":

            if self.parent_retriever is None:
                raise RuntimeError(
                    "Parent retriever is not configured"
                )

            docs = self.parent_retriever.invoke(
                question
            )

        # Multi-query retrieval
        elif plan.strategy == "multi_query":

            queries = [question]

            try:
                rewritten = self.query_chain.invoke({
                    "question": question
                })

                queries.extend([
                    q.strip()
                    for q in rewritten.splitlines()
                    if q.strip()
                ][:3])

            except Exception:
                # Original query remains usable
                pass

            retriever = self.factory.create(
                plan,
                metadata_filter
            )

            results = []

            for query in queries:
                results.extend(
                    retriever.invoke(query)
                )

            docs = self.deduplicate(results)

        # Other retrieval strategies
        else:

            retriever = self.factory.create(
                plan,
                metadata_filter
            )

            docs = retriever.invoke(question)

        return docs