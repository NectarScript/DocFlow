
from database import (
    initialize_database,
    add_document,
    get_document,
    get_all_documents,
    get_review_history
)

import json
from pathlib import Path


# 1. Initialize database
initialize_database()

# 2. Load our existing invoice
with open("validated_invoice.json", "r", encoding="utf-8") as file:
    invoice = json.load(file)

# 3. Insert invoice into database
document_id = add_document(
    file_name="test_invoice.pdf",
    invoice_number=invoice.get("invoice_number"),
    original_data=invoice,
    status="review_required",
    validation_issues=[
        "Payment status requires human confirmation.",
        "Currency code is unknown.",
        "Due date mismatch."
    ]
)

print("\nDOCUMENT INSERTED")
print("Document ID:", document_id)

# 4. Retrieve invoice
saved_document = get_document(document_id)

print("\nRETRIEVED DOCUMENT")
print("Invoice:", saved_document["invoice_number"])
print("Status:", saved_document["status"])
print("File:", saved_document["file_name"])

# 5. Retrieve all documents
print("\nALL DOCUMENTS")
print(get_all_documents())

# 6. Check review history
print("\nREVIEW HISTORY")
print(get_review_history(document_id))
