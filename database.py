
import sqlite3
import json
import hashlib

from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "docflow.db"

ALLOWED_STATUSES = {
    "uploaded",
    "extracted",
    "validation_failed",
    "review_required",
    "pending_approval",
    "approved",
    "rejected",
    "synced",
    "sync_failed"
}

# Explicitly allowed status transitions.
VALID_TRANSITIONS = {
    "uploaded": {
        "extracted",
        "validation_failed",
        "review_required"
    },
    "extracted": {
        "validation_failed",
        "review_required",
        "pending_approval"
    },
    "validation_failed": {
        "extracted",
        "review_required",
        "pending_approval"
    },
    "review_required": {
        "rejected"
    },
    "pending_approval": {
        "approved",
        "rejected"
    },
    "approved": {
        "synced",
        "sync_failed"
    },
    "sync_failed": {
        "synced"
    },
    "rejected": set(),
    "synced": set()
}


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def calculate_source_hash(data):
    """
    Generate a stable SHA-256 hash from extracted document data.
    Identical JSON data produces the same hash.
    """

    canonical_data = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str
    )

    return hashlib.sha256(
        canonical_data.encode("utf-8")
    ).hexdigest()


# =====================================================
# DATABASE CONNECTION
# =====================================================

@contextmanager
def get_connection():

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# =====================================================
# DOCUMENT TABLE CREATION
# =====================================================

def create_documents_table(connection, table_name="documents"):

    if table_name not in {"documents", "documents_new"}:
        raise ValueError("Invalid table name.")

    connection.execute(f"""
        CREATE TABLE {table_name} (

            document_id INTEGER PRIMARY KEY AUTOINCREMENT,

            invoice_number TEXT,

            file_name TEXT NOT NULL,

            source_hash TEXT UNIQUE,

            status TEXT NOT NULL DEFAULT 'uploaded'
                CHECK (
                    status IN (
                        'uploaded',
                        'extracted',
                        'validation_failed',
                        'review_required',
                        'pending_approval',
                        'approved',
                        'rejected',
                        'synced',
                        'sync_failed'
                    )
                ),

            original_data TEXT,

            reviewed_data TEXT,

            validation_issues TEXT,

            created_at TEXT NOT NULL,

            updated_at TEXT NOT NULL,

            approved_at TEXT,

            synced_at TEXT
        )
    """)


# =====================================================
# DATABASE MIGRATION
# =====================================================

def migrate_documents_table(connection):

    table_info = connection.execute("""
        SELECT sql
        FROM sqlite_master
        WHERE type = 'table'
        AND name = 'documents'
    """).fetchone()

    if table_info is None:
        return

    schema = table_info["sql"] or ""

    if "pending_approval" not in schema:

        print("Migrating documents status constraint...")

        connection.execute("PRAGMA foreign_keys = OFF")

        try:
            connection.execute("BEGIN IMMEDIATE")

            create_documents_table(connection, "documents_new")

            connection.execute("""
                INSERT INTO documents_new (
                    document_id,
                    invoice_number,
                    file_name,
                    status,
                    original_data,
                    reviewed_data,
                    validation_issues,
                    created_at,
                    updated_at,
                    approved_at,
                    synced_at
                )
                SELECT
                    document_id,
                    invoice_number,
                    file_name,
                    status,
                    original_data,
                    reviewed_data,
                    validation_issues,
                    created_at,
                    updated_at,
                    approved_at,
                    synced_at
                FROM documents
            """)

            connection.execute("DROP TABLE documents")

            connection.execute("""
                ALTER TABLE documents_new
                RENAME TO documents
            """)

            connection.commit()

            print("Status migration completed.")

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.execute("PRAGMA foreign_keys = ON")

    else:
        print("Database status schema is up to date.")


def migrate_source_hash(connection):

    columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(documents)"
        ).fetchall()
    }

    if "source_hash" not in columns:

        print("Adding source_hash column...")

        connection.execute("""
            ALTER TABLE documents
            ADD COLUMN source_hash TEXT
        """)

    # Backfill hashes for existing records.
    rows = connection.execute("""
        SELECT document_id, original_data
        FROM documents
        WHERE source_hash IS NULL
        AND original_data IS NOT NULL
    """).fetchall()

    for row in rows:

        try:
            original_data = json.loads(row["original_data"])
            source_hash = calculate_source_hash(original_data)

            # Avoid collisions if identical records already exist.
            existing = connection.execute("""
                SELECT document_id
                FROM documents
                WHERE source_hash = ?
            """, (source_hash,)).fetchone()

            if existing is None:
                connection.execute("""
                    UPDATE documents
                    SET source_hash = ?
                    WHERE document_id = ?
                """, (source_hash, row["document_id"]))

        except (json.JSONDecodeError, TypeError):
            print(
                f"Could not calculate source hash for document "
                f"{row['document_id']}."
            )

    connection.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        idx_documents_source_hash
        ON documents(source_hash)
        WHERE source_hash IS NOT NULL
    """)


# =====================================================
# DATABASE INITIALIZATION
# =====================================================

def initialize_database():

    DATABASE_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    try:
        existing_table = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name = 'documents'
        """).fetchone()

        if existing_table is None:

            create_documents_table(connection)
            connection.commit()

        else:

            migrate_documents_table(connection)

        migrate_source_hash(connection)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS review_history (

                history_id INTEGER PRIMARY KEY AUTOINCREMENT,

                document_id INTEGER NOT NULL,

                action TEXT NOT NULL,

                details TEXT,

                created_at TEXT NOT NULL,

                FOREIGN KEY (document_id)
                    REFERENCES documents(document_id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# =====================================================
# JSON DESERIALIZATION
# =====================================================

def deserialize_document(row):

    if row is None:
        return None

    document = dict(row)

    for field in [
        "original_data",
        "reviewed_data",
        "validation_issues"
    ]:

        if document.get(field) is not None:
            document[field] = json.loads(document[field])

    return document


# =====================================================
# ADD DOCUMENT
# =====================================================

def add_document(
    file_name,
    invoice_number=None,
    original_data=None,
    status="uploaded",
    validation_issues=None,
    source_hash=None
):

    if status not in ALLOWED_STATUSES:
        raise ValueError("Invalid document status.")

    if not file_name:
        raise ValueError("File name is required.")

    if source_hash is None and original_data is not None:
        source_hash = calculate_source_hash(original_data)

    now = current_timestamp()

    with get_connection() as connection:

        # Do not insert the same document twice.
        if source_hash:

            existing = connection.execute("""
                SELECT document_id
                FROM documents
                WHERE source_hash = ?
            """, (source_hash,)).fetchone()

            if existing:
                return existing["document_id"]

        cursor = connection.execute("""
            INSERT INTO documents (
                file_name,
                invoice_number,
                source_hash,
                status,
                original_data,
                validation_issues,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            file_name,
            invoice_number,
            source_hash,
            status,
            json.dumps(original_data)
            if original_data is not None else None,
            json.dumps(validation_issues or []),
            now,
            now
        ))

        document_id = cursor.lastrowid

        connection.execute("""
            INSERT INTO review_history (
                document_id,
                action,
                details,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            document_id,
            "document_created",
            json.dumps({"file_name": file_name}),
            now
        ))

        return document_id


# =====================================================
# GET SINGLE DOCUMENT
# =====================================================

def get_document(document_id):

    with get_connection() as connection:

        row = connection.execute("""
            SELECT *
            FROM documents
            WHERE document_id = ?
        """, (document_id,)).fetchone()

        return deserialize_document(row)


def get_document_by_source_hash(source_hash):

    with get_connection() as connection:

        row = connection.execute("""
            SELECT *
            FROM documents
            WHERE source_hash = ?
        """, (source_hash,)).fetchone()

        return deserialize_document(row)


# =====================================================
# GET ALL DOCUMENTS
# =====================================================

def get_all_documents():

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT *
            FROM documents
            ORDER BY created_at DESC
        """).fetchall()

        return [
            deserialize_document(row)
            for row in rows
        ]


# =====================================================
# UPDATE HUMAN REVIEW
# =====================================================

def update_review(
    document_id,
    reviewed_data,
    validation_issues
):

    if not isinstance(reviewed_data, dict):
        raise ValueError("Reviewed data must be a dictionary.")

    if not isinstance(validation_issues, list):
        raise ValueError("Validation issues must be a list.")

    if not all(isinstance(issue, str) for issue in validation_issues):
        raise ValueError("Every validation issue must be a string.")

    now = current_timestamp()

    status = (
        "review_required"
        if validation_issues
        else "pending_approval"
    )

    with get_connection() as connection:

        document = connection.execute("""
            SELECT status
            FROM documents
            WHERE document_id = ?
        """, (document_id,)).fetchone()

        if document is None:
            raise ValueError(f"Document {document_id} not found.")

        if document["status"] not in {
            "uploaded",
            "extracted",
            "validation_failed",
            "review_required",
            "pending_approval"
        }:
            raise ValueError(
                "This document can no longer be edited "
                "because it is already finalized."
            )

        connection.execute("""
            UPDATE documents
            SET
                invoice_number = ?,
                reviewed_data = ?,
                validation_issues = ?,
                status = ?,
                updated_at = ?
            WHERE document_id = ?
        """, (
            reviewed_data.get("invoice_number"),
            json.dumps(reviewed_data),
            json.dumps(validation_issues),
            status,
            now,
            document_id
        ))

        connection.execute("""
            INSERT INTO review_history (
                document_id,
                action,
                details,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            document_id,
            "review_updated",
            json.dumps({
                "issue_count": len(validation_issues),
                "status": status
            }),
            now
        ))

        return status


# =====================================================
# APPROVE / REJECT / SYNC STATUS
# =====================================================

def update_document_status(
    document_id,
    new_status,
    details=None
):

    if new_status not in ALLOWED_STATUSES:
        raise ValueError("Invalid document status.")

    now = current_timestamp()

    with get_connection() as connection:

        document = connection.execute("""
            SELECT status, validation_issues
            FROM documents
            WHERE document_id = ?
        """, (document_id,)).fetchone()

        if document is None:
            raise ValueError(f"Document {document_id} not found.")

        current_status = document["status"]

        if new_status not in VALID_TRANSITIONS.get(current_status, set()):
            raise ValueError(
                f"Invalid status transition: "
                f"{current_status} -> {new_status}."
            )

        issues = json.loads(
            document["validation_issues"] or "[]"
        )

        if new_status == "approved" and issues:
            raise ValueError(
                "Cannot approve documents with unresolved issues."
            )

        if new_status == "synced" and current_status not in {
            "approved",
            "sync_failed"
        }:
            raise ValueError(
                "Only approved documents can be synchronized."
            )

        connection.execute("""
            UPDATE documents
            SET
                status = ?,
                updated_at = ?,
                approved_at = CASE
                    WHEN ? = 'approved' THEN ?
                    ELSE approved_at
                END,
                synced_at = CASE
                    WHEN ? = 'synced' THEN ?
                    ELSE synced_at
                END
            WHERE document_id = ?
        """, (
            new_status,
            now,
            new_status,
            now,
            new_status,
            now,
            document_id
        ))

        connection.execute("""
            INSERT INTO review_history (
                document_id,
                action,
                details,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            document_id,
            new_status,
            json.dumps(details or {}),
            now
        ))

        return new_status


# =====================================================
# REVIEW HISTORY
# =====================================================

def get_review_history(document_id):

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT *
            FROM review_history
            WHERE document_id = ?
            ORDER BY created_at ASC, history_id ASC
        """, (document_id,)).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# =====================================================
# MAIN
# =====================================================

if __name__ == "__main__":

    initialize_database()

    print("\n================================")
    print("DOCFLOW DATABASE INITIALIZED")
    print("================================")
    print(f"Database: {DATABASE_PATH}")
    print("Schema: Ready")
    print("================================")
