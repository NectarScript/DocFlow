import os
import json
import requests
from dotenv import load_dotenv

load_dotenv()

tok = requests.post(
    f"{os.environ['SF_INSTANCE_URL']}/services/oauth2/token",
    data={
        "grant_type": "client_credentials",
        "client_id": os.environ["SF_CLIENT_ID"],
        "client_secret": os.environ["SF_CLIENT_SECRET"],
    },
    timeout=15,
).json()
base = tok["instance_url"]
headers = {"Authorization": f"Bearer {tok['access_token']}", "Content-Type": "application/json"}

api = "v62.0"
parent_ext = "DOCFLOW-TEST-001"

composite = {
    "allOrNone": True,
    "compositeRequest": [
        {
            "method": "PATCH",
            "url": f"/services/data/{api}/sobjects/Invoice__c/DocFlow_ID__c/{parent_ext}",
            "referenceId": "inv",
            "body": {
                "Invoice_Number__c": "TEST-001",
                "Invoice_Date__c": "2026-11-28",
                "Supplier_Name__c": "DocFlow QA Supplier",
                "Customer_Name__c": "DocFlow QA Customer",
                "Subtotal__c": 150.00,
                "Tax_Amount__c": 27.00,
                "Total_Amount__c": 177.00,
                "Payment_Status__c": "Unpaid",
                "Currency_Code__c": "INR",
            },
        },
        {
            "method": "PATCH",
            "url": f"/services/data/{api}/sobjects/Invoice_Line_Item__c/DocFlow_ID__c/{parent_ext}-L1",
            "referenceId": "line1",
            "body": {
                "Invoice__r": {"DocFlow_ID__c": parent_ext},
                "Item_Name__c": "Widget A",
                "Quantity__c": 2,
                "Unit_Price__c": 50.00,
                "Subtotal__c": 100.00,
            },
        },
        {
            "method": "PATCH",
            "url": f"/services/data/{api}/sobjects/Invoice_Line_Item__c/DocFlow_ID__c/{parent_ext}-L2",
            "referenceId": "line2",
            "body": {
                "Invoice__r": {"DocFlow_ID__c": parent_ext},
                "Item_Name__c": "Widget B",
                "Quantity__c": 1,
                "Unit_Price__c": 50.00,
                "Subtotal__c": 50.00,
            },
        },
    ],
}

r = requests.post(f"{base}/services/data/{api}/composite", headers=headers, json=composite, timeout=20)
print("HTTP", r.status_code)
print(json.dumps(r.json(), indent=2))

q = requests.get(
    f"{base}/services/data/{api}/query",
    headers=headers,
    params={"q": (
        "SELECT Id, Name, Total_Amount__c, "
        "(SELECT Id, Name, Item_Name__c, Quantity__c, Subtotal__c FROM Invoice_Line_Items__r) "
        f"FROM Invoice__c WHERE DocFlow_ID__c = '{parent_ext}'"
    )},
    timeout=15,
).json()
print("VERIFY:")
print(json.dumps(q.get("records"), indent=2))
