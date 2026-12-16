import os
from dotenv import load_dotenv

load_dotenv()


class Settings:

    OLLAMA_BASE_URL = os.getenv(
        "OLLAMA_BASE_URL",
        "http://localhost:11434"
    )

    LLM_MODEL = os.getenv(
        "LLM_MODEL",
        "gemma3:4b"
    )

    EMBEDDING_MODEL = os.getenv(
        "EMBEDDING_MODEL",
        "nomic-embed-text"
    )

    DOCUMENT_ROOT = os.getenv(
        "DOCUMENT_ROOT",
        "./data/incoming"
    )

    CHROMA_PATH = os.getenv(
        "CHROMA_PATH",
        "./data/chroma_db"
    )

    CHROMA_COLLECTION = os.getenv(
        "CHROMA_COLLECTION",
        "enterprise_knowledge"
    )

    REGISTRY_DB = os.getenv(
        "REGISTRY_DB",
        "./data/ingestion_registry.db"
    )

    MAX_FILE_SIZE_MB = 100

    BATCH_SIZE = 64

    # Increment this whenever loader/chunking behaviour
    # changes in a way that requires reindexing.
    PIPELINE_VERSION = "1.0"

    CHUNK_SIZE = 1000
    CHUNK_OVERLAP = 150