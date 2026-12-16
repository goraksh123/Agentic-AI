
import sqlite3
import json

from pathlib import Path


class IngestionRegistry:

    def __init__(self, database_path):

        self.database_path = str(database_path)

        self.initialise()

    def connect(self):

        connection = sqlite3.connect(
            self.database_path,
            timeout=30
        )

        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")

        return connection

    def initialise(self):

        with self.connect() as connection:

            connection.execute("""
                CREATE TABLE IF NOT EXISTS documents (

                    source_id TEXT PRIMARY KEY,

                    source_path TEXT NOT NULL,

                    file_hash TEXT NOT NULL,

                    pipeline_version TEXT NOT NULL,

                    chunk_ids TEXT NOT NULL,

                    status TEXT NOT NULL,

                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP

                )
            """)

    def get(self, source_id):

        with self.connect() as connection:

            row = connection.execute("""
                SELECT
                    source_id,
                    source_path,
                    file_hash,
                    pipeline_version,
                    chunk_ids,
                    status
                FROM documents
                WHERE source_id = ?
            """, (source_id,)).fetchone()

        if not row:
            return None

        return {
            "source_id": row[0],
            "source_path": row[1],
            "file_hash": row[2],
            "pipeline_version": row[3],
            "chunk_ids": json.loads(row[4]),
            "status": row[5]
        }

    def upsert(self, record):

        with self.connect() as connection:

            connection.execute("""
                INSERT INTO documents (
                    source_id,
                    source_path,
                    file_hash,
                    pipeline_version,
                    chunk_ids,
                    status,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)

                ON CONFLICT(source_id)
                DO UPDATE SET

                    source_path = excluded.source_path,
                    file_hash = excluded.file_hash,
                    pipeline_version = excluded.pipeline_version,
                    chunk_ids = excluded.chunk_ids,
                    status = excluded.status,
                    updated_at = CURRENT_TIMESTAMP

            """, (
                record["source_id"],
                record["source_path"],
                record["file_hash"],
                record["pipeline_version"],
                json.dumps(record["chunk_ids"]),
                record["status"]
            ))

    def all_active(self):

        with self.connect() as connection:

            rows = connection.execute("""
                SELECT source_id, source_path
                FROM documents
                WHERE status = 'ACTIVE'
            """).fetchall()

        return rows

    def mark_deleted(self, source_id):

        with self.connect() as connection:

            connection.execute("""
                UPDATE documents
                SET status = 'DELETED',
                    updated_at = CURRENT_TIMESTAMP
                WHERE source_id = ?
            """, (source_id,))
