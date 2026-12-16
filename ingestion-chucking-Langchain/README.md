For your application using Ollama + Gemma 3:4B + Nomic embeddings + LangChain + Chroma, I recommend building ingestion as an independent subsystem rather than putting document loading, chunking and vector indexing inside app.py.

The ingestion pipeline should solve five separate problems:
1. Document loading: Identify the file type and extract its content correctly.
2. Document preprocessing: Clean content, preserve page numbers, headings, tables and metadata.
3. Chunking: Choose a splitting strategy appropriate to the document structure.
4. Indexing: Generate embeddings and store chunks in the vector database.
5. Document lifecycle management: Detect new, modified, deleted and renamed files, and update the index without creating duplicates.
The most important production requirement is this:

When a file changes, the pipeline must replace its old indexed chunks with new chunks. It must not simply insert the new chunks alongside the old ones.

I will use a local persistent Chroma database in the example. The same architecture can later be adapted to Qdrant, PostgreSQL pgvector or Pinecone.



2. Which loader and chunking strategy should be used for each file?
First, separate two decisions:
- The loader determines how content is extracted.
- The chunker determines how extracted content is divided.
A PDF loader does not automatically imply one particular chunking method.
File loader and chunking decision table
File extension	Recommended loader	Recommended chunking
.pdf	PyPDF / PyMuPDF	Page-aware + recursive
.docx	Docx2txt / Unstructured	Heading-aware + recursive
.txt	TextLoader	Recursive character
.md	TextLoader	Markdown header
.csv	CSVLoader / custom	Row or record-based
.xlsx	OpenPyXL / Unstructured	Sheet and row-based
.pptx	Python PPTX / Unstructured	Slide-based
.html	BS4 / Unstructured	DOM or heading-aware
.json	JSON parser	Record or field-based
.py, .java	Source parser	Language-aware
.xml	XML parser	Element-based




Recommended chunk sizes
These are starting values, not universal defaults.
Strategy	Starting size	Overlap
Recursive text	1,000 characters	150
Markdown headers	Section-based	Optional recursive split
PDF page-aware	1,000 characters	150
DOCX heading-aware	1,000 characters	150
CSV records	1 row or grouped rows	Usually 0
Excel records	1 row or grouped rows	Usually 0
PPTX	1 slide or grouped slides	Usually 0
Source code	Function/class-based	Small
Parent-child	Parent 2,000; child 400	Parent 200; child 50




enterprise_rag/
│
├── app.py
├── .env
├── requirements.txt
│
├── config/
│   └── settings.py
│
├── ingestion/
│   ├── __init__.py
│   ├── loaders.py
│   ├── chunking.py
│   ├── registry.py
│   ├── pipeline.py
│   └── scanner.py
│
├── vectorstore/
│   └── chroma_store.py
│
├── data/
│   ├── incoming/
│   └── chroma_db/
│
└── logs/



The key modules have separate responsibilities:
Module	Responsibility
loaders.py	Read different file formats
chunking.py	Select and apply chunking strategies
registry.py	Track files, versions, hashes and chunk IDs
pipeline.py	Orchestrate indexing and updates
scanner.py	Detect added, changed and deleted files
chroma_store.py	Initialise vector storage




How to choose the chunk size?
Do not choose a chunk size solely based on file extension.

For example:
- A policy document may benefit from 1,000–1,500 characters.
- A transaction record may need only 200–500 characters.
- A code function should ideally remain intact.
- A large table may need to be split by rows while retaining column headings.
You should evaluate chunk size using Recall@K and answer faithfulness, not just token count.
\


8. Document registry: how to know whether a file is new or changed
This is the most important part of incremental ingestion.

Imagine the following scenario:
First ingestion — 1 December
aml_policy.pdf
Indexed

SHA256 = ABC123

Chunk IDs = C1, C2, C3, C4

Second ingestion — 5 December
aml_policy.pdf
Modified

SHA256 = XYZ789

New chunk IDs = N1, N2, N3, N4, N5

Expected operation
1. Calculate the new checksum.
2. Detect that the checksum has changed.
3. Load and chunk the modified file.
4. Index new chunks as staging records.
5. Retire old chunks and activate new chunks.
6. Update the registry and remove retired chunks.



Why SHA256?
File size and modification time are not enough.

A file may be modified while retaining the same size. A file may also be copied from another location and have a different timestamp but identical content.

Use SHA256 to identify actual content changes.




Why do we need the raw collection as well as LangChain's vector_store?
- LangChain vector_store provides the standard retrieval and document indexing interface.
- The Chroma collection handle lets the ingestion lifecycle update metadata states and clean up retired chunks.
This implementation uses Chroma's metadata update capability. Pin and test your Chroma version when deploying it.





D. Add reconciliation after crashes
Imagine this sequence:
1. New chunks are inserted.
2. Old chunks are marked RETIRED.
3. The application crashes.
4. The registry still says the old version is active.
The next application run must not simply delete all retired chunks. The registry says the old chunks are still authoritative.

A reconciliation process should:
- Restore the registry's active chunk IDs to ACTIVE.
- Remove unreferenced staging chunks after an appropriate timeout.
- Remove unreferenced active chunks created by a failed registry commit.
- Delete retired chunks that are no longer referenced by an active registry record.
Here is the core logic:



5. How do you keep the pipeline up to date automatically?
There are three useful approaches.
Option 1: Scheduled scanning
Recommended starting point
Run a full directory scan every 5 or 10 minutes.
*/5 * * * * /path/to/venv/bin/python /path/to/run_ingestion.py


Advantages: simple, recoverable, catches missed file events.

Option 2: File-system watcher

Use Python watchdog to detect create, modify, move and delete events.

Advantages: faster updates.

Disadvantages: file events can be duplicated, coalesced or missed during downtime. Debounce events and still run periodic reconciliation.

Option 3: Queue-based ingestion
Enterprise deployment
File event → message queue → ingestion worker → registry → vector store.

Use Celery/RQ with Redis or a cloud message queue.

Advantages: retry policies, concurrency control, backpressure and worker scaling.

For your first implementation, I recommend scheduled scanning plus a recovery job. Introduce a queue when you have multiple document sources or concurrent ingestion workers.
16. What happens when the embedding model changes?
This is a frequently overlooked production case.

Suppose you initially use:
nomic-embed-text


Later, you decide to migrate to another embedding model.

Even if the new model produces better embeddings, you cannot safely mix vectors generated by different embedding spaces in one collection and expect meaningful similarity results.

Use a versioned collection strategy:
enterprise_knowledge_v1
    |
    | Old embedding model
    |
    v
enterprise_knowledge_v2
    |
    | New embedding model
    |
    v
Reindex all documents
    |
    v
Evaluate retrieval quality
    |
    v
Switch active collection


For a model migration:
1. Create a new collection.
2. Reprocess all source documents.
3. Generate new embeddings.
4. Run your retrieval evaluation dataset.
5. Switch the application to the new collection.
6. Retain the old collection temporarily for rollback.
7. Delete it after the rollback window.
A change to the embedding model, chunking configuration or loader implementation should be treated as an index-version change.

17. Additional production scenarios you should handle
These are important beyond basic file change detection.
Scenario	Recommended handling
Same file uploaded twice	SHA256 comparison; skip unchanged content
Two different files with identical content	Keep separate source IDs if permissions or provenance differ
File being uploaded while scanning	Wait for stable size/mtime or require atomic file rename after upload
Corrupt PDF	Mark ingestion failed; preserve previous active version
Scanned PDF	OCR fallback
Password-protected PDF	Reject or route through an authorised decryption process
Very large files	Streaming extraction and batched embedding
Embedding API/model failure	Retry with exponential backoff
Chroma unavailable	Keep job pending; retry without marking successful
Application crash during update	Reconcile registry and vector-store states
File rename	Index new source and retire old source
File deletion	Delete its chunks and mark registry record deleted
ACL changes	Reindex or update security metadata immediately
Chunking algorithm changes	Reprocess affected documents
Embedding model changes	Create a new vector collection and reindex
Duplicate ingestion jobs	Source-level distributed lock or unique job constraint
Multiple tenants	Separate tenant scope and enforce document ACLs on every search

One correction to the metadata assignment in pipeline.py
Use this order when constructing chunk metadata:
metadata = dict(chunk.metadata)# Trusted source-level metadata overrides parser metadata.metadata.update(self.trusted_metadata)# System-generated source metadata cannot be overridden.metadata.update(base_metadata)# Finally, assign system-generated chunk metadata.metadata.update({    "chunk_id": chunk_id,    "chunk_index": index,    "ingestion_status": "STAGING"})



For a multi-tenant system, replace the global trusted_metadata dictionary with a source-specific metadata resolver. For example, a document uploaded to the Compliance repository should receive its tenant, department and classification from the repository's trusted configuration, not from its filename or contents.
Should you use LangChain's Indexing API instead?
LangChain also provides an Indexing API with a RecordManager for deduplication and cleanup.

Its cleanup modes include:
- incremental: cleans up previous versions of documents from sources being reindexed, but does not automatically remove missing source files.
- full: can remove deleted source documents, but performs cleanup after indexing.
- scoped_full: cleans up within the source scope seen during indexing.
These behaviours are documented in the LangChain Indexing API reference. 
LangChain Reference+1


For your application, I would choose between:
- LangChain Indexing API: simpler ingestion and deduplication for conventional indexing workflows.
- Custom registry approach above: more control over document versions, staging, activation, failure recovery and audit history.
You should not use both as independent authorities for the same document lifecycle.





8. Final recommended architecture
Enterprise RAG ingestion architecture
1. Document source layer
   
   Local directories, network storage, SharePoint, S3 or document-management systems.
2. Change detection layer
   
   SHA256, source ID, file version and deletion detection.
3. Loader layer
   
   PDF, DOCX, Excel, CSV, PowerPoint, HTML, JSON and source-code loaders.
4. Preprocessing layer
   
   Text normalisation, OCR, table handling and metadata enrichment.
5. Chunking strategy router
   
   Recursive, header-based, page-based, record-based, language-aware and parent-child.
6. Embedding layer
   
   Ollama Nomic embeddings with batched processing.
7. Index management layer
   
   Chroma + document registry + versioning + lifecycle cleanup.
8. Monitoring and recovery
   
   Retry queue, audit logs, failed jobs and reconciliation.

What I recommend building first
Implement in this order:
Phase	Deliverable
1	PDF, DOCX, TXT, MD, CSV and XLSX loaders
2	Extension-based chunking router
3	Persistent Chroma indexing
4	SHA256-based change detection
5	Registry and old-chunk replacement
6	Deleted-file detection
7	OCR and advanced document parsing
8	Queue-based workers, retries and monitoring
9	Blue-green embedding/index migration

My architectural recommendation: Keep ingestion independent from your retrieval router. The ingestion pipeline should create and maintain a consistent document index. Your similarity, MMR, Multi-Query and Parent-Child retrievers should consume that index without knowing how the original files were loaded.

That separation will make your RAG application significantly easier to maintain, test and scale.