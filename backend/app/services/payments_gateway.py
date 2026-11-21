"""DUMMY payment gateway for the prototype. No money moves and nothing is sent anywhere.
Only the last 4 digits of a card are ever stored; the full number and CVC are discarded immediately."""
import datetime
import re
import secrets
from dataclasses import dataclass

TEST_CARDS = {
    "4242424242424242": ("succeeded", ""),
    "4000000000000002": ("failed", "Your card was declined."),
    "4000000000009995": ("failed", "Your card has insufficient funds."),
    "4000000000000069": ("failed", "Your card has expired."),
}
UPI_RE = re.compile(r"^[\w.\-]{2,}@[A-Za-z]{2,}$")


@dataclass
class Outcome:
    ok: bool
    message: str
    method_detail: str  # e.g. "Visa •••• 4242" — safe to store/display
    txn_id: str


def luhn_ok(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def _brand(n: str) -> str:
    if n.startswith("4"):
        return "Visa"
    if re.match(r"^(5[1-5]|2[2-7])", n):
        return "Mastercard"
    if n.startswith(("34", "37")):
        return "Amex"
    if n.startswith(("60", "65", "81", "82")):
        return "RuPay"
    return "Card"


def charge(method: str, *, card_number=None, expiry=None, cvc=None, holder=None, upi_id=None) -> Outcome:
    txn = "DUMMY-" + secrets.token_hex(6).upper()
    if method == "upi":
        upi = (upi_id or "").strip()
        if not UPI_RE.match(upi):
            return Outcome(False, "Enter a valid UPI ID, e.g. name@bank.", "UPI", txn)
        if upi.lower().startswith("fail@"):
            return Outcome(False, "The UPI payment was declined by the bank.", f"UPI {upi}", txn)
        return Outcome(True, "Payment successful.", f"UPI {upi}", txn)

    number = re.sub(r"[\s\-]", "", card_number or "")
    if not (13 <= len(number) <= 19) or not number.isdigit() or not luhn_ok(number):
        return Outcome(False, "That card number isn't valid.", "Card", txn)
    m = re.match(r"^(0[1-9]|1[0-2])\s*/\s*(\d{2})$", (expiry or "").strip())
    if not m:
        return Outcome(False, "Enter the expiry as MM/YY.", "Card", txn)
    now = datetime.date.today()
    if (2000 + int(m.group(2)), int(m.group(1))) < (now.year, now.month):
        return Outcome(False, "Your card has expired.", "Card", txn)
    if not re.fullmatch(r"\d{4}" if _brand(number) == "Amex" else r"\d{3}", (cvc or "").strip()):
        return Outcome(False, "Enter a valid security code (CVC).", "Card", txn)
    if len((holder or "").strip()) < 2:
        return Outcome(False, "Enter the name on the card.", "Card", txn)
    detail = f"{_brand(number)} •••• {number[-4:]}"
    status, reason = TEST_CARDS.get(number, ("succeeded", ""))
    return Outcome(status == "succeeded", "Payment successful." if status == "succeeded" else reason, detail, txn)
