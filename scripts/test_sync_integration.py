"""Bootstrap one approved document in SQLite, sync to Salesforce.

Standalone proof that salesforce_sync.sync_document works end-to-end.
Does not touch existing documents (INV-3337 preserved).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import current_timestamp, get_connection, initialize_database  # noqa: E402
from salesforce_sync import sync_document  # noqa: E402

TEST_INVOICE_NUMBER = "DOCFLOW-SYNC-TEST-INV-A"

reviewed_data = {
    "invoice_number": TEST_INVOICE_NUMBER,
    "order_number": "PO-9001",
    "invoice_date": "2026-11-28",
    "due_date": "2026-12-28",
    "supplier": {
        "name": "Acme Corp",
        "email": "billing@acme.example",
        "address": "1 Industrial Road, Pune",
    },
    "customer": {
        "name": "Globex Ltd",
        "email": "ap@globex.example",
        "address": "5 MG Road, Mumbai",
    },
    "line_items": [
        {
            "item_name": "Router R1",
            "description": "Gigabit router, 8-port",
            "quantity": 2,
            "unit_price": 150.00,
            "subtotal": 300.00,
        },
        {
            "item_name": "Cable Cat6",
            "description": "10m shielded",
            "quantity": 10,
            "unit_price": 5.00,
            "subtotal": 50.00,
        },
    ],
    "subtotal": 350.00,
    "tax": 63.00,
    "total": 413.00,
    "total_due": 413.00,
    "currency_symbol": "INR",
    "currency_code": "INR",
    "payment_status": "unpaid",
    "payment_terms": "Net 30",
}

initialize_database()
now = current_timestamp()

with get_connection() as connection:
    row = connection.execute(
        "SELECT document_id FROM documents WHERE invoice_number = ?",
        (TEST_INVOICE_NUMBER,),
    ).fetchone()

    if row is None:
        cursor = connection.execute(
            """
            INSERT INTO documents (
                file_name, invoice_number, source_hash, status,
                reviewed_data, validation_issues, created_at, updated_at, approved_at
            )
            VALUES (?, ?, ?, 'approved', ?, '[]', ?, ?, ?)
            """,
            (
                f"{TEST_INVOICE_NUMBER}.pdf",
                TEST_INVOICE_NUMBER,
                f"sync-test-hash-{TEST_INVOICE_NUMBER}",
                json.dumps(reviewed_data),
                now, now, now,
            ),
        )
        document_id = cursor.lastrowid
        print(f"Inserted test document id={document_id} status=approved")
    else:
        document_id = row["document_id"]
        connection.execute(
            """
            UPDATE documents
            SET status = 'approved',
                reviewed_data = ?,
                updated_at = ?,
                approved_at = COALESCE(approved_at, ?),
                synced_at = NULL
            WHERE document_id = ?
            """,
            (json.dumps(reviewed_data), now, now, document_id),
        )
        print(f"Reset existing test document id={document_id} to approved")

print(f"\nSyncing document {document_id} to Salesforce...")
ids = sync_document(document_id)
print("\nSalesforce record Ids:")
print(json.dumps(ids, indent=2))

with get_connection() as connection:
    row = connection.execute(
        "SELECT status, synced_at FROM documents WHERE document_id = ?",
        (document_id,),
    ).fetchone()
    history = connection.execute(
        """
        SELECT action, details
        FROM review_history
        WHERE document_id = ?
        ORDER BY history_id DESC LIMIT 3
        """,
        (document_id,),
    ).fetchall()

print(f"\nDB after sync: status={row['status']} synced_at={row['synced_at']}")
print("Recent history:")
for h in history:
    print(f"  - {h['action']}: {h['details']}")
