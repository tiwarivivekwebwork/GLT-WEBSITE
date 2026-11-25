"""Advocate KYC validation. These are automated *format and consistency* checks — they cannot, on their own, prove that a
person is a practising advocate. Real assurance needs a human reviewer or an official registry/KYC provider (see README)."""
import datetime
import hashlib
import re

from . import countries

BAR_COUNCILS = [
    "Bar Council of Delhi", "Bar Council of Maharashtra & Goa", "Bar Council of Uttar Pradesh",
    "Bar Council of Punjab & Haryana", "Bar Council of Rajasthan", "Bar Council of Gujarat",
    "Bar Council of Karnataka", "Bar Council of Kerala", "Bar Council of Tamil Nadu & Puducherry",
    "Bar Council of Andhra Pradesh", "Bar Council of Telangana", "Bar Council of West Bengal",
    "Bar Council of Madhya Pradesh", "Bar Council of Bihar", "Bar Council of Orissa", "Bar Council of Jharkhand",
    "Bar Council of Chhattisgarh", "Bar Council of Uttarakhand", "Bar Council of Himachal Pradesh",
    "Bar Council of Jammu & Kashmir and Ladakh",
    "Bar Council of Assam, Nagaland, Meghalaya, Manipur, Tripura, Mizoram & Arunachal Pradesh",
]
CERT_BODIES = [
    "American Translators Association (ATA)", "Institute of Translation & Interpreting (ITI)", "Translators Association of India",
    "Indian Translators Association", "Other recognised translators' body",
]
COURT_BODIES = [
    "High Court empanelment", "District / Sessions Court empanelment", "Tribunal or statutory authority empanelment",
    "Embassy / Ministry of External Affairs accreditation", "Other court or authority",
]
# What each of the three user types must prove. Edit these lists/labels to match your own verification policy.
CREDENTIALS = {
    "advocate_translator": {
        "body_label": "State Bar Council", "body_options": BAR_COUNCILS, "number_label": "Enrolment / registration number",
        "number_placeholder": "e.g. D/1234/2015", "number_hint": "Format: State code / number / year of enrolment.",
        "doc_label": "Bar Council enrolment certificate",
    },
    "court_certified": {
        "body_label": "Court / authority of empanelment", "body_options": COURT_BODIES, "number_label": "Empanelment / registration number",
        "number_placeholder": "e.g. HC-DEL-2019-0456", "number_hint": "As written on your empanelment letter (letters, digits, / - and . only).",
        "doc_label": "Court empanelment or accreditation letter",
    },
    "certified": {
        "body_label": "Certifying body", "body_options": CERT_BODIES, "number_label": "Certificate / membership number",
        "number_placeholder": "e.g. ATA-123456", "number_hint": "As written on your translator certificate (letters, digits, / - and . only).",
        "doc_label": "Translator certification certificate",
    },
}
GENERIC_NO_RE = re.compile(r"^[A-Z0-9][A-Z0-9/\-. ]{3,29}$")
ID_TYPES = ("pan", "aadhaar")
ENROLLMENT_RE = re.compile(r"^[A-Z]{1,5}/\d{1,6}/(\d{4})$")  # e.g. D/1234/2015, MAH/4521/2012
PAN_RE = re.compile(r"^[A-Z]{3}P[A-Z]\d{4}[A-Z]$")  # 4th letter P = individual
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
TITLES = {"adv", "advocate", "mr", "mrs", "ms", "dr", "shri", "smt", "sri", "adv."}

_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
      [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],
      [4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(partial: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(partial)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


def normalize_enrollment(value: str) -> str:
    return re.sub(r"\s+", "", value or "").upper().replace("\\", "/").replace("-", "/")


def normalize_credential(provider_type: str, value: str, country: str = countries.DEFAULT_COUNTRY) -> str:
    if provider_type == "advocate_translator" and country == "IN":
        return normalize_enrollment(value)
    return re.sub(r"\s+", " ", value or "").strip().upper()


def id_fingerprint(id_type: str, number: str, country: str = countries.DEFAULT_COUNTRY) -> str:
    # India keeps the original "type:number" form so fingerprints saved earlier still match
    raw = f"{id_type}:{number}" if country == "IN" else f"{country}:{id_type}:{number}"
    return hashlib.sha256(raw.encode()).hexdigest()


def credential_config(provider_type: str, country: str) -> dict:
    """The credential form for this account type, adapted to the country (India = the original State Bar Council form)."""
    cfg = dict(CREDENTIALS[provider_type])
    if provider_type == "advocate_translator" and country != "IN":
        cfg.update(body_label="Bar association / law society", body_options=countries.bar_bodies(country),
                   number_label="Bar / licence number", number_placeholder="As on your practising certificate",
                   number_hint="Letters, digits, spaces and / - . only.", doc_label="Practising certificate or bar membership proof")
    return cfg


def mask(number: str) -> str:
    return "X" * max(0, len(number) - 4) + number[-4:]


def _name_tokens(name: str) -> set[str]:
    return {t for t in re.findall(r"[^\W\d_]+", (name or "").lower()) if t not in TITLES and len(t) > 1}


def validate(*, provider_type: str, account_name: str, full_name: str, credential_body: str, credential_no: str, phone: str,
             city: str, id_type: str, id_number: str, country: str = countries.DEFAULT_COUNTRY) -> tuple[dict, list[str], list[dict]]:
    """Returns (cleaned values, blocking errors, checks). Errors must be fixed by the user before anything is stored."""
    errors: list[str] = []
    checks: list[dict] = []
    country = countries.country_of(country)
    if not country:
        return {}, ["Choose a supported country."], [{"name": "Country", "passed": False, "detail": "Choose a supported country."}]
    cfg = credential_config(provider_type, country)
    cname = countries.COUNTRIES[country]["name"]

    def check(name: str, passed: bool, detail: str, blocking: bool = True, ok: str = "Looks valid."):
        # `detail` is the instruction shown when the check FAILS; `ok` is what a reviewer reads when it passed.
        checks.append({"name": name, "passed": passed, "detail": ok if passed else detail})
        if not passed and blocking:
            errors.append(detail)

    full_name = re.sub(r"\s+", " ", full_name or "").strip()
    check("Legal name", len(_name_tokens(full_name)) >= 2 and bool(re.fullmatch(r"[^\W\d_](?:[^\W\d_]|[ .'’\-]){2,79}", full_name)),
          "Enter your full legal name (first and last name, letters only).", ok="Full legal name provided (first and last name).")
    check(cfg["body_label"], credential_body in cfg["body_options"], f"Choose your {cfg['body_label'].lower()} from the list.", ok=f"Selected: {credential_body}.")

    number = normalize_credential(provider_type, credential_no, country)
    if provider_type == "advocate_translator" and country == "IN":
        m = ENROLLMENT_RE.match(number)
        ok = bool(m) and 1950 <= int(m.group(1)) <= datetime.date.today().year
        msg = "Enrolment number must look like D/1234/2015 (State code / number / year of enrolment, year not in the future)."
    else:
        ok = bool(GENERIC_NO_RE.match(number))
        msg = f"{cfg['number_label']} must be 4–30 characters: letters, digits, spaces and / - . only."
    check(cfg["number_label"], ok, msg, ok=f"Format is valid ({number}).")

    phone_clean = countries.normalize_phone(country, phone)
    example = countries.COUNTRIES[country]["phone_example"]
    check("Mobile number", phone_clean is not None,
          "Enter a valid 10-digit Indian mobile number." if country == "IN" else f"Enter a valid mobile number for {cname} (for example {example}).",
          ok="Valid 10-digit Indian mobile number." if country == "IN" else f"Valid {cname} mobile number.")
    phone_clean = phone_clean or ""
    check("City", len((city or "").strip()) >= 2, "Enter the city where you practise.", ok="City provided.")

    id_type = (id_type or "").lower()
    id_clean = re.sub(r"[\s\-]", "", id_number or "").upper()
    spec = countries.find_id(country, id_type)
    if spec is None:
        labels = [i.label for i in countries.id_types(country)]
        names = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]
        check("ID type", False, f"Choose {names} as your ID proof.")
    elif country == "IN" and id_type == "pan":
        check("PAN", bool(PAN_RE.match(id_clean)), "PAN must be 10 characters like ABCPD1234E (individual PAN).", ok="PAN format is valid (individual PAN).")
    elif country == "IN" and id_type == "aadhaar":
        ok = bool(re.fullmatch(r"[2-9]\d{11}", id_clean)) and verhoeff_valid(id_clean)
        check("Aadhaar", ok, "Aadhaar must be a valid 12-digit number.", ok="Aadhaar number and checksum are valid.")
    else:
        check(spec.label, spec.check(id_clean), f"{spec.format_name or spec.label} isn't valid for {cname}. Example: {spec.placeholder}.",
              ok=f"{spec.format_name or spec.label} format is valid for {cname}.")

    # Non-blocking: a mismatch sends the submission to manual review instead of auto-approval
    overlap = _name_tokens(account_name) & _name_tokens(full_name)
    check("Name matches account", bool(overlap), "Legal name differs from the name on your account (manual review needed).", blocking=False, ok="Legal name matches the name on the account.")

    cleaned = {
        "full_name": full_name, "credential_body": credential_body, "credential_no": number, "phone": phone_clean,
        "city": (city or "").strip(), "id_type": id_type, "id_number": id_clean, "country": country,
    }
    return cleaned, errors, checks
