# DocFlow

AI-powered document extraction pipeline: PDF invoices and purchase orders in, validated Salesforce records out, with a human-in-the-loop review step for doubtful cases.

## Pipeline

1. Upload PDF (Streamlit).
2. Extract text (LiteParse + OCR for scans).
3. Structured field extraction via Gemini.
4. Pydantic + business validation (totals match, dates valid, etc.).
5. Human review and approval in the Streamlit UI.
6. Idempotent upsert into Salesforce via External ID + Composite API.

## Stack

- Python 3.13, Streamlit, SQLite
- Google Gemini for extraction
- Pydantic for structured validation
- Salesforce Developer Edition, OAuth 2.0 Client Credentials Flow via External Client App

## Run

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cp .env.example .env   # fill in GEMINI_API_KEY, SF_INSTANCE_URL, SF_CLIENT_ID, SF_CLIENT_SECRET
.venv\Scripts\python database.py        # initialize SQLite
.venv\Scripts\streamlit run app.py
```

## Status

Week-2 roadmap checkpoint reached: one document flows end-to-end from PDF through validation, human approval, and into a Salesforce `Invoice__c` record with its line items.

Next: PurchaseOrder pipeline, Account + GSTIN matching, GST-aware validation.
