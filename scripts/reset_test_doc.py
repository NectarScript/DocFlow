"""Reset the sync test document to 'approved' so the UI Sync button can be tested."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import current_timestamp, get_connection  # noqa: E402

TEST_INVOICE_NUMBER = "DOCFLOW-SYNC-TEST-INV-A"

with get_connection() as connection:
    row = connection.execute(
        "SELECT document_id, status FROM documents WHERE invoice_number = ?",
        (TEST_INVOICE_NUMBER,),
    ).fetchone()

    if row is None:
        sys.exit(
            f"Test document '{TEST_INVOICE_NUMBER}' not found. "
            "Run scripts/test_sync_integration.py first."
        )

    connection.execute(
        """
        UPDATE documents
        SET status = 'approved', synced_at = NULL, updated_at = ?
        WHERE document_id = ?
        """,
        (current_timestamp(), row["document_id"]),
    )

    print(f"Reset document_id={row['document_id']} from '{row['status']}' to 'approved'")
