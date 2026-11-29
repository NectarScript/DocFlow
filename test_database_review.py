
import json

from database import (
    update_review,
    get_document,
    get_review_history
)


# ---------------- STEP 1: LOAD REVIEWED INVOICE ----------------

with open("reviewed_invoice.json", "r", encoding="utf-8") as file:
    reviewed_invoice = json.load(file)

with open("validated_invoice.json", "r", encoding="utf-8") as file:
    original_invoice = json.load(file)


# ---------------- STEP 2: SET DOCUMENT DETAILS ----------------

document_id = 1

issues = [
    "Payment status requires human confirmation.",
    "Currency code is unknown.",
    "Due date mismatch."
]


# ---------------- STEP 3: SAVE HUMAN REVIEW ----------------

update_review(
    document_id=document_id,
    reviewed_data=reviewed_invoice,
    validation_issues=issues
)

print("\nHUMAN REVIEW SAVED SUCCESSFULLY")


# ---------------- STEP 4: RETRIEVE DOCUMENT ----------------

document = get_document(document_id)

print("\n========== DOCUMENT DETAILS ==========")

print("Document ID:", document["document_id"])
print("Invoice Number:", document["invoice_number"])
print("Status:", document["status"])

print(
    "Original AI data exists:",
    document["original_data"] is not None
)

print(
    "Human-reviewed data exists:",
    document["reviewed_data"] is not None
)

print("Validation issues:", document["validation_issues"])


# ---------------- STEP 5: VERIFY DATA PRESERVATION ----------------

print("\n========== DATA INTEGRITY TEST ==========")

assert document is not None, "Document not found."

assert document["original_data"] is not None, \
    "Original AI extraction is missing."

assert document["reviewed_data"] is not None, \
    "Human-reviewed data is missing."

assert document["original_data"] == original_invoice, \
    "Original AI extraction was modified."

assert document["reviewed_data"] == reviewed_invoice, \
    "Human-reviewed data was not saved correctly."

print("PASS: Original AI extraction is preserved.")
print("PASS: Human-reviewed data is stored separately.")


# ---------------- STEP 6: VERIFY REVIEW HISTORY ----------------

history = get_review_history(document_id)

print("\n========== REVIEW HISTORY ==========")

for entry in history:
    print("Action:", entry["action"])
    print("Details:", entry["details"])
    print("Created At:", entry["created_at"])
    print("-----------------------------")

assert len(history) > 0, "Review history was not recorded."

assert any(
    entry["action"] == "review_updated"
    for entry in history
), "Review update event is missing."

print("PASS: Review history recorded.")


# ---------------- FINAL RESULT ----------------

print("\n========================================")
print("DOCFLOW DATABASE REVIEW TEST")
print("========================================")
print("ALL TESTS PASSED SUCCESSFULLY")
print("Original extraction: PRESERVED")
print("Reviewed extraction: SAVED")
print("Review history: RECORDED")
print("========================================")
