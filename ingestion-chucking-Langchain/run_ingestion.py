import logging

from config.settings import Settings

from ingestion.registry import IngestionRegistry
from ingestion.pipeline import IngestionPipeline
from ingestion.scanner import DirectoryScanner

from vectorstore.chroma_store import create_vector_store


logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s | %(levelname)s | "
        "%(name)s | %(message)s"
    )
)


def main():

    vector_store, raw_collection, embeddings = (
        create_vector_store()
    )

    registry = IngestionRegistry(
        Settings.REGISTRY_DB
    )

    pipeline = IngestionPipeline(
        vector_store=vector_store,
        raw_collection=raw_collection,
        registry=registry,
        embeddings=embeddings,

        # These values must come from trusted
        # document-source configuration.
        trusted_metadata={
            "tenant_id": "bank-01",
            "classification": "INTERNAL"
        }
    )

    scanner = DirectoryScanner(
        pipeline=pipeline,
        registry=registry
    )

    result = scanner.sync()

    print("\nINGESTION SUMMARY")
    print("-----------------")

    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()