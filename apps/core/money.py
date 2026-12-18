"""Prices written in the hotel's currency (HOTEL_CURRENCY_* settings)."""

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings


def amount(value, decimals=None):
    """Just the number: 4500 -> "4,500"."""
    if value is None or value == "":
        return ""
    if decimals is None:
        decimals = settings.HOTEL["currency_decimals"]
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    return f"{rounded:,.{decimals}f}"


def money(value, decimals=None):
    """With the currency: 4500 -> "Rs. 4,500"."""
    number = amount(value, decimals)
    return number and settings.HOTEL["currency_prefix"] + number
