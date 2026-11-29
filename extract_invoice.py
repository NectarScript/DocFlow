
import os
import json
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import ValidationError

from models import Invoice


# ============================================================
# 1. CONFIGURATION
# ============================================================

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")

MODEL_NAME = "gemini-3.1-flash-lite"

INPUT_FILE = Path("samples/test_invoice.json")

RAW_OUTPUT_FILE = Path("extracted_invoice.json")
VALIDATED_OUTPUT_FILE = Path("validated_invoice.json")
ERROR_OUTPUT_FILE = Path("validation_errors.json")


# ============================================================
# 2. CHECK API KEY AND INPUT FILE
# ============================================================

if not API_KEY:
    raise ValueError(
        "GEMINI_API_KEY not found. Check your .env file."
    )

if not INPUT_FILE.exists():
    raise FileNotFoundError(
        f"Input file not found: {INPUT_FILE.resolve()}"
    )

print("=" * 55)
print("DOCFLOW - AI INVOICE EXTRACTION")
print("=" * 55)


# ============================================================
# 3. READ LITEPARSE JSON
# ============================================================

print("\n[1/5] Reading LiteParse JSON...")

with INPUT_FILE.open("r", encoding="utf-8") as file:
    document = json.load(file)

pages = document.get("pages", [])

if not pages:
    raise ValueError("No pages found in the input JSON.")

invoice_text = "\n\n".join(
    page.get("text", "")
    for page in pages
).strip()

if not invoice_text:
    raise ValueError("No extracted invoice text found.")

print(f"Successfully read {len(pages)} page(s).")
print(f"Extracted text length: {len(invoice_text)} characters.")


# ============================================================
# 4. GEMINI EXTRACTION PROMPT
# ============================================================

print("\n[2/5] Preparing Gemini extraction...")

prompt = f"""
You are an expert invoice data extraction system.

Extract invoice information accurately from the document text.

Return ONLY valid JSON. No Markdown or explanations.

GENERAL RULES:
- Never invent or assume information.
- Use null when information is missing or unclear.
- Preserve the original meaning and values.
- Do not calculate or modify invoice dates.
- Do not silently resolve conflicting information.
- Extract only information supported by the document.

PAYMENT STATUS RULES:
- payment_status must be "paid", "unpaid", or "unknown".
- A visible "Paid" stamp or watermark is evidence of paid status.
- An outstanding amount, "Total Due" or "Amount Due" is evidence
  that payment may still be outstanding.
- If these indicators conflict, payment_status MUST be "unknown".
- Add a warning explaining the conflict.
- Do not assume that a displayed invoice total is the outstanding
  balance. Examine the surrounding labels.

CURRENCY RULES:
- Extract the currency symbol separately from the currency code.
- currency_symbol can be "$", "₹", "€", "£", etc.
- currency_code must be an explicit ISO code such as AUD, USD, INR.
- Do not infer a currency code from an address or country.
- If only "$" appears, return currency_symbol as "$" and
  currency_code as null.

LINE ITEM RULES:
- item_name must contain only the service or product name.
- description must contain the additional explanation, if present.
- Never combine the item name and its description.
- Extract quantity, unit price, discount and subtotal separately.
- Use null if a value is missing.

WARNING RULES:
- Include important inconsistencies in warnings.
- Check whether invoice date and due date appear inconsistent
  with the stated payment terms.
- Check whether payment indicators conflict.
- Do not change extracted values to fix inconsistencies.
- Return an empty warnings list only when no meaningful issue
  is detected.

Return JSON using exactly this structure:

{{
  "invoice_number": null,
  "order_number": null,
  "invoice_date": null,
  "due_date": null,

  "supplier": {{
    "name": null,
    "email": null,
    "address": null
  }},

  "customer": {{
    "name": null,
    "email": null,
    "address": null
  }},

  "line_items": [
    {{
      "item_name": null,
      "description": null,
      "quantity": null,
      "unit_price": null,
      "discount": null,
      "subtotal": null
    }}
  ],

  "subtotal": null,
  "tax": null,
  "total": null,
  "total_due": null,

  "currency_symbol": null,
  "currency_code": null,

  "payment_status": "unknown",
  "payment_terms": null,

  "warnings": []
}}

DOCUMENT TEXT:

{invoice_text}
"""


# ============================================================
# 5. INITIALIZE GEMINI
# ============================================================

client = genai.Client(
    api_key=API_KEY,
    http_options=types.HttpOptions(
        timeout=30000,
        retry_options=types.HttpRetryOptions(attempts=1)
    )
)


try:

    # --------------------------------------------------------
    # 5A. SEND DOCUMENT TO GEMINI
    # --------------------------------------------------------

    print("\n[3/5] Sending invoice to Gemini...")

    start_time = time.perf_counter()

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0
        )
    )

    elapsed_time = time.perf_counter() - start_time

    if not response.text:
        raise ValueError("Gemini returned an empty response.")

    print(f"Gemini extraction completed in {elapsed_time:.2f} seconds.")

    # --------------------------------------------------------
    # 5B. PARSE GEMINI JSON
    # --------------------------------------------------------

    try:
        result = json.loads(response.text)

    except json.JSONDecodeError as error:
        raise ValueError(
            f"Gemini returned invalid JSON: {error}\n"
            f"Response: {response.text}"
        ) from error

    # --------------------------------------------------------
    # 5C. SAVE RAW EXTRACTION
    # --------------------------------------------------------

    with RAW_OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            indent=4,
            ensure_ascii=False
        )

    print(f"Raw extraction saved: {RAW_OUTPUT_FILE.resolve()}")

    print("\n========== RAW GEMINI EXTRACTION ==========\n")
    print(json.dumps(result, indent=4, ensure_ascii=False))

    # --------------------------------------------------------
    # 5D. PYDANTIC VALIDATION
    # --------------------------------------------------------

    print("\n[4/5] Validating invoice with Pydantic...")

    try:

        invoice = Invoice.model_validate(result)

        validated_result = invoice.model_dump(mode="json")

        with VALIDATED_OUTPUT_FILE.open(
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                validated_result,
                file,
                indent=4,
                ensure_ascii=False
            )

        # Remove an older error file after successful validation.
        if ERROR_OUTPUT_FILE.exists():
            ERROR_OUTPUT_FILE.unlink()

        print("\nSUCCESS: Invoice passed Pydantic validation!")

        print("\n========== VALIDATED INVOICE ==========\n")
        print(
            json.dumps(
                validated_result,
                indent=4,
                ensure_ascii=False
            )
        )

        print(
            f"\nValidated file saved: "
            f"{VALIDATED_OUTPUT_FILE.resolve()}"
        )

    except ValidationError as error:

        print("\nVALIDATION FAILED!")

        errors = error.errors()

        for item in errors:
            print(
                f"\nField: {item['loc']}"
                f"\nError: {item['msg']}"
            )

        with ERROR_OUTPUT_FILE.open(
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                errors,
                file,
                indent=4,
                ensure_ascii=False,
                default=str
            )

        print(
            f"\nValidation errors saved: "
            f"{ERROR_OUTPUT_FILE.resolve()}"
        )

        print(
            "\nOriginal Gemini extraction has been preserved."
        )

    # --------------------------------------------------------
    # 5E. FINAL STATUS
    # --------------------------------------------------------

    print("\n[5/5] Processing completed.")

    print("\n" + "=" * 55)
    print("DOCFLOW PROCESS FINISHED")
    print("=" * 55)

except Exception as error:

    print("\nDOCFLOW ERROR:")
    print(f"{type(error).__name__}: {error}")

finally:

    client.close()
