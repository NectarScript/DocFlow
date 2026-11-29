import os
import requests
from dotenv import load_dotenv

load_dotenv()

resp = requests.post(
    f"{os.environ['SF_INSTANCE_URL']}/services/oauth2/token",
    data={
        "grant_type": "client_credentials",
        "client_id": os.environ["SF_CLIENT_ID"],
        "client_secret": os.environ["SF_CLIENT_SECRET"],
    },
    timeout=15,
).json()

token = resp["access_token"]
base = resp["instance_url"]
headers = {"Authorization": f"Bearer {token}"}

for obj in ["Invoice__c", "Invoice_Line_Item__c", "Purchase_Order__c", "PO_Line_Item__c"]:
    r = requests.get(f"{base}/services/data/v62.0/sobjects/{obj}/describe", headers=headers, timeout=15)
    if r.ok:
        d = r.json()
        creatable = d.get("createable")
        n_fields = len(d.get("fields", []))
        print(f"OK  {obj:28s} createable={creatable} fields={n_fields}")
    else:
        print(f"ERR {obj:28s} HTTP {r.status_code} {r.text[:200]}")
