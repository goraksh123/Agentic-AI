import logging
import os

from config.settings import Settings

from ingestion.registry import IngestionRegistry
from ingestion.checkpoint import CheckpointStore
from ingestion.pipeline import IngestionPipeline
from ingestion.scanner import MultiSourceScanner

from ingestion.connectors.google_drive import GoogleDriveConnector
from ingestion.connectors.s3_connector import S3Connector
from ingestion.connectors.confluence_connector import (
    ConfluenceConnector
)

from vectorstore.chroma_store import create_vector_store


logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s | %(levelname)s | "
        "%(name)s | %(message)s"
    )
)


def main():

    # 1. Vector database
    vector_store, raw_collection, embeddings = (
        create_vector_store()
    )

    # 2. Registry and checkpoints
    registry = IngestionRegistry(
        Settings.REGISTRY_DB
    )

    checkpoints = CheckpointStore(
        registry
    )

    # 3. Existing ingestion pipeline
    pipeline = IngestionPipeline(
        vector_store=vector_store,
        raw_collection=raw_collection,
        registry=registry,
        embeddings=embeddings
    )

    # 4. Common scanner
    scanner = MultiSourceScanner(
        pipeline=pipeline,
        registry=registry,
        staging_dir=os.getenv(
            "INGESTION_STAGING_DIR",
            "./data/staging"
        )
    )

    # 5. Google Drive
    drive = GoogleDriveConnector(
        credentials_file=os.getenv(
            "GOOGLE_APPLICATION_CREDENTIALS"
        ),
        folder_id=os.getenv(
            "GOOGLE_DRIVE_FOLDER_ID"
        ),
        staging_dir="./data/staging/drive"
    )

    # 6. Amazon S3
    s3 = S3Connector(
        bucket=os.getenv("S3_BUCKET"),
        prefix=os.getenv("S3_PREFIX", ""),
        staging_dir="./data/staging/s3",
        region=os.getenv("AWS_REGION")
    )

    # 7. Confluence
    confluence = ConfluenceConnector(
        base_url=os.getenv(
            "CONFLUENCE_BASE_URL"
        ),
        email=os.getenv(
            "CONFLUENCE_EMAIL"
        ),
        api_token=os.getenv(
            "CONFLUENCE_API_TOKEN"
        ),
        space_id=os.getenv(
            "CONFLUENCE_SPACE_ID"
        ),
        staging_dir="./data/staging/confluence"
    )

    # 8. Synchronise Google Drive
    drive_result = scanner.sync_google_drive(
        connector=drive,
        checkpoint_store=checkpoints,
        connector_id="google-drive-main"
    )

    # 9. Synchronise S3 snapshot
    s3_result = scanner.sync_snapshot(
        connector=s3,
        scope_prefix=(
            f"s3:{s3.bucket}:{s3.prefix}"
        ),
        reconcile_deletes=True
    )

    # 10. Synchronise Confluence
    confluence_result = scanner.sync_snapshot(
        connector=confluence,
        scope_prefix=(
            f"confluence:{confluence.space_id}:"
        ),
        # Avoid inferring deletions from absence
        # until authoritative deletion handling exists.
        reconcile_deletes=False
    )

    print("\nINGESTION RESULTS")

    print("Google Drive:", drive_result)
    print("Amazon S3:", s3_result)
    print("Confluence:", confluence_result)


if __name__ == "__main__":
    main()