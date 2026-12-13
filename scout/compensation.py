"""Parse a single advertised pay range, preserving unusable disclosures."""

import math
import re

FACTORS = {
    "hour": 2080,
    "hourly": 2080,
    "hr": 2080,
    "daily": 260,
    "day": 260,
    "monthly": 12,
    "month": 12,
    "mo": 12,
    "pm": 12,
    "year": 1,
    "annual": 1,
    "annually": 1,
    "annum": 1,
    "pa": 1,
    "yearly": 1,
    "yr": 1,
    "weekly": 52,
    "week": 52,
    "wk": 52,
}
CURRENCY = r"(?:USD|GBP|EUR|INR|CAD|AUD|Rs\.?|[$£€₹])"
NUMBER = r"(?:\d{1,3}(?:,\d{2})*,\d{3}(?:,\d{3})*|\d+)(?:\.\d+)?"
UNIT = r"(?:l\.?\s*p\.?\s*a\.?|lakhs?|lacs?|crores?|cr|k|l)\b"
PERIOD = (
    r"(?:(?:/|per\b|an?\b)\s*)?(?:hourly|hour|hr|day|daily|monthly|month|mo|"
    r"yearly|year|yr|annually|annual|annum|week|weekly|wk|p\.?\s*[am]\.?)\b"
)
PAY = re.compile(
    rf"(?<!\w)(?<!\d[.,])(?:(?P<c1>{CURRENCY})\s*)?(?P<a>{NUMBER})(?!\d|,\d)\s*(?P<u1>{UNIT})?"
    rf"(?:\s*(?:[-–—]|to\b)\s*(?P<c2>{CURRENCY})?\s*(?P<b>{NUMBER})(?!\d|,\d)\s*(?P<u2>{UNIT})?)?"
    rf"\s*(?:/-\s*)?(?P<period>{PERIOD})?",
    re.I,
)
LABEL = re.compile(
    r"\b(?:salary|pay|wages?|ctc|compensation|package|remuneration|base)\b[\s:=₹$-]*(?:of|is|up to|from|range)?[\s:=-]*$",
    re.I,
)
EXCLUDE = re.compile(
    r"\b(?:bonus|incentive|allowance|reimbursement|revenue|budget|sales target|equity|investment|assets|funding|turnover|valuation|manages|raised|portfolio)\b[\s:=-]*(?:of|is|over|up to|of up to)?\s*$",
    re.I,
)


def _clean(unit):
    return re.sub(r"[.\s]", "", unit or "").lower()


def _scale(unit):
    if unit == "k":
        return 1000
    if unit.startswith("cr"):
        return 10_000_000
    return 100_000 if unit else 1


def _currency(symbol, default):
    if not symbol:
        return None
    return {
        "$": default if default in ("CAD", "AUD") else "USD",
        "₹": "INR",
        "RS": "INR",
        "£": "GBP",
        "€": "EUR",
    }.get(symbol.rstrip(".").upper(), symbol.upper())


def _text_pay(text, default, quote=None):
    uncertain = None
    matches = list(PAY.finditer(text))
    if quote and quote in text:
        start = text.index(quote)
        matches.sort(
            key=lambda m: not (m.start() < start + len(quote) and m.end() > start)
        )
    for match in matches:
        prefix = text[: match.start()].rstrip()
        suffix = text[match.end() :].lstrip()
        if EXCLUDE.search(prefix) or re.match(
            r"(?:sign[- ]on\s+)?(?:bonus|allowance|incentive)\b", suffix, re.I
        ):
            continue
        u1, u2 = map(_clean, match.group("u1", "u2"))
        units = {u1, u2} - {""}
        indian = bool(units - {"k"})
        currencies = {_currency(c, default) for c in match.group("c1", "c2")} - {None}
        if indian:
            currencies.add("INR")
        period = _clean(
            re.sub(r"^(?:/|per\b|an?\b)", "", match["period"] or "", flags=re.I)
        )
        labelled = LABEL.search(prefix)
        if not (currencies or (units and period) or labelled):
            continue
        if re.match(
            r"(?:%|(?:years?|yrs?|months?|days?|employees|people|users|customers|clients|downloads|members|transactions|million|billion|trillion|mn|bn|revenue|sales|portfolio|funding)\b)",
            suffix,
            re.I,
        ):
            continue
        low = float(match["a"].replace(",", ""))
        high = float(match["b"].replace(",", "")) if match["b"] else low
        context = re.search(
            r"\b(annual(?:ly)?|yearly|monthly|hourly|weekly|daily)\b[^.]{0,18}$",
            prefix,
            re.I,
        )
        if not period and context and (labelled or currencies):
            period = context[1].lower()
        if (
            not currencies
            and not units
            and (not period or (period in ("year", "yr") and low < 100))
        ):
            continue
        if len(currencies) > 1 or (
            "lpa" in units and period and FACTORS.get(period) != 1
        ):
            uncertain = (None, None, "", default)
            continue
        if not period and (
            "lpa" in units
            or (
                (indian or ("INR" in currencies and low >= 100000))
                and (
                    re.search(r"\bctc\b", prefix[-25:], re.I)
                    or re.match(r"ctc\b", suffix, re.I)
                )
            )
        ):
            period = "annual"
        if not period:
            # A lone monetary figure may describe the employer or a benefit.
            if not (
                labelled
                or match["b"]
                or units
                or quote
                and quote in text
                and match["a"] in quote
            ):
                continue
            uncertain = (None, None, "", default)
            continue
        # Share a trailing scale in 8–12 LPA and 50–60k, never in 50000–60k.
        low *= _scale(u1 or (u2 if low < 1000 else ""))
        high *= _scale(u2 or (u1 if high < 1000 or not match["b"] else ""))
        return low, high, period, next(iter(currencies), default)
    return uncertain


def pay(p, quote, target, fx):
    """Return (disclosed, annual midpoint). Predicted numbers never count."""
    low, high, period, source = p.low, p.high, p.period.lower(), p.currency
    if p.salary_predicted or (low is None and high is None):
        # Parse the entire snippet so a model quote cannot truncate a range,
        # remove a bonus qualifier or introduce pay absent from the ad.
        parsed = _text_pay(p.description, source, quote) or _text_pay(p.title, source)
        if not parsed:
            return False, None
        low, high, period, source = parsed
    nums = [x for x in (low, high) if x is not None]
    if not nums or min(nums) <= 0 or nums[0] > nums[-1] or period not in FACTORS:
        return True, None
    value = sum(nums) / len(nums) * FACTORS[period]
    if source != target:
        if not fx.get(source, 0) > 0 or not fx.get(target, 0) > 0:
            return True, None
        value *= fx[target] / fx[source]
    if not math.isfinite(value) or not 0.01 <= value < 1e10:
        return True, None
    return True, round(value, 2)
