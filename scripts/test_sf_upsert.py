import os
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

tok_resp = requests.post(
    f"{os.environ['SF_INSTANCE_URL']}/services/oauth2/token",
    data={
        "grant_type": "client_credentials",
        "client_id": os.environ["SF_CLIENT_ID"],
        "client_secret": os.environ["SF_CLIENT_SECRET"],
    },
    timeout=15,
).json()
token = tok_resp["access_token"]
base = tok_resp["instance_url"]
headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

external_id = "DOCFLOW-TEST-001"
payload = {
    "Invoice_Number__c": "TEST-001",
    "Invoice_Date__c": "2026-11-28",
    "Supplier_Name__c": "DocFlow QA Supplier",
    "Customer_Name__c": "DocFlow QA Customer",
    "Subtotal__c": 100.00,
    "Tax_Amount__c": 18.00,
    "Total_Amount__c": 118.00,
    "Payment_Status__c": "Unpaid",
    "Currency_Code__c": "INR",
}

url = f"{base}/services/data/v62.0/sobjects/Invoice__c/DocFlow_ID__c/{external_id}"
r = requests.patch(url, headers=headers, json=payload, timeout=20)
print("PATCH HTTP", r.status_code)
print(r.text)

if r.status_code not in (200, 201, 204):
    sys.exit(1)

q = requests.get(
    f"{base}/services/data/v62.0/query",
    headers=headers,
    params={"q": f"SELECT Id, Name, Invoice_Number__c, Total_Amount__c FROM Invoice__c WHERE DocFlow_ID__c = '{external_id}'"},
    timeout=15,
).json()
print("VERIFY:", q.get("records"))
