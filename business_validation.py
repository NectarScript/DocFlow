
import json
import re

from pathlib import Path
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


INPUT_FILE = Path("validated_invoice.json")
OUTPUT_FILE = Path("review_report.json")

if not INPUT_FILE.exists():
    raise FileNotFoundError(
        f"Validated invoice not found: {INPUT_FILE.resolve()}"
    )

with INPUT_FILE.open("r", encoding="utf-8") as file:
    invoice = json.load(file)


issues = []
checks = []


def add_check(name, passed, message):
    checks.append({
        "check": name,
        "passed": passed,
        "message": message
    })


def add_issue(message):
    if message not in issues:
        issues.append(message)


def money(value):
    if value is None:
        return None

    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


# --------------------------------------------------
# 1. REQUIRED INFORMATION
# --------------------------------------------------

for field in ["invoice_number"]:
    if not invoice.get(field):
        add_issue(f"Missing required information: {field}")

add_check(
    "Invoice number",
    bool(invoice.get("invoice_number")),
    "Invoice number is present."
    if invoice.get("invoice_number")
    else "Invoice number is missing."
)


# --------------------------------------------------
# 2. PAYMENT STATUS
# --------------------------------------------------

if invoice.get("payment_status") == "unknown":
    add_issue("Payment status requires human confirmation.")

payment_conflict = any(
    "conflict" in warning.lower()
    or "conflicting" in warning.lower()
    for warning in invoice.get("warnings", [])
)

add_check(
    "Payment status",
    not payment_conflict and invoice.get("payment_status") != "unknown",
    "No payment-status conflict detected."
    if not payment_conflict and invoice.get("payment_status") != "unknown"
    else "Payment status is ambiguous or conflicting."
)


# --------------------------------------------------
# 3. CURRENCY
# --------------------------------------------------

if invoice.get("currency_symbol") and not invoice.get("currency_code"):
    add_issue("Currency code is unknown. Human confirmation required.")

add_check(
    "Currency identification",
    bool(invoice.get("currency_code")),
    "Currency code is available."
    if invoice.get("currency_code")
    else "Currency code is not confirmed."
)


# --------------------------------------------------
# 4. DATE VALIDATION
# --------------------------------------------------

invoice_date = invoice.get("invoice_date")
due_date = invoice.get("due_date")

parsed_invoice_date = None
parsed_due_date = None

try:
    if invoice_date:
        parsed_invoice_date = date.fromisoformat(invoice_date)

    if due_date:
        parsed_due_date = date.fromisoformat(due_date)

    if parsed_invoice_date and parsed_due_date:

        if parsed_due_date < parsed_invoice_date:
            add_issue("Due date is earlier than invoice date.")
            add_check(
                "Date sequence",
                False,
                "Due date is earlier than invoice date."
            )
        else:
            add_check(
                "Date sequence",
                True,
                "Due date is not earlier than invoice date."
            )

except ValueError:
    add_issue("Invalid invoice date or due date.")


# Check simple payment terms such as:
# "30 days from date of invoice"

terms = invoice.get("payment_terms") or ""

match = re.search(
    r"(\d+)\s+days?\s+from\s+date\s+of\s+invoice",
    terms,
    re.IGNORECASE
)

if match and parsed_invoice_date and parsed_due_date:

    days = int(match.group(1))
    expected_due_date = parsed_invoice_date + timedelta(days=days)

    if parsed_due_date != expected_due_date:
        add_issue(
            f"Due date mismatch: payment terms suggest "
            f"{expected_due_date.isoformat()}, but document shows "
            f"{parsed_due_date.isoformat()}."
        )

        add_check(
            "Payment terms vs due date",
            False,
            "Printed due date does not match the stated payment terms."
        )

    else:
        add_check(
            "Payment terms vs due date",
            True,
            "Due date matches payment terms."
        )


# --------------------------------------------------
# 5. LINE ITEM VALIDATION
# --------------------------------------------------

line_items = invoice.get("line_items", [])
line_subtotals = []

for index, item in enumerate(line_items, start=1):

    subtotal = money(item.get("subtotal"))

    if subtotal is None:
        add_issue(
            f"Line item {index} has a missing or invalid subtotal."
        )
    else:
        line_subtotals.append(subtotal)

if line_items and len(line_subtotals) == len(line_items):

    calculated_subtotal = sum(line_subtotals, Decimal("0"))
    invoice_subtotal = money(invoice.get("subtotal"))

    if invoice_subtotal is not None:

        difference = abs(calculated_subtotal - invoice_subtotal)

        if difference > Decimal("0.01"):
            add_issue(
                "Sum of line-item subtotals does not match invoice subtotal."
            )

            add_check(
                "Line-item subtotal",
                False,
                f"Line items total {calculated_subtotal}, "
                f"invoice subtotal is {invoice_subtotal}."
            )
        else:
            add_check(
                "Line-item subtotal",
                True,
                "Line-item subtotals match invoice subtotal."
            )


# --------------------------------------------------
# 6. FINANCIAL TOTAL VALIDATION
# --------------------------------------------------

subtotal = money(invoice.get("subtotal"))
tax = money(invoice.get("tax"))
total = money(invoice.get("total"))

if subtotal is not None and tax is not None and total is not None:

    calculated_total = subtotal + tax

    if abs(calculated_total - total) > Decimal("0.01"):

        add_issue(
            "Invoice total does not match subtotal plus tax."
        )

        add_check(
            "Invoice total",
            False,
            f"Calculated total: {calculated_total}; "
            f"document total: {total}."
        )

    else:
        add_check(
            "Invoice total",
            True,
            "Subtotal plus tax matches invoice total."
        )

else:
    add_issue(
        "Unable to verify invoice total because financial fields are missing."
    )


# --------------------------------------------------
# 7. GEMINI WARNINGS
# --------------------------------------------------

for warning in invoice.get("warnings", []):
    add_issue(f"AI extraction warning: {warning}")


# --------------------------------------------------
# 8. FINAL REVIEW DECISION
# --------------------------------------------------

review_required = len(issues) > 0

report = {
    "invoice_number": invoice.get("invoice_number"),
    "validation_status": (
        "REVIEW_REQUIRED" if review_required else "PASSED"
    ),
    "review_required": review_required,
    "total_checks": len(checks),
    "passed_checks": sum(
        1 for check in checks if check["passed"]
    ),
    "failed_checks": sum(
        1 for check in checks if not check["passed"]
    ),
    "checks": checks,
    "issues": issues
}


# --------------------------------------------------
# 9. SAVE REPORT
# --------------------------------------------------

with OUTPUT_FILE.open("w", encoding="utf-8") as file:
    json.dump(
        report,
        file,
        indent=4,
        ensure_ascii=False
    )


print("\n========== DOCFLOW BUSINESS VALIDATION ==========")

print(f"\nInvoice: {report['invoice_number']}")
print(f"Status: {report['validation_status']}")

print(
    f"\nChecks passed: {report['passed_checks']}"
    f"/{report['total_checks']}"
)

print("\nIssues:")

if issues:
    for index, issue in enumerate(issues, start=1):
        print(f"{index}. {issue}")
else:
    print("No issues found.")

print(f"\nReport saved: {OUTPUT_FILE.resolve()}")
