import chromadb

from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

from config.settings import Settings


def create_vector_store():

    embeddings = OllamaEmbeddings(
        model=Settings.EMBEDDING_MODEL,
        base_url=Settings.OLLAMA_BASE_URL
        
    )

    client = chromadb.PersistentClient(
        path=Settings.CHROMA_PATH
    )

    vector_store = Chroma(
        client=client,
        collection_name=Settings.CHROMA_COLLECTION,
        persist_directory=Settings.CHROMA_PATH,
        embedding_function=embeddings
    )

    # Keep the raw collection handle for lifecycle operations:
    # changing staging/active metadata and cleaning up retired IDs.
    raw_collection = client.get_collection(
        Settings.CHROMA_COLLECTION
    )

    return vector_store, raw_collection, embeddings