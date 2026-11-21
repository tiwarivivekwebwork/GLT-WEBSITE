"""Single source of truth for prices (INR, per page). Used by the API, the checkout and the chatbot knowledge base."""
CURRENCY = "INR"
SYMBOL = "₹"
ADVOCATE_SHARE = 0.70  # advocates keep 70 % of every certification fee

SERVICES = {
    "ai": {
        "label": "AI Translation",
        "per_page": 49,
        "blurb": "Instant machine translation of the whole document, same format and layout.",
    },
    "certified": {
        "label": "Certified Translation",
        "per_page": 399,
        "blurb": "Reviewed by a verified professional, with a signed certificate of accuracy.",
    },
    "court_certified": {
        "label": "Court-Certified Translation",
        "per_page": 799,
        "blurb": "Prepared for court and government submission, reviewed and certified by a verified professional.",
    },
    "advocate_translator": {
        "label": "Advocate Translator",
        "per_page": 1299,
        "blurb": "Your document is personally translated and attested by a verified advocate-translator.",
    },
}
CERTIFICATION_TYPES = ("certified", "court_certified", "advocate_translator")


def label(kind: str) -> str:
    return SERVICES.get(kind, {}).get("label", kind)


# ---------- dynamic pricing ----------
# AI price follows how hard the text is (simple text costs the AI less, so it costs the customer less; dense legal text costs more).
# Professional prices are a fixed per-page rate because a person does the work. Urgency (delivery speed) multiplies every service.
COMPLEXITY = {  # multiplier on the AI per-page price
    "simple": {"label": "Simple", "blurb": "Plain everyday text · lower price", "multiplier_ai": 0.8},
    "standard": {"label": "Standard", "blurb": "Typical business or legal text", "multiplier_ai": 1.0},
    "complex": {"label": "Complex", "blurb": "Dense legal language · extra processing", "multiplier_ai": 1.4},
}
URGENCY = {
    "normal": {"label": "Normal", "blurb": "Standard delivery", "multiplier": 1.0},
    "urgent": {"label": "Urgent", "blurb": "Delivered faster · +50%", "multiplier": 1.5},
    "express": {"label": "Express", "blurb": "Fastest delivery · +100%", "multiplier": 2.0},
}
DEFAULT_COMPLEXITY, DEFAULT_URGENCY = "standard", "normal"
URGENCY_RANK = {"express": 0, "urgent": 1, "normal": 2}  # most urgent first on the job board
# Promised delivery time in hours, per service and urgency (AI work is automatic: urgency buys queue priority instead).
DELIVERY_HOURS = {
    "certified": {"normal": 72, "urgent": 24, "express": 12},
    "court_certified": {"normal": 96, "urgent": 36, "express": 12},
    "advocate_translator": {"normal": 120, "urgent": 48, "express": 24},
}
AI_DELIVERY = {"normal": "Usually within minutes", "urgent": "Priority processing", "express": "Top-priority processing"}


def valid_urgency(value: str | None) -> str:
    return value if value in URGENCY else DEFAULT_URGENCY


def valid_complexity(value: str | None) -> str:
    return value if value in COMPLEXITY else DEFAULT_COMPLEXITY


def _round(x: float) -> int:
    return int(x + 0.5 + 1e-9)  # half-up (Python's round() is banker's rounding: 598.5 would become 598)


def delivery_hours(kind: str, urgency: str = DEFAULT_URGENCY) -> int | None:
    return DELIVERY_HOURS.get(kind, {}).get(valid_urgency(urgency))


def delivery_label(kind: str, urgency: str = DEFAULT_URGENCY) -> str:
    urgency = valid_urgency(urgency)
    hours = delivery_hours(kind, urgency)
    if hours is None:
        return AI_DELIVERY[urgency]
    return f"Within {hours} hours" if hours < 48 else f"Within {round(hours / 24)} days"


def per_page_price(kind: str, complexity: str = DEFAULT_COMPLEXITY, urgency: str = DEFAULT_URGENCY) -> int:
    base = SERVICES[kind]["per_page"]
    cm = COMPLEXITY[valid_complexity(complexity)]["multiplier_ai"] if kind == "ai" else 1.0
    return _round(base * cm * URGENCY[valid_urgency(urgency)]["multiplier"])


def quote(kind: str, pages: int, complexity: str = DEFAULT_COMPLEXITY, urgency: str = DEFAULT_URGENCY) -> int:
    return per_page_price(kind, complexity, urgency) * max(1, int(pages or 1))


def breakdown(kind: str, pages: int, complexity: str = DEFAULT_COMPLEXITY, urgency: str = DEFAULT_URGENCY) -> dict:
    """Everything behind a price, so the customer can see why it is what it is (the server is the only place prices are decided)."""
    complexity, urgency = valid_complexity(complexity), valid_urgency(urgency)
    pages = max(1, int(pages or 1))
    return {
        "service": kind, "label": label(kind), "pages": pages, "base_per_page": SERVICES[kind]["per_page"],
        "complexity": complexity, "complexity_multiplier": COMPLEXITY[complexity]["multiplier_ai"] if kind == "ai" else 1.0,
        "urgency": urgency, "urgency_multiplier": URGENCY[urgency]["multiplier"],
        "per_page": per_page_price(kind, complexity, urgency), "total": quote(kind, pages, complexity, urgency),
        "delivery": delivery_label(kind, urgency), "delivery_hours": delivery_hours(kind, urgency),
    }


def certification_quotes(pages: int) -> dict:
    """{service: {urgency: breakdown}} for the three professional services."""
    return {k: {u: breakdown(k, pages, urgency=u) for u in URGENCY} for k in CERTIFICATION_TYPES}


def advocate_payout(amount: int) -> int:
    return int(round(amount * ADVOCATE_SHARE))


def catalogue() -> dict:
    return {
        "currency": CURRENCY,
        "symbol": SYMBOL,
        "advocate_share": ADVOCATE_SHARE,
        "services": [{"id": k, **v} for k, v in SERVICES.items()],
        "urgency": [{"id": k, **v} for k, v in URGENCY.items()],
        "complexity": [{"id": k, **v} for k, v in COMPLEXITY.items()],
        "delivery": {k: {u: delivery_label(k, u) for u in URGENCY} for k in SERVICES},
    }


# The three professional user types (they replace the single "Advocate" login). Internally these accounts have
# role="advocate" and a `provider_type`; accounts created before this change default to Advocate Translator.
PROVIDER_TYPES = {
    "certified": {"label": "Certified Translator", "blurb": "Review AI translations and issue certificates of accuracy.", "jobs": ["certified"]},
    "court_certified": {"label": "Court Certified Translator", "blurb": "Certify translations for courts, tribunals and authorities.", "jobs": ["court_certified"]},
    # Advocate Translators are enrolled advocates: they may take every kind of job and also use the legal-practice tools.
    "advocate_translator": {"label": "Advocate Translator", "blurb": "Translate and attest documents personally; use case, lead and drafting tools.", "jobs": ["certified", "court_certified", "advocate_translator"]},
}
DEFAULT_PROVIDER = "advocate_translator"


def provider_of(user: dict) -> str:
    return user.get("provider_type") or DEFAULT_PROVIDER


def eligible_jobs(user: dict) -> list[str]:
    return PROVIDER_TYPES[provider_of(user)]["jobs"]
