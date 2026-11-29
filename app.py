
import json
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from models import Invoice

from database import (
    initialize_database,
    calculate_source_hash,
    get_document,
    get_document_by_source_hash,
    get_all_documents,
    add_document,
    update_review,
    update_document_status,
    get_review_history,
)
from salesforce_sync import sync_document


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

INPUT_FILE = BASE_DIR / "validated_invoice.json"
ORIGINAL_REPORT = BASE_DIR / "review_report.json"


st.set_page_config(
    page_title="DocFlow | Human Review",
    page_icon="📄",
    layout="wide"
)


# =====================================================
# DATABASE INITIALIZATION
# =====================================================

try:
    initialize_database()
except Exception as error:
    st.error(f"Database initialization failed: {error}")
    st.stop()


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def load_json(path):

    if not path.exists():
        return None

    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def safe_string(value):
    return "" if value is None else str(value)


def safe_decimal(value):

    if value is None or str(value).strip() == "":
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"Invalid numeric value: {value}")


def clean_line_items(dataframe):

    items = []

    for _, row in dataframe.iterrows():

        item = {}

        for field in ["item_name", "description"]:

            value = row.get(field)

            item[field] = (
                None
                if pd.isna(value)
                else str(value).strip() or None
            )

        for field in [
            "quantity",
            "unit_price",
            "discount",
            "subtotal"
        ]:

            value = row.get(field)

            if pd.isna(value) or value == "":
                item[field] = None
            else:
                item[field] = value

        if any(value is not None for value in item.values()):
            items.append(item)

    return items


# =====================================================
# BUSINESS VALIDATION
# =====================================================

def validate_business_rules(invoice):

    issues = []

    if not invoice.invoice_number:
        issues.append("Invoice number is missing.")

    if invoice.payment_status == "unknown":
        issues.append(
            "Payment status requires human confirmation."
        )

    if not invoice.currency_code:
        issues.append(
            "Currency code is unknown. Human confirmation required."
        )

    if invoice.invoice_date and invoice.due_date:

        if invoice.due_date < invoice.invoice_date:
            issues.append(
                "Due date is earlier than invoice date."
            )

    # Validate payment terms against due date.
    if invoice.payment_terms and invoice.invoice_date and invoice.due_date:

        match = re.search(
            r"(\d+)\s+days?\s+from\s+date\s+of\s+invoice",
            invoice.payment_terms.lower()
        )

        if match:

            days = int(match.group(1))

            expected_date = (
                invoice.invoice_date + timedelta(days=days)
            )

            if expected_date != invoice.due_date:

                issues.append(
                    f"Due date mismatch: payment terms suggest "
                    f"{expected_date.isoformat()}, but document shows "
                    f"{invoice.due_date.isoformat()}."
                )

    # Validate line-item subtotals.
    line_subtotals = [
        item.subtotal
        for item in invoice.line_items
        if item.subtotal is not None
    ]

    if invoice.subtotal is not None and line_subtotals:

        calculated = sum(
            line_subtotals,
            Decimal("0")
        )

        if abs(calculated - invoice.subtotal) > Decimal("0.01"):

            issues.append(
                f"Line item subtotal mismatch: calculated {calculated}, "
                f"invoice subtotal is {invoice.subtotal}."
            )

    # Validate subtotal + tax.
    if (
        invoice.subtotal is not None
        and invoice.tax is not None
        and invoice.total is not None
    ):

        calculated_total = invoice.subtotal + invoice.tax

        if abs(calculated_total - invoice.total) > Decimal("0.01"):

            issues.append(
                f"Total mismatch: subtotal + tax = {calculated_total}, "
                f"but invoice total is {invoice.total}."
            )

    return list(dict.fromkeys(issues))


# =====================================================
# REGISTER OR LOAD DOCUMENT
# =====================================================

def get_or_create_document(original_data):

    source_hash = calculate_source_hash(original_data)

    existing = get_document_by_source_hash(source_hash)

    if existing:
        return existing

    invoice = Invoice.model_validate(original_data)

    issues = validate_business_rules(invoice)

    initial_status = (
        "review_required"
        if issues
        else "pending_approval"
    )

    document_id = add_document(
        file_name=INPUT_FILE.name,
        invoice_number=invoice.invoice_number,
        original_data=original_data,
        status=initial_status,
        validation_issues=issues,
        source_hash=source_hash
    )

    return get_document(document_id)


# =====================================================
# LOAD ORIGINAL EXTRACTION
# =====================================================

st.title("📄 DocFlow")
st.caption("AI-powered document extraction and human review")

# Sidebar document picker: lists every document in SQLite.
# Falls back to validated_invoice.json when the database is empty.
all_documents = get_all_documents()

st.sidebar.header("Documents")

if all_documents:

    def _label(doc):
        invoice_label = doc["invoice_number"] or doc["file_name"]
        return f"#{doc['document_id']} {invoice_label} [{doc['status']}]"

    document_labels = [_label(doc) for doc in all_documents]
    label_to_id = {
        _label(doc): doc["document_id"] for doc in all_documents
    }

    selected_label = st.sidebar.selectbox(
        "Select document", document_labels, index=0
    )
    document = get_document(label_to_id[selected_label])
    original_report = None

else:

    if not INPUT_FILE.exists():

        st.error("No documents in database and validated_invoice.json not found.")

        st.info(
            "Run extract_invoice.py to generate an extraction, "
            "or run scripts/test_sync_integration.py to seed a test document."
        )

        st.stop()

    try:

        original_data = load_json(INPUT_FILE)
        original_report = load_json(ORIGINAL_REPORT)

        if not isinstance(original_data, dict):
            raise ValueError("Invalid invoice JSON structure.")

        document = get_or_create_document(original_data)

    except Exception as error:

        st.error(f"Could not load invoice: {error}")
        st.stop()


document_id = document["document_id"]
current_status = document["status"]


# =====================================================
# DOCUMENT HEADER
# =====================================================

st.divider()

col1, col2, col3 = st.columns(3)

with col1:
    st.metric("Document ID", document_id)

with col2:
    st.metric(
        "Invoice Number",
        document["invoice_number"] or "Missing"
    )

with col3:
    st.metric(
        "Current Status",
        current_status.replace("_", " ").upper()
    )


# =====================================================
# ORIGINAL EXTRACTION
# =====================================================

with st.expander("View original AI extraction"):

    st.json(document["original_data"] or {})


if original_report:

    with st.expander("View original business validation report"):
        st.json(original_report)


# =====================================================
# LOAD DATA FOR REVIEW
# =====================================================

invoice_data = (
    document["reviewed_data"]
    or document["original_data"]
)

if not invoice_data:

    st.error("No invoice data is available for review.")
    st.stop()


# =====================================================
# REVIEW HISTORY
# =====================================================

with st.expander("Document review history"):

    history = get_review_history(document_id)

    if not history:

        st.info("No history available.")

    else:

        for entry in history:

            st.write(
                f"**{entry['action'].replace('_', ' ').title()}**"
            )

            st.caption(entry["created_at"])

            if entry["details"]:

                try:
                    st.json(json.loads(entry["details"]))
                except (json.JSONDecodeError, TypeError):
                    st.write(entry["details"])

            st.divider()


# =====================================================
# TERMINAL STATUS HANDLING
# =====================================================

if current_status in {"approved", "rejected", "synced", "sync_failed"}:

    if current_status == "approved":
        st.success("This document has been approved. Ready to sync to Salesforce.")

    elif current_status == "rejected":
        st.error("This document has been rejected.")

    elif current_status == "synced":
        st.success("This document has been synchronized to Salesforce.")

    elif current_status == "sync_failed":
        st.error(
            "The last Salesforce sync attempt failed. "
            "Check the review history below and retry."
        )

    st.subheader("Saved invoice data")
    st.json(invoice_data)

    if current_status in {"approved", "sync_failed"}:

        if st.button(
            "Sync to Salesforce",
            type="primary",
            use_container_width=True,
            key=f"sync_button_{document_id}"
        ):

            try:
                with st.spinner("Syncing to Salesforce..."):
                    salesforce_ids = sync_document(document_id)

                st.success(
                    f"Synced. Salesforce record Ids: {salesforce_ids}"
                )
                st.rerun()

            except Exception as error:
                st.error(f"Sync failed: {error}")
                st.rerun()

    else:
        st.info(
            "This document is finalized and cannot be edited "
            "through the human review screen."
        )

    st.stop()


# =====================================================
# ORIGINAL AI WARNINGS
# =====================================================

original_warnings = (
    document["original_data"].get("warnings", [])
    if document["original_data"]
    else []
)

if original_warnings:

    with st.expander(
        f"AI extraction warnings ({len(original_warnings)})",
        expanded=True
    ):

        st.warning(
            "These warnings came from the original AI extraction. "
            "They are preserved as evidence and are not automatically "
            "treated as unresolved validation issues after correction."
        )

        for warning in original_warnings:
            st.write(f"- {warning}")


# =====================================================
# REVIEW FORM
# =====================================================

st.subheader("Invoice details")

st.caption(
    "Review the extracted values and correct anything inaccurate."
)

with st.form("invoice_review_form"):

    col1, col2 = st.columns(2)

    with col1:

        invoice_number = st.text_input(
            "Invoice Number",
            value=safe_string(invoice_data.get("invoice_number"))
        )

        order_number = st.text_input(
            "Order Number",
            value=safe_string(invoice_data.get("order_number"))
        )

        invoice_date = st.text_input(
            "Invoice Date (YYYY-MM-DD)",
            value=safe_string(invoice_data.get("invoice_date"))
        )

        due_date = st.text_input(
            "Due Date (YYYY-MM-DD)",
            value=safe_string(invoice_data.get("due_date"))
        )

    with col2:

        currency_symbol = st.text_input(
            "Currency Symbol",
            value=safe_string(invoice_data.get("currency_symbol"))
        )

        currency_code = st.text_input(
            "Currency Code (e.g. USD, INR, AUD)",
            value=safe_string(invoice_data.get("currency_code"))
        )

        payment_options = ["unknown", "paid", "unpaid"]

        current_payment = invoice_data.get(
            "payment_status",
            "unknown"
        )

        payment_status = st.selectbox(
            "Payment Status",
            options=payment_options,
            index=(
                payment_options.index(current_payment)
                if current_payment in payment_options
                else 0
            )
        )

        payment_terms = st.text_input(
            "Payment Terms",
            value=safe_string(invoice_data.get("payment_terms"))
        )

    st.divider()

    st.subheader("Supplier")

    supplier = invoice_data.get("supplier", {})

    c1, c2 = st.columns(2)

    with c1:

        supplier_name = st.text_input(
            "Supplier Name",
            value=safe_string(supplier.get("name"))
        )

        supplier_email = st.text_input(
            "Supplier Email",
            value=safe_string(supplier.get("email"))
        )

    with c2:

        supplier_address = st.text_area(
            "Supplier Address",
            value=safe_string(supplier.get("address"))
        )

    st.divider()

    st.subheader("Customer")

    customer = invoice_data.get("customer", {})

    c1, c2 = st.columns(2)

    with c1:

        customer_name = st.text_input(
            "Customer Name",
            value=safe_string(customer.get("name"))
        )

        customer_email = st.text_input(
            "Customer Email",
            value=safe_string(customer.get("email"))
        )

    with c2:

        customer_address = st.text_area(
            "Customer Address",
            value=safe_string(customer.get("address"))
        )

    st.divider()

    st.subheader("Line Items")

    line_items = invoice_data.get("line_items", [])

    line_dataframe = pd.DataFrame(
        line_items,
        columns=[
            "item_name",
            "description",
            "quantity",
            "unit_price",
            "discount",
            "subtotal"
        ]
    )

    edited_line_items = st.data_editor(
        line_dataframe,
        num_rows="dynamic",
        use_container_width=True,
        key=f"line_items_editor_{document_id}"
    )

    st.caption(
        "Edit existing rows or add new line items."
    )

    st.divider()

    st.subheader("Invoice amounts")

    c1, c2, c3, c4 = st.columns(4)

    with c1:

        subtotal = st.text_input(
            "Subtotal",
            value=safe_string(invoice_data.get("subtotal"))
        )

    with c2:

        tax = st.text_input(
            "Tax",
            value=safe_string(invoice_data.get("tax"))
        )

    with c3:

        total = st.text_input(
            "Total",
            value=safe_string(invoice_data.get("total"))
        )

    with c4:

        total_due = st.text_input(
            "Total Due",
            value=safe_string(invoice_data.get("total_due"))
        )

    st.divider()

    save_button = st.form_submit_button(
        "Save Corrections & Revalidate",
        type="primary",
        use_container_width=True
    )


# =====================================================
# SAVE AND REVALIDATE
# =====================================================

if save_button:

    try:

        reviewed_data = {

            "invoice_number": invoice_number.strip() or None,
            "order_number": order_number.strip() or None,

            "invoice_date": invoice_date.strip() or None,
            "due_date": due_date.strip() or None,

            "supplier": {
                "name": supplier_name.strip() or None,
                "email": supplier_email.strip() or None,
                "address": supplier_address.strip() or None
            },

            "customer": {
                "name": customer_name.strip() or None,
                "email": customer_email.strip() or None,
                "address": customer_address.strip() or None
            },

            "line_items": clean_line_items(edited_line_items),

            "subtotal": safe_decimal(subtotal),
            "tax": safe_decimal(tax),
            "total": safe_decimal(total),
            "total_due": safe_decimal(total_due),

            "currency_symbol": currency_symbol.strip() or None,
            "currency_code": currency_code.strip().upper() or None,

            "payment_status": payment_status,
            "payment_terms": payment_terms.strip() or None,

            # Preserve original AI warnings.
            "warnings": document["original_data"].get("warnings", [])
        }

        validated_invoice = Invoice.model_validate(reviewed_data)

        issues = validate_business_rules(validated_invoice)

        final_data = validated_invoice.model_dump(mode="json")

        new_status = update_review(
            document_id=document_id,
            reviewed_data=final_data,
            validation_issues=issues
        )

        st.session_state["flash_message"] = (
            "Corrections saved successfully."
        )

        st.session_state["flash_status"] = new_status

        st.rerun()

    except ValidationError as error:

        st.error("Invoice data failed schema validation.")

        for item in error.errors():

            location = " → ".join(
                str(part) for part in item["loc"]
            )

            st.write(
                f"- **{location}:** {item['msg']}"
            )

    except Exception as error:

        st.error(f"Could not save corrections: {error}")


# =====================================================
# FEEDBACK AFTER SAVE
# =====================================================

if st.session_state.get("flash_message"):

    st.success(st.session_state["flash_message"])

    st.caption(
        "Current status: "
        + st.session_state.get("flash_status", "").upper()
    )

    del st.session_state["flash_message"]
    del st.session_state["flash_status"]


# =====================================================
# APPROVAL / REJECTION
# =====================================================

# Reload the latest database state after any save.
document = get_document(document_id)

current_status = document["status"]
current_issues = document["validation_issues"] or []

st.divider()

st.subheader("Human decision")

if current_issues:

    st.warning(
        f"{len(current_issues)} unresolved validation issue(s). "
        "Resolve them before approval."
    )

    for issue in current_issues:
        st.write(f"- {issue}")

else:

    st.success(
        "All implemented business validation checks passed."
    )

    st.caption(
        "This makes the document eligible for human approval. "
        "It does not independently verify the truth of the invoice."
    )


# Require explicit acknowledgement of original AI warnings.
warnings_acknowledged = True

if original_warnings:

    warnings_acknowledged = st.checkbox(
        "I have reviewed the original AI extraction warnings.",
        key=f"warnings_acknowledged_{document_id}"
    )


approve_col, reject_col = st.columns(2)

with approve_col:

    can_approve = (
        current_status == "pending_approval"
        and not current_issues
        and warnings_acknowledged
    )

    if st.button(
        "Approve Document",
        type="primary",
        use_container_width=True,
        disabled=not can_approve
    ):

        try:

            update_document_status(
                document_id,
                "approved",
                details={
                    "approved_by": "human_reviewer"
                }
            )

            st.success("Document approved successfully.")
            st.rerun()

        except Exception as error:

            st.error(f"Approval failed: {error}")


with reject_col:

    can_reject = current_status in {
        "review_required",
        "pending_approval"
    }

    if st.button(
        "Reject Document",
        use_container_width=True,
        disabled=not can_reject
    ):

        try:

            update_document_status(
                document_id,
                "rejected",
                details={
                    "reason": "Rejected by human reviewer."
                }
            )

            st.error("Document rejected.")
            st.rerun()

        except Exception as error:

            st.error(f"Rejection failed: {error}")


# =====================================================
# FOOTER
# =====================================================

st.divider()

st.caption(
    f"DocFlow | Document ID: {document_id} | "
    "Human Review Stage"
)
