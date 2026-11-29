import os
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

instance_url = os.getenv("SF_INSTANCE_URL")
client_id = os.getenv("SF_CLIENT_ID")
client_secret = os.getenv("SF_CLIENT_SECRET")

missing = [k for k, v in {
    "SF_INSTANCE_URL": instance_url,
    "SF_CLIENT_ID": client_id,
    "SF_CLIENT_SECRET": client_secret,
}.items() if not v]
if missing:
    sys.exit(f"Missing in .env: {', '.join(missing)}")

resp = requests.post(
    f"{instance_url}/services/oauth2/token",
    data={
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    },
    timeout=15,
)

print("HTTP", resp.status_code)
body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {"raw": resp.text}

if resp.ok and "access_token" in body:
    tok = body["access_token"]
    print("OK token length:", len(tok))
    print("instance_url:", body.get("instance_url"))
    print("token_type:", body.get("token_type"))

    who = requests.get(
        f"{body['instance_url']}/services/oauth2/userinfo",
        headers={"Authorization": f"Bearer {tok}"},
        timeout=15,
    )
    print("userinfo HTTP", who.status_code)
    if who.ok:
        info = who.json()
        print("run-as user:", info.get("preferred_username"), "| org:", info.get("organization_id"))
else:
    print("ERROR body:", body)
