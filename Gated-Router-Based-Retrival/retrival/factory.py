from langchain_chroma import Chroma
from langchain_community.retrievers import BM25Retriever
from langchain.retrievers.ensemble import EnsembleRetriever


'''
The hybrid retriever uses weighted reciprocal-rank fusion to combine lexical and vector results. 
LangChain Reference+1


Important production detail: the example deliberately scopes authorised_documents before building BM25. 
Chroma's filter is applied to the vector branch, but it does not automatically constrain the separate BM25 branch.
 If you skip this step, a hybrid search could expose documents that the vector branch correctly excluded.

For a large enterprise corpus, replace in-memory BM25 with a search engine that supports native hybrid search 
and document-level security filters. For example, use Elasticsearch/OpenSearch or a vector database with native hybrid capabilities.

'''

class RetrieverFactory:

    def __init__(
        self,
        vector_store,
        authorised_documents
    ):
        self.vector_store = vector_store

        # This collection must already be scoped to the
        # user's authorised document set.
        self.authorised_documents = authorised_documents

        self.bm25 = None

        if authorised_documents:
            self.bm25 = BM25Retriever.from_documents(
                authorised_documents,
                k=10
            )

    def create(self, plan, metadata_filter=None):

        strategy = plan.strategy

        # Semantic similarity
        if strategy == "similarity":

            return self.vector_store.as_retriever(
                search_type="similarity",
                search_kwargs={
                    "k": plan.top_k,
                    **(
                        {"filter": metadata_filter}
                        if metadata_filter else {}
                    )
                }
            )

        # Maximum marginal relevance
        if strategy == "mmr":

            return self.vector_store.as_retriever(
                search_type="mmr",
                search_kwargs={
                    "k": plan.top_k,
                    "fetch_k": 25,
                    "lambda_mult": 0.5,
                    **(
                        {"filter": metadata_filter}
                        if metadata_filter else {}
                    )
                }
            )

        # Hybrid search: vector + BM25
        if strategy in [
            "hybrid",
            "hybrid_rerank"
        ]:

            vector_retriever = (
                self.vector_store.as_retriever(
                    search_type="similarity",
                    search_kwargs={
                        "k": 10,
                        **(
                            {"filter": metadata_filter}
                            if metadata_filter else {}
                        )
                    }
                )
            )

            # Return the vector retriever when no BM25 corpus is available,
            # rather than constructing an ensemble with a None retriever.
            if not self.bm25:
                return vector_retriever

            return EnsembleRetriever(
                retrievers=[
                    vector_retriever,
                    self.bm25
                ],
                weights=[0.6, 0.4]
            )

        # Multi-query starts with a semantic retriever.
        # The executor expands the query separately.
        if strategy == "multi_query":

            return self.vector_store.as_retriever(
                search_type="similarity",
                search_kwargs={
                    "k": plan.top_k,
                    **(
                        {"filter": metadata_filter}
                        if metadata_filter else {}
                    )
                }
            )

        raise ValueError(f"Unknown strategy: {strategy}")
