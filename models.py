
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InvoiceParty(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = None
    email: str | None = None
    address: str | None = None


class InvoiceLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    item_name: str | None = None
    description: str | None = None

    quantity: Decimal | None = Field(default=None, ge=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    discount: Decimal | None = Field(default=None, ge=0)
    subtotal: Decimal | None = Field(default=None, ge=0)


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    invoice_number: str | None = None
    order_number: str | None = None

    invoice_date: date | None = None
    due_date: date | None = None

    supplier: InvoiceParty
    customer: InvoiceParty

    line_items: list[InvoiceLineItem] = Field(default_factory=list)

    subtotal: Decimal | None = Field(default=None, ge=0)
    tax: Decimal | None = Field(default=None, ge=0)
    total: Decimal | None = Field(default=None, ge=0)
    total_due: Decimal | None = Field(default=None, ge=0)

    currency_symbol: str | None = None
    currency_code: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{3}$"
    )

    payment_status: Literal["paid", "unpaid", "unknown"] = "unknown"
    payment_terms: str | None = None

    warnings: list[str] = Field(default_factory=list)

    @field_validator("invoice_date", "due_date", mode="before")
    @classmethod
    def parse_invoice_dates(cls, value):
        if value is None or value == "":
            return None

        if isinstance(value, date):
            return value

        if isinstance(value, str):
            formats = [
                "%B %d, %Y",
                "%b %d, %Y",
                "%Y-%m-%d",
                "%d/%m/%Y",
                "%m/%d/%Y"
            ]

            for date_format in formats:
                try:
                    return datetime.strptime(
                        value.strip(), date_format
                    ).date()
                except ValueError:
                    continue

        return value
