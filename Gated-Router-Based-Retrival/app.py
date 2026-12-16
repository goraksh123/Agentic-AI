import os

from dotenv import load_dotenv

from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_chroma import Chroma
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from router.gated_router import GatedRetrievalRouter
from retrival.factory import RetrieverFactory
from retrival.executor import RetrievalExecutor
from retrival.security import build_chroma_filter
from retrival.quality_gate import retrieval_quality_gate
from retrival.retrieve_with_fallback import retrieve_with_fallback

load_dotenv()


# 1. Models

llm = ChatOllama(
    model="gemma3:4b",
    base_url="http://localhost:11434",
    temperature=0
)

embeddings = OllamaEmbeddings(
    model="nomic-embed-text",
    base_url="http://localhost:11434"
)


# 2. Persistent vector database

vector_store = Chroma(
    collection_name="enterprise_knowledge",
    persist_directory="./../ingestion-chucking-Langchain/data/chroma_db",
    embedding_function=embeddings
)


# 3. Example: authenticated user context
# In a real application, obtain this from your IAM/auth service.

principal = {
    "user_id": "user-101",
    "tenant_id": "bank-01",
    "allowed_classifications": ["PUBLIC", "INTERNAL"],
    "allowed_departments": ["Operations", "Compliance"]
}


# 4. Load or obtain the authorised BM25 document corpus.
# Replace this with your document-store/ACL query.

authorised_documents = []


# 5. Initialise components

router = GatedRetrievalRouter(llm)

factory = RetrieverFactory(
    vector_store=vector_store,
    authorised_documents=authorised_documents
)

executor = RetrievalExecutor(
    factory=factory,
    llm=llm
)


# 6. Answer prompt

answer_prompt = ChatPromptTemplate.from_template(
    """
    You are an enterprise knowledge assistant.

    Answer using only the supplied context.

    If the evidence does not support an answer,
    clearly say that sufficient evidence was not found.

    Do not invent trade IDs, policy rules, dates or facts.

    Include source document names in your answer.

    Question:
    {question}

    Context:
    {context}
    """
)

answer_chain = answer_prompt | llm | StrOutputParser()


def ask_question(question):

    # Gate 1 and Gate 2: select strategy
    plan = router.route(question)
    
    print("Selected strategy:", plan.strategy)
    print("Router reason:", plan.reason)
    print("Router confidence:", plan.confidence)
    print("Router top_k:", plan.top_k)
    print("Router rerank:", plan.rerank)
    print("Router query_rewrite:", plan.query_rewrite)
    print("Router parent_child:", plan.parent_child)
    print("Router multi_query:", plan.multi_query)
    print("Router fallback:", plan.fallback)
    print("Router version:", plan.version)
    

    # Build server-side access filter.
    # Add validated query filters here when implemented.
    metadata_filter = build_chroma_filter(
        principal=principal
    )



#. Normal Document retrieval flow: retrieve, check quality, generate answer.
    # Execute selected strategy
    docs = executor.retrieve(
        question=question,
        plan=plan,
        metadata_filter=metadata_filter
    )


    print("Retrieved documents:", len(docs))
    print("Retrieved document sources:", [doc.metadata.get("source") for doc in docs])

    # Gate 3: check retrieval result
    quality = retrieval_quality_gate(docs)
    
    print("Retrieval quality check:", quality)

    if not quality["passed"]:
#fallback: if the initial retrieval fails, try a hybrid strategy.
        #fallback_docs
        docs = retrieve_with_fallback(
            executor=executor,
            question=question,
            plan=plan,
            metadata_filter=metadata_filter
        )


        print("Fallback retrieved documents:", len(docs))
        print("Fallback retrieved document sources:", [doc.metadata.get("source") for doc in docs])
        
        
         # Gate 3-fallback : check retrieval result
        quality = retrieval_quality_gate(docs)
        
        print("Fallback retrieval quality check:", quality)
        
        
        return {
            "answer": (
                "I could not find sufficient authorised "
                "evidence to answer this question."
            ),
            "strategy": plan.strategy,
            "quality": quality,
            "sources": []
        }
        



    # Prepare context
    context = "\n\n".join(
        doc.page_content
        for doc in docs
    )

    # Generate answer
    answer = answer_chain.invoke({
        "question": question,
        "context": context
    })

    return {
        "answer": answer,
        "strategy": plan.strategy,
        "router_reason": plan.reason,
        "router_confidence": plan.confidence,
        "quality": quality,
        "sources": [
            {
                "source": doc.metadata.get("source"),
                "page": doc.metadata.get("page"),
                "chunk_id": doc.metadata.get("chunk_id")
            }
            for doc in docs
        ]
    }


if __name__ == "__main__":

    result = ask_question(
        "What is javaSE11 new features?"
    )

    print("Strategy:", result["strategy"])
    print("Reason:", result.get("router_reason"))
    print("Answer:", result["answer"])
    print("Sources:", result["sources"])









    '''
    Component	Production requirement
Router	Log selected strategy, reason, confidence and router version
Security	Enforce tenant, department and classification ACLs on every retrieval branch
Hybrid search	Apply identical permissions and query constraints to vector and lexical search
Multi-query	Limit generated queries, deduplicate documents and preserve the original query
Reranking	Add a cross-encoder or search-engine reranker after initial retrieval
Parent-child	Persist parent documents and child-to-parent mappings
Quality gate	Check relevance and evidence coverage, not just document count
Fallback	Set a maximum number of retrieval attempts
Monitoring	Track latency, empty results, retrieval quality and answer faithfulness
Audit	Store request ID, document IDs, model version, prompt version and strategy
'''