
import hashlib
import json
import logging

from pathlib import Path
from filelock import FileLock

from config.settings import Settings
from ingestion.loaders import DocumentLoaderRegistry
from ingestion.chunking import ChunkingStrategyRouter
from ingestion.text_utils import (
    sanitize_unicode_text,
    sanitize_metadata
)
from langchain_core.documents import Document


logger = logging.getLogger(__name__)


"""

10. Complete incremental ingestion pipeline
This is the central module. It handles:
- New files.
- Unchanged files.
- Modified files.
- Failed ingestion.
- Chunk ID generation.
- Staging and activation.
- Old chunk deletion.
- Duplicate prevention.
- Pipeline-version changes.


Why this implementation uses STAGING, ACTIVE and RETIRED
This is important for avoiding duplicate results during document updates.
1. New chunks created
STAGING
Not visible to normal retrieval.


2. Old chunks retired
RETIRED
No longer visible to normal retrieval.


3. New chunks activated
ACTIVE
New version becomes searchable.


4. Old chunks deleted

Physical cleanup after successful indexing.

This is a controlled per-file update, not a distributed atomic transaction. There can be a short period when no active chunks for that file are visible between retiring the old version and activating the new one. For strict zero-downtime updates, use generation-based indexing and an atomic active-generation pointer in your retrieval layer, or blue-green collections.

Also, if the process crashes between the Chroma update and the SQLite registry commit, a reconciliation job is needed to repair orphaned staging/retired chunks. I cover that below.


"""





def sha256_file(path):

    digest = hashlib.sha256()

    with open(path, "rb") as file:

        for block in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):
            digest.update(block)

    return digest.hexdigest()

def sanitize_unicode(value: str) -> str:
    if value is None:
        return ""

    return (
        str(value)
        .encode("utf-8", errors="replace")
        .decode("utf-8")
    )

def make_id(value: str) -> str:
    if value is None:
        value = ""

    # Safely handle malformed Unicode and isolated surrogate characters.
    normalized_value = str(value).encode(
        "utf-8",
        errors="replace"
    )

    return hashlib.sha256(normalized_value).hexdigest()


class IngestionPipeline:

    def __init__(
        self,
        vector_store,
        raw_collection,
        registry,
        embeddings,
        trusted_metadata=None
    ):

        self.vector_store = vector_store
        self.collection = raw_collection
        self.registry = registry
        self.embeddings = embeddings

        self.loader = DocumentLoaderRegistry()
        self.chunker = ChunkingStrategyRouter()

        # Must come from trusted source configuration,
        # not from document contents or an LLM.
        self.trusted_metadata = trusted_metadata or {}

        self.root = Path(
            Settings.DOCUMENT_ROOT
        ).resolve()

        self.pipeline_signature = (
            f"{Settings.PIPELINE_VERSION}"
            f"|embedding={Settings.EMBEDDING_MODEL}"
            f"|chunk_size={Settings.CHUNK_SIZE}"
            f"|chunk_overlap={Settings.CHUNK_OVERLAP}"
        )

    def get_source_id(self, path):

        relative_path = path.relative_to(
            self.root
        ).as_posix()

        return make_id(relative_path)

    def get_file_metadata(
        self,
        path,
        source_id,
        file_hash
    ):

        relative_path = path.relative_to(
            self.root
        ).as_posix()

        return {
            "source": relative_path,
            "source_id": source_id,
            "file_hash": file_hash,
            "file_type": path.suffix.lower(),
            "file_size": path.stat().st_size,
            "embedding_model": Settings.EMBEDDING_MODEL,
            "pipeline_version": self.pipeline_signature
        }

    def make_chunk_id(
        self,
        source_id,
        file_hash,
        index,
        content
    ):

        content_hash = make_id(content)

        value = (
            f"{source_id}|{file_hash}|"
            f"{self.pipeline_signature}|"
            f"{index}|{content_hash}"
    )

        return make_id(value)

    def update_status(self, ids, status):

        if not ids:
            return

        # Update existing metadata without changing embeddings.
        existing = self.collection.get(
            ids=ids,
            include=["metadatas"]
        )

        found_ids = existing.get("ids", [])
        metadata_list = existing.get("metadatas", [])

        updated_metadata = []

        for metadata in metadata_list:

            metadata = dict(metadata or {})
            metadata["ingestion_status"] = status

            updated_metadata.append(metadata)

        if found_ids:
            self.collection.update(
                ids=found_ids,
                metadatas=updated_metadata
            )

    def delete_ids(self, ids):

        if ids:
            self.collection.delete(
                ids=ids
            )

    def delete_source(self, source_id):

        record = self.registry.get(source_id)

        if not record:
            return

        old_ids = record["chunk_ids"]

        # Make old chunks invisible first.
        self.update_status(
            old_ids,
            "RETIRED"
        )

        # Delete old vectors.
        self.delete_ids(old_ids)

        # Mark source as deleted only after cleanup succeeds.
        self.registry.mark_deleted(source_id)

        logger.info(
            "DELETED source=%s",
            record["source_path"]
        )

    def ingest_file(self, file_path):

        path = Path(file_path).resolve()

        # Prevent indexing files outside the configured root.
        try:
            path.relative_to(self.root)
        except ValueError:
            raise ValueError(
                "File is outside the configured document root"
            )

        if path.is_symlink() or not path.is_file():
            raise ValueError("Invalid file")

        if path.stat().st_size == 0:
            raise ValueError("Empty file")

        max_size = (
            Settings.MAX_FILE_SIZE_MB * 1024 * 1024
        )

        if path.stat().st_size > max_size:
            raise ValueError("File exceeds maximum size")

        source_id = self.get_source_id(path)

        lock_path = (
            Path(Settings.REGISTRY_DB).parent
            / "locks"
            / f"{source_id}.lock"
        )

        lock_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        # Prevent two workers processing the same source
        # simultaneously on a shared local filesystem.
        with FileLock(str(lock_path), timeout=120):

            file_hash = sha256_file(path)

            old_record = self.registry.get(source_id)

            # Skip files that have not changed.
            if (
                old_record
                and old_record["file_hash"] == file_hash
                and old_record["pipeline_version"]
                    == self.pipeline_signature
                and old_record["status"] == "ACTIVE"
            ):

                logger.info(
                    "UNCHANGED source=%s",
                    path.name
                )

                return "UNCHANGED"

            logger.info(
                "PROCESSING source=%s",
                path.name
            )

            # Step 1: Load
            loaded_docs = self.loader.load(path)

            # Step 2: Apply chunking
            chunks = self.chunker.split(
                loaded_docs,
                path.suffix
            )

            if not chunks:
                raise ValueError(
                    "No chunks generated"
                )

            # Step 3: Prepare new chunk documents
            base_metadata = self.get_file_metadata(
                path,
                source_id,
                file_hash
            )

            new_ids = []
            indexed_chunks = []

            for index, chunk in enumerate(chunks):

                # content = chunk.page_content.strip()
                #content = sanitize_unicode(chunk.page_content.strip())
                
                # 1. Sanitize actual extracted chunk text
                content = sanitize_unicode_text(
                    chunk.page_content.strip()
                )

                if not content:
                    continue

                chunk_id = self.make_chunk_id(
                    source_id,
                    file_hash,
                    index,
                    content
                )
                
                # 2. Sanitize metadata
                clean_metadata = sanitize_metadata(
                    chunk.metadata
                )

                metadata = dict(clean_metadata)


                # System-owned fields override parser metadata.
                metadata.update(base_metadata)

                metadata.update(
                    self.trusted_metadata
                )

                metadata.update({
                    "chunk_id": chunk_id,
                    "chunk_index": index,
                    "ingestion_status": "STAGING"
                })

                #chunk.metadata = metadata
                
                clean_chunk = Document(
                    page_content=content,
                    metadata=metadata
                )

                    # Step 5: Final Unicode validation
                if any(
                    0xD800 <= ord(char) <= 0xDFFF
                    for char in clean_chunk.page_content
                ):
                    raise ValueError(
                        f"Invalid Unicode in chunk {index}"
                    )
                

                new_ids.append(chunk_id)
                indexed_chunks.append(clean_chunk)

            if not indexed_chunks:
                raise ValueError(
                    "All generated chunks were empty"
                )

            old_ids = (
                old_record["chunk_ids"]
                if old_record else []
            )

            manifest_committed = False
            added_ids = []

            try:

                # Step 4: Add new chunks in batches.
                # New chunks are invisible to retrievers
                # that enforce ingestion_status=ACTIVE.

                batch_size = Settings.BATCH_SIZE

                for start in range(
                    0,
                    len(indexed_chunks),
                    batch_size
                ):

                    batch_docs = indexed_chunks[
                        start:start + batch_size
                    ]

                    batch_ids = new_ids[
                        start:start + batch_size
                    ]

                    # Register the IDs for cleanup before attempting the write.
                    added_ids.extend(batch_ids)

                    self.vector_store.add_documents(
                        documents=batch_docs,
                        ids=batch_ids
                    )

                    added_ids.extend(batch_ids)

                # Step 5: Retire old chunks.
                self.update_status(
                    old_ids,
                    "RETIRED"
                )

                # Step 6: Activate new chunks.
                self.update_status(
                    new_ids,
                    "ACTIVE"
                )

                # Step 7: Commit registry.
                self.registry.upsert({
                    "source_id": source_id,
                    "source_path": str(path),
                    "file_hash": file_hash,
                    "pipeline_version": self.pipeline_signature,
                    "chunk_ids": new_ids,
                    "status": "ACTIVE"
                })

                manifest_committed = True

                # Step 8: Delete retired chunks.
                # If deletion fails, they remain RETIRED and
                # are excluded by the retrieval filter.
                try:
                    self.delete_ids(old_ids)
                except Exception:
                    logger.exception(
                        "Old chunk cleanup pending: %s",
                        path.name
                    )

                logger.info(
                    "INDEXED source=%s chunks=%d",
                    path.name,
                    len(new_ids)
                )

                return "INDEXED"

            except Exception:

                logger.exception(
                    "INGESTION FAILED source=%s",
                    path.name
                )

                if not manifest_committed:

                    # Restore old version if it still exists.
                    try:
                        self.update_status(
                            old_ids,
                            "ACTIVE"
                        )
                    except Exception:
                        logger.exception(
                            "Could not restore old chunk status"
                        )

                    # Remove partially indexed new version.
                    try:
                        self.delete_ids(added_ids)
                    except Exception:
                        logger.exception(
                            "Staging chunk cleanup pending"
                        )

                # If manifest was committed, new version is
                # authoritative. Do not roll it back just
                # because old-version cleanup failed.
                raise
