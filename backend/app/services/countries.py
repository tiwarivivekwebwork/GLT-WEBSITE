"""Country-specific identity rules for professional verification (KYC).

Each country lists the ID documents it accepts, how the number must look (format + checksum where one exists), how a
phone number must look, and which bar bodies an advocate may belong to. These are *format and checksum* checks only —
they catch typos and made-up numbers; real assurance is the document upload plus human review (see README).
To add a country, add one entry to COUNTRIES. Nothing else needs to change.
"""
import re
from dataclasses import dataclass
from typing import Callable

DEFAULT_COUNTRY = "IN"
OTHER = "XX"          # "Other country": passport + international phone number only
OTHER_BAR = "Other bar association / law society"


def _luhn(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
    return total % 10 == 0


def _emirates_id(n: str) -> bool:
    return bool(re.fullmatch(r"784\d{12}", n)) and _luhn(n)


def _sg_nric(n: str) -> bool:
    if not re.fullmatch(r"[STFGM]\d{7}[A-Z]", n):
        return False
    if n[0] == "M":                       # newer series: format only
        return True
    total = sum(int(d) * w for d, w in zip(n[1:8], (2, 7, 6, 5, 4, 3, 2))) + (4 if n[0] in "TG" else 0)
    table = "JZIHGFEDCBA" if n[0] in "ST" else "XWUTRQPNMLK"
    return n[8] == table[total % 11]


def _rx(pattern: str) -> Callable[[str], bool]:
    rx = re.compile(pattern)
    return lambda n: bool(rx.fullmatch(n))


@dataclass(frozen=True)
class IdType:
    id: str
    label: str            # shown to the user
    placeholder: str
    hint: str
    check: Callable[[str], bool]
    format_name: str = ""  # used in the error message


def _passport(pattern: str, example: str) -> IdType:
    return IdType("passport", "Passport", example, "As printed on the passport photo page.", _rx(pattern), "Passport number")


GENERIC_ID = _rx(r"[A-Z0-9]{5,20}")
OTHER_ID = IdType("other_id", "Other official ID", "ID number", "Any other government-issued photo ID recognised in your country.", _rx(r"[A-Z0-9]{5,25}"), "ID number")


def _luhn_id(n: str) -> bool:
    return n.isdigit() and _luhn(n)


def _es_dni(n: str) -> bool:
    """Spanish DNI / NIE: the last letter is a check letter."""
    letters = "TRWAGMYFPDXBNJZSQVHLCKE"
    if re.fullmatch(r"\d{8}[A-Z]", n):
        return letters[int(n[:8]) % 23] == n[8]
    if re.fullmatch(r"[XYZ]\d{7}[A-Z]", n):
        return letters[int("XYZ".index(n[0]) * 10**7 + int(n[1:8])) % 23] == n[8]
    return False


def _ids(*items: IdType) -> list[IdType]:
    return list(items)

COUNTRIES: dict[str, dict] = {
    "IN": {
        "name": "India", "dial": "91", "phone_len": (10, 10), "phone_example": "9876543210", "strip_zero": False,
        "ids": [  # PAN and Aadhaar keep their full existing validation in kyc.py (PAN format, Aadhaar Verhoeff checksum)
            IdType("pan", "PAN card", "ABCPD1234E", "10 characters, individual PAN.", _rx(r"[A-Z]{3}P[A-Z]\d{4}[A-Z]"), "PAN"),
            IdType("aadhaar", "Aadhaar", "12-digit number", "12 digits.", _rx(r"[2-9]\d{11}"), "Aadhaar"),
            _passport(r"[A-Z]\d{7}", "A1234567"),
        ],
        "bars": [],  # uses the State Bar Councils list in kyc.py
    },
    "US": {
        "name": "United States", "dial": "1", "phone_len": (10, 10), "phone_example": "+1 415 555 0132", "strip_zero": False,
        "ids": [_passport(r"[A-Z]?\d{8,9}", "123456789"),
                IdType("driver_licence", "Driver's licence / state ID", "D1234567", "Number printed on the card (5–20 letters/digits).", GENERIC_ID, "ID number")],
        "bars": ["State Bar (United States)", "American Bar Association member"],
    },
    "GB": {
        "name": "United Kingdom", "dial": "44", "phone_len": (10, 10), "phone_example": "+44 7700 900123", "strip_zero": True,
        "ids": [_passport(r"\d{9}", "123456789"),
                IdType("driving_licence", "Driving licence", "MORGA657054SM9IJ", "16 characters from the front of the photocard.",
                       _rx(r"[A-Z9]{5}\d{6}[A-Z9]{2}\d[A-Z]{2}"), "Driving licence number")],
        "bars": ["Bar Standards Board (England & Wales)", "Law Society of England and Wales", "Law Society of Scotland", "Faculty of Advocates (Scotland)"],
    },
    "CA": {
        "name": "Canada", "dial": "1", "phone_len": (10, 10), "phone_example": "+1 416 555 0132", "strip_zero": False,
        "ids": [_passport(r"[A-Z]{2}\d{6}", "AB123456"),
                IdType("driver_licence", "Driver's licence / provincial ID", "A1234-56789-01234", "Number printed on the card (5–20 letters/digits).", GENERIC_ID, "ID number")],
        "bars": ["Law Society of Ontario", "Barreau du Québec", "Law Society of British Columbia", "Law Society of Alberta", "Federation of Law Societies of Canada member"],
    },
    "AU": {
        "name": "Australia", "dial": "61", "phone_len": (9, 9), "phone_example": "+61 412 345 678", "strip_zero": True,
        "ids": [_passport(r"[A-Z]{1,2}\d{7}", "N1234567"),
                IdType("driver_licence", "Driver's licence", "12345678", "Number printed on the card (5–20 letters/digits).", GENERIC_ID, "Licence number")],
        "bars": ["Law Society of New South Wales", "Law Institute of Victoria", "Queensland Law Society", "Law Council of Australia member"],
    },
    "AE": {
        "name": "United Arab Emirates", "dial": "971", "phone_len": (9, 9), "phone_example": "+971 50 123 4567", "strip_zero": True,
        "ids": [IdType("emirates_id", "Emirates ID", "784-1990-1234567-1", "15 digits starting 784.", _emirates_id, "Emirates ID"),
                _passport(r"[A-Z0-9]{7,9}", "A1234567")],
        "bars": ["Ministry of Justice (UAE) legal practitioner register", "Dubai Legal Affairs Department"],
    },
    "SG": {
        "name": "Singapore", "dial": "65", "phone_len": (8, 8), "phone_example": "+65 8123 4567", "strip_zero": False,
        "ids": [IdType("nric", "NRIC / FIN", "S1234567D", "Letter, 7 digits, check letter.", _sg_nric, "NRIC / FIN"),
                _passport(r"[A-Z]\d{7}[A-Z]", "E1234567K")],
        "bars": ["Law Society of Singapore", "Singapore Academy of Law"],
    },
    "DE": {
        "name": "Germany", "dial": "49", "phone_len": (10, 11), "phone_example": "+49 151 2345 6789", "strip_zero": True,
        "ids": [IdType("national_id", "Personalausweis (ID card)", "L01X00T47", "9 characters from the card.", _rx(r"[CFGHJKLMNPRTVWXYZ0-9]{9}"), "ID card number"),
                _passport(r"[CFGHJKLMNPRTVWXYZ0-9]{9}", "C01X00T47")],
        "bars": ["Rechtsanwaltskammer (regional bar)", "Bundesrechtsanwaltskammer member"],
    },
    "FR": {"name": "France", "dial": "33", "phone_len": (9, 9), "phone_example": "+33 6 12 34 56 78", "strip_zero": True,
           "ids": _ids(IdType("national_id", "Carte nationale d'identité", "123456789012", "12 characters from the card.", _rx(r"[A-Z0-9]{9,12}"), "ID card number"),
                       _passport(r"\d{2}[A-Z]{2}\d{5}", "12AB34567")), "bars": ["Conseil national des barreaux", "Barreau de Paris"]},
    "ES": {"name": "Spain", "dial": "34", "phone_len": (9, 9), "phone_example": "+34 612 345 678", "strip_zero": False,
           "ids": _ids(IdType("dni_nie", "DNI / NIE", "12345678Z", "8 digits and a letter (NIE: X/Y/Z, 7 digits, letter).", _es_dni, "DNI / NIE"),
                       _passport(r"[A-Z0-9]{6,9}", "PAA123456")), "bars": ["Consejo General de la Abogacía Española", "Ilustre Colegio de Abogados de Madrid"]},
    "IT": {"name": "Italy", "dial": "39", "phone_len": (9, 10), "phone_example": "+39 312 345 6789", "strip_zero": False,
           "ids": _ids(IdType("national_id", "Carta d'identità", "CA12345AB", "Number from the identity card.", _rx(r"[A-Z0-9]{8,10}"), "ID card number"),
                       _passport(r"[A-Z]{2}\d{7}", "YA1234567")), "bars": ["Consiglio Nazionale Forense", "Ordine degli Avvocati"]},
    "NL": {"name": "Netherlands", "dial": "31", "phone_len": (9, 9), "phone_example": "+31 6 12345678", "strip_zero": True,
           "ids": _ids(IdType("national_id", "Identiteitskaart", "SPECI2021", "9 characters from the card.", _rx(r"[A-Z]{2}[A-Z0-9]{6}\d"), "ID card number"),
                       _passport(r"[A-Z]{2}[A-Z0-9]{6}\d", "NPXXXXXX1")), "bars": ["Nederlandse Orde van Advocaten"]},
    "IE": {"name": "Ireland", "dial": "353", "phone_len": (8, 9), "phone_example": "+353 85 123 4567", "strip_zero": True,
           "ids": _ids(_passport(r"[A-Z]{2}\d{7}", "PA1234567"),
                       IdType("driving_licence", "Driving licence", "12345678", "Number printed on the licence.", GENERIC_ID, "Driving licence number")),
           "bars": ["Law Society of Ireland", "Bar of Ireland"]},
    "ZA": {"name": "South Africa", "dial": "27", "phone_len": (9, 9), "phone_example": "+27 82 123 4567", "strip_zero": True,
           "ids": _ids(IdType("national_id", "South African ID", "8001015009087", "13 digits (with check digit).", _luhn_id, "ID number"), _passport(r"[A-Z]\d{8}", "A12345678")),
           "bars": ["Legal Practice Council", "General Council of the Bar of South Africa"]},
    "NG": {"name": "Nigeria", "dial": "234", "phone_len": (10, 10), "phone_example": "+234 802 123 4567", "strip_zero": True,
           "ids": _ids(IdType("nin", "National Identification Number (NIN)", "12345678901", "11 digits.", _rx(r"\d{11}"), "NIN"), _passport(r"[A-Z]\d{8}", "A12345678")),
           "bars": ["Nigerian Bar Association"]},
    "KE": {"name": "Kenya", "dial": "254", "phone_len": (9, 9), "phone_example": "+254 712 345 678", "strip_zero": True,
           "ids": _ids(IdType("national_id", "National ID", "12345678", "7 or 8 digits.", _rx(r"\d{7,8}"), "National ID number"), _passport(r"[A-Z0-9]{7,9}", "A1234567")),
           "bars": ["Law Society of Kenya"]},
    "PK": {"name": "Pakistan", "dial": "92", "phone_len": (10, 10), "phone_example": "+92 300 1234567", "strip_zero": True,
           "ids": _ids(IdType("cnic", "CNIC", "1234512345671", "13 digits (dashes optional).", _rx(r"\d{13}"), "CNIC"), _passport(r"[A-Z]{2}\d{7}", "AB1234567")),
           "bars": ["Pakistan Bar Council"]},
    "BD": {"name": "Bangladesh", "dial": "880", "phone_len": (10, 10), "phone_example": "+880 1712 345678", "strip_zero": True,
           "ids": _ids(IdType("nid", "National ID (NID)", "1234567890", "10, 13 or 17 digits.", _rx(r"\d{10}|\d{13}|\d{17}"), "NID"), _passport(r"[A-Z]{2}\d{7}", "AB1234567")),
           "bars": ["Bangladesh Bar Council"]},
    "LK": {"name": "Sri Lanka", "dial": "94", "phone_len": (9, 9), "phone_example": "+94 71 234 5678", "strip_zero": True,
           "ids": _ids(IdType("nic", "National Identity Card (NIC)", "199012345678", "12 digits, or 9 digits and V/X.", _rx(r"\d{12}|\d{9}[VX]"), "NIC"), _passport(r"[A-Z]\d{7}", "N1234567")),
           "bars": ["Bar Association of Sri Lanka"]},
    "NP": {"name": "Nepal", "dial": "977", "phone_len": (10, 10), "phone_example": "+977 98 1234 5678", "strip_zero": False,
           "ids": _ids(IdType("citizenship", "Citizenship certificate", "12345678", "Number on the certificate.", GENERIC_ID, "Citizenship number"), _passport(r"\d{8}", "12345678")),
           "bars": ["Nepal Bar Association"]},
    "MY": {"name": "Malaysia", "dial": "60", "phone_len": (9, 10), "phone_example": "+60 12 345 6789", "strip_zero": True,
           "ids": _ids(IdType("nric", "MyKad (NRIC)", "900101015555", "12 digits (dashes optional).", _rx(r"\d{12}"), "MyKad number"), _passport(r"[A-Z]\d{8}", "A12345678")),
           "bars": ["Malaysian Bar", "Advocates Association of Sarawak"]},
    "PH": {"name": "Philippines", "dial": "63", "phone_len": (10, 10), "phone_example": "+63 917 123 4567", "strip_zero": True,
           "ids": _ids(_passport(r"[A-Z]\d{7}[A-Z]", "P1234567A"), IdType("philsys", "PhilSys National ID", "1234567890123456", "16 digits.", _rx(r"\d{16}"), "PhilSys number")),
           "bars": ["Integrated Bar of the Philippines"]},
    "SA": {"name": "Saudi Arabia", "dial": "966", "phone_len": (9, 9), "phone_example": "+966 50 123 4567", "strip_zero": True,
           "ids": _ids(IdType("national_id", "National ID / Iqama", "1234567890", "10 digits starting 1 (citizen) or 2 (resident).", _rx(r"[12]\d{9}"), "National ID / Iqama number"), _passport(r"[A-Z]\d{7,8}", "A1234567")),
           "bars": ["Saudi Bar Association", "Ministry of Justice (Saudi Arabia) licence"]},
    "NZ": {"name": "New Zealand", "dial": "64", "phone_len": (8, 10), "phone_example": "+64 21 123 4567", "strip_zero": True,
           "ids": _ids(_passport(r"[A-Z]{2}\d{6}", "LA123456"), IdType("driver_licence", "Driver licence", "AB123456", "Number printed on the licence.", GENERIC_ID, "Licence number")),
           "bars": ["New Zealand Law Society"]},
    OTHER: {
        "name": "Other country", "dial": "", "phone_len": (7, 14), "phone_example": "+<country code> <number>", "strip_zero": False,
        "ids": [_passport(r"[A-Z0-9]{6,12}", "AB1234567")],
        "bars": [],
    },
}


def country_of(value: str | None) -> str:
    code = (value or DEFAULT_COUNTRY).strip().upper()
    return code if code in COUNTRIES else ""


def id_types(country: str) -> list[IdType]:
    """The documents accepted in a country: its own list, plus 'Other official ID' everywhere."""
    return COUNTRIES[country]["ids"] + [OTHER_ID]


def find_id(country: str, id_type: str) -> IdType | None:
    return next((i for i in id_types(country) if i.id == (id_type or "").lower()), None)


def id_label(country: str | None, id_type: str) -> str:
    c = country_of(country) or DEFAULT_COUNTRY
    found = find_id(c, id_type)
    return found.label if found else (id_type or "").replace("_", " ").upper()


def bar_bodies(country: str) -> list[str]:
    return COUNTRIES[country]["bars"] + [OTHER_BAR]


def normalize_phone(country: str, raw: str) -> str | None:
    """Digits of the phone number in a canonical form, or None when it is not valid for the country.
    India keeps its historic 10-digit form; every other country is stored as +<country code><number>."""
    cfg = COUNTRIES[country]
    s = re.sub(r"[\s\-().]", "", raw or "")
    if not re.fullmatch(r"\+?\d+", s):
        return None
    lo, hi = cfg["phone_len"]
    if country == "IN":
        s = s[3:] if s.startswith("+91") else s[2:] if s.startswith("91") and len(s) == 12 else s
        return s if re.fullmatch(r"[6-9]\d{9}", s) else None
    if country == OTHER:
        digits = s[1:] if s.startswith("+") else s[2:] if s.startswith("00") else ""
        return f"+{digits}" if digits.isdigit() and lo + 1 <= len(digits) <= 15 else None
    dial = cfg["dial"]
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("+"):
        if not s[1:].startswith(dial):
            return None
        national = s[1 + len(dial):]
    else:
        national = s
    if cfg["strip_zero"] and national.startswith("0"):
        national = national[1:]
    return f"+{dial}{national}" if lo <= len(national) <= hi else None


def catalogue() -> list[dict]:
    """What the sign-up form needs to render for every country (no validators, just labels and examples)."""
    return [{
        "code": code, "name": c["name"], "dial": c["dial"], "phone_example": c["phone_example"],
        "id_types": [{"id": i.id, "label": i.label, "placeholder": i.placeholder, "hint": i.hint} for i in id_types(code)],
    } for code, c in sorted(COUNTRIES.items(), key=lambda kv: (kv[0] == OTHER, kv[1]["name"]))]
