"""Parsing of money, counts, percentages, multiples and time periods from deck text.

Parsers return what the text states. They never estimate: a figure without a currency
symbol is flagged (`currency_assumed`) and a claim without a period is reported as
NOT DISCLOSED by the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
          "billion": 1e9}
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# Money amounts may also group thousands with spaces ("$640 000", including thin/no-break spaces after clean_text).
_MONEY_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?: \d{3})+(?![\d,])|\d+(?:\.\d+)?"
_SUFFIX = r"(?:k|thousand|mm|mn|million|m|bn|billion|b)"
# The number must be complete: never stop inside "640,000" (which would read it as $640) when a word follows without
# a space ("$640,000ARR"). A scale suffix counts only when it is not the start of a lowercase word ("$5 more", "$3 by").
MONEY_RE = re.compile(
    rf"(?P<cur>US\$|USD\s?|CA\$|A\$|\$|€|£|EUR\s?|GBP\s?)\s?(?P<num>{_MONEY_NUM})(?![\d]|[.,]\d)"
    rf"(?:\s?(?P<suffix>{_SUFFIX})(?-i:(?![a-z])))?(?!\s?%)",
    re.IGNORECASE)
_BARE_MONEY_RE = re.compile(
    rf"(?<![\w$.,])(?P<num>{_NUM})\s?(?P<suffix>k|mm|mn|m|bn|b|million|billion)\+?\s+"
    r"(?=(?:in\s+)?(?:ARR|MRR|revenue|sales|bookings|GMV|pipeline|contract|TCV|ACV)\b)", re.IGNORECASE)
PERCENT_RE = re.compile(rf"(?P<num>-?(?:{_NUM}))\s?%")
MULTIPLE_RE = re.compile(rf"(?<![\w.])(?P<num>{_NUM})\s?(?:x|×)(?![a-z])", re.IGNORECASE)
YEAR_RE = re.compile(r"(?<!\d)(?P<year>(?:19|20)\d{2})(?P<est>\s?[EeFfPp](?![a-z]))?(?!\d)")

_MONTHS = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t|tember)?|"
           r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_YEAR = r"(?:19|20)\d{2}"

PERIOD_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(rf"\bas (?:of|at) (?:(?:{_MONTHS})\.?\s+)?(?:\d{{1,2}},?\s+)?(?:Q[1-4]\s+)?{_YEAR}\b", re.I), "point_in_time"),
    (re.compile(rf"\b(?:Q[1-4]|H[12])\s?'?(?:{_YEAR}|\d{{2}})\b", re.I), "period"),
    (re.compile(rf"\bFY\s?'?(?:{_YEAR}|\d{{2}})\b", re.I), "period"),
    (re.compile(rf"\b(?:{_MONTHS})\.?\s+(?:\d{{1,2}},?\s+)?{_YEAR}\b", re.I), "point_in_time"),
    (re.compile(r"\b(?:LTM|TTM|trailing (?:twelve|12) months|(?:last|past) (?:twelve|12) months)\b", re.I), "period"),
    (re.compile(r"\bYTD\b|\byear[- ]to[- ]date\b", re.I), "period"),
    (re.compile(r"\b(?:last|past|previous|first) (?:\d{1,2}|three|six|nine|twelve|eighteen) (?:months|weeks|quarters|days)\b", re.I), "period"),
    (re.compile(rf"\b(?:in|during|for|since|through) {_YEAR}\b", re.I), "period"),
    (re.compile(r"\b(?:to date|since (?:launch|inception|founding)|cumulative(?:ly)?|all[- ]time|lifetime|in total)\b", re.I), "cumulative"),
    (re.compile(rf"(?<!\d)\b{_YEAR}\b(?!\s?[EeFf]\b)", re.I), "period"),
]
CUMULATIVE_RE = re.compile(r"\b(?:to date|since (?:launch|inception|founding)|cumulative(?:ly)?|all[- ]time|lifetime|in total|total)\b", re.I)
GROWTH_PERIOD_RE = re.compile(r"\b(?:YoY|y/y|year[- ]over[- ]year|MoM|m/m|month[- ]over[- ]month|QoQ|q/q|quarter[- ]over[- ]quarter|annually|per (?:month|year|quarter))\b", re.I)


@dataclass(frozen=True)
class Money:
    value: float
    text: str
    start: int
    end: int
    currency_assumed: bool = False


@dataclass(frozen=True)
class Number:
    value: float
    text: str
    start: int
    end: int


def _to_float(num: str, suffix: str | None) -> float:
    value = float(num.replace(",", "").replace(" ", ""))
    if suffix:
        value *= _SCALE.get(suffix.lower(), 1.0)
    return value


def find_money(text: str) -> list[Money]:
    found: list[Money] = []
    for match in MONEY_RE.finditer(text):
        suffix = match.group("suffix")
        # "$5 m" is fine but "$5 more" is not: the suffix regex already stops at word boundaries.
        found.append(Money(_to_float(match.group("num"), suffix), match.group(0).strip(), match.start(), match.end()))
    for match in _BARE_MONEY_RE.finditer(text):
        if any(m.start <= match.start() < m.end for m in found):
            continue
        found.append(Money(_to_float(match.group("num"), match.group("suffix")), match.group(0).strip(),
                           match.start(), match.end(), currency_assumed=True))
    return sorted(found, key=lambda m: m.start)


def find_percents(text: str) -> list[Number]:
    return [Number(float(m.group("num").replace(",", "")), m.group(0), m.start(), m.end()) for m in PERCENT_RE.finditer(text)]


def find_multiples(text: str) -> list[Number]:
    return [Number(float(m.group("num").replace(",", "")), m.group(0), m.start(), m.end()) for m in MULTIPLE_RE.finditer(text)]


_WORD_NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                             "fifteen sixteen seventeen eighteen nineteen twenty".split())}
_WORD_NUMBERS.update({"thirty": 30, "forty": 40, "fifty": 50, "a dozen": 12, "dozens of": 24})
_WORD_NUMBER_RE = re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, _WORD_NUMBERS), key=len, reverse=True)) + r")\b(?=\s+[a-zA-Z])", re.I)


def find_count(text: str, noun_pattern: str, max_gap_words: int = 3) -> Number | None:
    """The count stated for a noun phrase: '135 paying customers', 'over 1,200 registered users', 'Customers: 14'."""
    text = _WORD_NUMBER_RE.sub(lambda m: str(_WORD_NUMBERS[m.group(0).lower()]), text)
    gap = rf"(?:[\w&/-]+\s+){{0,{max_gap_words}}}"
    before = re.compile(
        rf"(?<![\w$€£.,])(?P<num>{_NUM})\s?(?P<suffix>k|m|thousand|million)?\+?\s+{gap}(?:{noun_pattern})", re.I)
    for match in before.finditer(text):
        tail = text[match.end("num"): match.end("num") + 2]
        if tail.startswith("%") or re.match(r"\s?[xX×](?![a-z])", tail):
            continue
        prefix = text[max(0, match.start() - 1): match.start()]
        if prefix in {"$", "€", "£"}:
            continue
        return Number(_to_float(match.group("num"), match.group("suffix")), match.group(0), match.start(), match.end())
    after = re.compile(rf"(?:{noun_pattern})\s*(?::|\||-|=|of)\s*(?P<num>{_NUM})\s?(?P<suffix>k|m|thousand|million)?\+?(?![\d%$])", re.I)
    match = after.search(text)
    if match:
        return Number(_to_float(match.group("num"), match.group("suffix")), match.group(0), match.start(), match.end())
    return None


def find_period(text: str) -> tuple[str | None, str]:
    """Return (period text, basis) where basis is point_in_time | period | cumulative | not_disclosed."""
    for pattern, basis in PERIOD_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(0).strip(), basis
    return None, "not_disclosed"


def years_in(text: str) -> list[tuple[int, bool]]:
    """(year, marked_as_estimate) pairs found in text."""
    return [(int(m.group("year")), bool(m.group("est"))) for m in YEAR_RE.finditer(text)]


def fmt_money(value: float | None) -> str:
    if value is None:
        return "NOT DISCLOSED"
    sign = "-" if value < 0 else ""
    value = abs(value)
    for scale, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= scale:
            digits = 2 if suffix != "K" and value < scale * 10 else 1 if suffix != "K" else 0
            text = f"{value / scale:.{digits}f}"
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return f"{sign}${text}{suffix}"
    return f"{sign}${value:,.0f}"


def fmt_count(value: float | None) -> str:
    if value is None:
        return "NOT DISCLOSED"
    return f"{value:,.0f}" if float(value).is_integer() or value >= 100 else f"{value:,.1f}"


def fmt_pct(value: float | None, digits: int = 0) -> str:
    if value is None:
        return "NOT DISCLOSED"
    return f"{value:.{digits}f}%"
