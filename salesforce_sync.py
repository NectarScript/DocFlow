"""Salesforce sync for approved documents.

Idempotent: re-running on sync_failed does not create duplicates.
Parent invoice + line items upserted via DocFlow_ID__c in one Composite call.
"""
import json
import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

from database import (  # noqa: E402
    current_timestamp,
    get_connection,
    get_document,
    update_document_status,
)

API_VERSION = "v62.0"


def _get_token():
    instance_url = os.environ["SF_INSTANCE_URL"]
    r = requests.post(
        f"{instance_url}/services/oauth2/token",
        data={
            "grant_type": "client_credentials",
            "client_id": os.environ["SF_CLIENT_ID"],
            "client_secret": os.environ["SF_CLIENT_SECRET"],
        },
        timeout=15,
    )
    r.raise_for_status()
    body = r.json()
    return body["access_token"], body["instance_url"]


def _drop_none(d):
    return {k: v for k, v in d.items() if v is not None}


def _build_composite_payload(document_id, data):
    parent_ext = f"DOCFLOW-INV-{document_id}"
    supplier = data.get("supplier") or {}
    customer = data.get("customer") or {}

    parent_body = _drop_none({
        "Invoice_Number__c": data.get("invoice_number"),
        "Purchase_Order_Number__c": data.get("order_number"),
        "Invoice_Date__c": data.get("invoice_date"),
        "Due_Date__c": data.get("due_date"),
        "Supplier_Name__c": supplier.get("name"),
        "Supplier_Email__c": supplier.get("email"),
        "Supplier_Address__c": supplier.get("address"),
        "Customer_Name__c": customer.get("name"),
        "Customer_Email__c": customer.get("email"),
        "Customer_Address__c": customer.get("address"),
        "Subtotal__c": data.get("subtotal"),
        "Tax_Amount__c": data.get("tax"),
        "Total_Amount__c": data.get("total"),
        "Total_Due__c": data.get("total_due"),
        "Currency_Symbol__c": data.get("currency_symbol"),
        "Currency_Code__c": data.get("currency_code"),
        "Payment_Status__c": (data.get("payment_status") or "unknown").capitalize(),
        "Payment_Terms__c": data.get("payment_terms"),
    })

    composite_requests = [{
        "method": "PATCH",
        "url": f"/services/data/{API_VERSION}/sobjects/Invoice__c/DocFlow_ID__c/{parent_ext}",
        "referenceId": "inv",
        "body": parent_body,
    }]

    # ponytail: Composite API caps at 25 subrequests. 24 line items max.
    # Add chunked sync (parent in one call, lines in batches) when a real
    # invoice exceeds that.
    for index, item in enumerate(data.get("line_items") or [], start=1):
        line_ext = f"{parent_ext}-L{index}"
        line_body = _drop_none({
            "Invoice__r": {"DocFlow_ID__c": parent_ext},
            "Item_Name__c": item.get("item_name"),
            "Description__c": item.get("description"),
            "Quantity__c": item.get("quantity"),
            "Unit_Price__c": item.get("unit_price"),
            "Discount__c": item.get("discount"),
            "Subtotal__c": item.get("subtotal"),
        })
        composite_requests.append({
            "method": "PATCH",
            "url": f"/services/data/{API_VERSION}/sobjects/Invoice_Line_Item__c/DocFlow_ID__c/{line_ext}",
            "referenceId": f"line{index}",
            "body": line_body,
        })

    return {"allOrNone": True, "compositeRequest": composite_requests}


def _log_sync_event(document_id, action, details):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO review_history (document_id, action, details, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (document_id, action, json.dumps(details), current_timestamp()),
        )


def sync_document(document_id):
    """Push one approved document to Salesforce. Returns {refId: SalesforceId}."""
    document = get_document(document_id)
    if document is None:
        raise ValueError(f"Document {document_id} not found.")

    if document["status"] not in {"approved", "sync_failed"}:
        raise ValueError(
            f"Document {document_id} is '{document['status']}'; "
            "only approved or sync_failed documents sync."
        )

    data = document.get("reviewed_data") or document.get("original_data")
    if not data:
        raise ValueError(f"Document {document_id} has no data to sync.")

    token, base = _get_token()
    payload = _build_composite_payload(document_id, data)

    response = requests.post(
        f"{base}/services/data/{API_VERSION}/composite",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=30,
    )

    if not response.ok:
        _log_sync_event(document_id, "sync_failed", {
            "http_status": response.status_code,
            "body": response.text[:2000],
        })
        update_document_status(document_id, "sync_failed")
        raise RuntimeError(
            f"Salesforce returned HTTP {response.status_code}: "
            f"{response.text[:500]}"
        )

    sub_results = response.json().get("compositeResponse", [])
    failures = [s for s in sub_results if not s["body"].get("success", False)]
    if failures:
        _log_sync_event(document_id, "sync_failed", {"failures": failures})
        update_document_status(document_id, "sync_failed")
        raise RuntimeError(f"Salesforce subrequest failure: {failures}")

    salesforce_ids = {s["referenceId"]: s["body"]["id"] for s in sub_results}
    update_document_status(
        document_id,
        "synced",
        details={"salesforce_ids": salesforce_ids},
    )
    return salesforce_ids


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python salesforce_sync.py <document_id>")

    ids = sync_document(int(sys.argv[1]))
    print("Synced. Salesforce record Ids:")
    print(json.dumps(ids, indent=2))
