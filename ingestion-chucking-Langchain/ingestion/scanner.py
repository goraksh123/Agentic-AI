"""

11. Detect new, changed and deleted files automatically
Now create the directory scanner.

This scanner should:
1. Discover supported files.
2. Calculate their source IDs.
3. Call ingest_file().
4. Compare the discovered files against the registry.
5. Delete indexed documents whose source files have genuinely disappeared.


This handles deleted files and renamed files as follows:
File operation	Pipeline behaviour
New file added	Insert new chunks
Existing file unchanged	Skip embedding and indexing
Existing file modified	Reindex and replace old chunks
File renamed	Index new path, retire old path
File deleted	Remove its chunks
Unsupported extension	Ignore
Empty file	Report failure
Corrupt file	Report failure, preserve previous index
File too large	Reject according to configured limit

A rename is treated as a new source plus a missing old source because the source ID is derived from its relative path. If you need to preserve document identity across renames, use an upstream immutable document ID instead.

Important: Do not run the deletion sweep after a partial or failed directory scan. Otherwise, a temporary filesystem or permission problem could be mistaken for mass document deletion.



"""




import logging
import os

from pathlib import Path

from config.settings import Settings
from ingestion.pipeline import IngestionPipeline
from ingestion.registry import IngestionRegistry


logger = logging.getLogger(__name__)


class DirectoryScanner:


    TEMP_SUFFIXES = {
        ".tmp", ".temp", ".part", ".swp"
    }

    def __init__(
        self,
        pipeline: IngestionPipeline,
        registry: IngestionRegistry
    ):

        self.pipeline = pipeline
        self.registry = registry

        self.root = Path(
            Settings.DOCUMENT_ROOT
        ).resolve()

    def discover_files(self):

        files = []

        def on_walk_error(error):
            raise error

        for root, directories, filenames in os.walk(
            self.root,
            onerror=on_walk_error,
            followlinks=False
        ):

            # Ignore hidden and temporary directories.
            directories[:] = [
                directory
                for directory in directories
                if not directory.startswith(".")
            ]

            for filename in filenames:

                if filename.startswith("~$"):
                    continue

                path = Path(root) / filename

                if path.is_symlink():
                    continue

                if path.suffix.lower() in (
                    self.TEMP_SUFFIXES
                ):
                    continue

                if path.suffix.lower() not in (
                    self.pipeline.loader.SUPPORTED_EXTENSIONS
                ):
                    continue

                files.append(path)

        return files

    def sync(self):

        logger.info("Starting directory sync")

        # First complete discovery successfully.
        # Do not perform deletion reconciliation if
        # directory enumeration fails.
        files = self.discover_files()

        discovered_source_ids = set()

        results = {
            "indexed": 0,
            "unchanged": 0,
            "failed": 0,
            "deleted": 0
        }

        # Process files.
        for path in files:

            source_id = self.pipeline.get_source_id(
                path
            )

            discovered_source_ids.add(source_id)

            try:

                status = self.pipeline.ingest_file(
                    path
                )

                if status == "INDEXED":
                    results["indexed"] += 1

                elif status == "UNCHANGED":
                    results["unchanged"] += 1

            except Exception:

                results["failed"] += 1

                logger.exception(
                    "Could not index file: %s",
                    path
                )

        # Remove files no longer present.
        # A file that failed ingestion is still in
        # discovered_source_ids, so its old index is retained.

        for source_id, source_path in (
            self.registry.all_active()
        ):

            if source_id not in discovered_source_ids:

                try:

                    self.pipeline.delete_source(
                        source_id
                    )

                    results["deleted"] += 1

                except Exception:

                    logger.exception(
                        "Could not delete missing source: %s",
                        source_path
                    )

        logger.info(
            "Directory sync complete: %s",
            results
        )

        return results
