"""Component 4: resolve relative deadlines (Python only)."""


"""
components/deadline_resolution.py
Component 4: convert deadline expressions into real calendar dates.

PYTHON ONLY. No LLM is used here, so dates are never guessed or invented.

Rules:
  - No deadline mentioned            -> UNSPECIFIED
  - Clear expression ("tomorrow")    -> RESOLVED  (original text is kept too)
  - Vague / unknown ("soon", "ASAP") -> NEEDS_REVIEW (no date invented)

Conventions (change them here if your team uses different ones):
  - "Monday"            : the next Monday AFTER the reference date
  - "this Friday"       : the next Friday ON or after the reference date
  - "next Friday"       : Friday of NEXT work week
  - "end of this week"  : Friday of the current work week
  - "end of next week"  : Friday of next work week
  - Work week = Monday to Friday. On a Saturday or Sunday, the "current"
    work week is the one starting the following Monday.
  - "EOD" does not change the date; it only sets is_eod=True.
"""

import re
from calendar import monthrange
from datetime import date, timedelta
from typing import Optional

from schemas import DeadlineStatus, ResolvedDeadline


# ---------------------------------------------------------------------
# Lookup tables
# ---------------------------------------------------------------------

WEEKDAY_INDEX = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

MONTH_INDEX = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}

_MONTH_RE = "|".join(sorted(MONTH_INDEX, key=len, reverse=True))
_WEEKDAY_RE = r"mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?"

_EOD_RE = re.compile(r"\b(eod|cob|end of day|close of business)\b")
_FILLER_RE = re.compile(r"\b(by|on|the|till|until|at|morning|afternoon|evening|night)\b")

VAGUE_WORDS = [
    "soon", "asap", "later", "sometime", "eventually", "whenever", "when possible",
    "next week", "this week", "next month", "tbd", "unclear", "no deadline",
]


# ---------------------------------------------------------------------
# Small date helpers
# ---------------------------------------------------------------------

def _work_week_start(ref: date) -> date:
    """Monday of the current work week. On Sat/Sun, the coming Monday."""
    if ref.weekday() <= 4:
        return ref - timedelta(days=ref.weekday())
    return ref + timedelta(days=7 - ref.weekday())


def _next_weekday_after(ref: date, weekday: int) -> date:
    """Next given weekday strictly AFTER ref (1 to 7 days ahead)."""
    days_ahead = (weekday - ref.weekday()) % 7
    return ref + timedelta(days=days_ahead or 7)


def _weekday_on_or_after(ref: date, weekday: int) -> date:
    """Next given weekday ON or after ref (0 to 6 days ahead)."""
    return ref + timedelta(days=(weekday - ref.weekday()) % 7)


def _result(original, resolved, is_eod=False, note=None) -> ResolvedDeadline:
    return ResolvedDeadline(
        original_expression=original,
        resolved_date=resolved,
        status=DeadlineStatus.RESOLVED,
        is_eod=is_eod,
        note=note,
    )


def _review(original, is_eod=False, note=None) -> ResolvedDeadline:
    return ResolvedDeadline(
        original_expression=original,
        resolved_date=None,
        status=DeadlineStatus.NEEDS_REVIEW,
        is_eod=is_eod,
        note=note,
    )


# ---------------------------------------------------------------------
# Main function
# ---------------------------------------------------------------------

def resolve(expression: Optional[str], reference_date: date) -> ResolvedDeadline:
    """Convert one deadline expression into a ResolvedDeadline."""

    # 1. Nothing mentioned
    if expression is None or not expression.strip() or expression.strip().lower() in {
        "none", "null", "n/a", "na", "unspecified", "no deadline"
    }:
        return ResolvedDeadline(
            original_expression=None,
            status=DeadlineStatus.UNSPECIFIED,
            note="No deadline was mentioned.",
        )

    original = expression.strip()

    # 2. Clean the text
    text = original.lower()
    text = re.sub(r"[^\w\s\-/]", " ", text)           # remove punctuation
    is_eod = bool(_EOD_RE.search(text))
    text = _EOD_RE.sub(" ", text)                      # remove EOD words
    text = _FILLER_RE.sub(" ", text)                   # remove by / on / the ...
    text = " ".join(text.split())

    # Only "EOD" was said -> today
    if not text and is_eod:
        return _result(original, reference_date, is_eod=True, note="Interpreted 'EOD' as today.")

    # 3. Simple relative days
    if text in {"today", "tonight"}:
        return _result(original, reference_date, is_eod)

    if text in {"tomorrow", "tmrw", "tmr"}:
        return _result(original, reference_date + timedelta(days=1), is_eod)

    if text == "day after tomorrow":
        return _result(original, reference_date + timedelta(days=2), is_eod)

    m = re.fullmatch(r"in (\d+) (day|days|week|weeks)", text)
    if m:
        n = int(m.group(1)) * (7 if m.group(2).startswith("week") else 1)
        return _result(original, reference_date + timedelta(days=n), is_eod)

    # 4. End of week / month
    if text in {"end of week", "end of this week", "eow"}:
        friday = _work_week_start(reference_date) + timedelta(days=4)
        note = None
        if reference_date.weekday() >= 5:
            note = "Reference date is a weekend, so 'this week' means the coming work week."
        return _result(original, friday, is_eod, note)

    if text == "end of next week":
        friday = _work_week_start(reference_date) + timedelta(days=11)
        return _result(original, friday, is_eod)

    if text in {"end of month", "end of this month", "eom"}:
        last_day = monthrange(reference_date.year, reference_date.month)[1]
        return _result(original, date(reference_date.year, reference_date.month, last_day), is_eod)

    # 5. Weekday names: "monday", "this friday", "next friday"
    m = re.fullmatch(rf"(?:(next|this)\s+)?({_WEEKDAY_RE})", text)
    if m:
        qualifier, day_text = m.group(1), m.group(2)
        weekday = WEEKDAY_INDEX[day_text[:3]]

        if qualifier == "next":
            resolved = _work_week_start(reference_date) + timedelta(days=7 + weekday)
            note = f"'next {day_text}' interpreted as {day_text} of next work week."
        elif qualifier == "this":
            resolved = _weekday_on_or_after(reference_date, weekday)
            note = None
        else:
            resolved = _next_weekday_after(reference_date, weekday)
            note = None
        return _result(original, resolved, is_eod, note)

    # 6. Explicit dates
    resolved = _parse_explicit_date(text, reference_date)
    if resolved:
        return _result(original, resolved, is_eod)

    # 7. Vague or unknown -> never invent a date
    if any(word in text for word in VAGUE_WORDS):
        return _review(original, is_eod, "Deadline is too vague to convert into a date. Please review.")

    return _review(original, is_eod, "Could not understand this deadline expression. Please review.")


def _parse_explicit_date(text: str, ref: date) -> Optional[date]:
    """Handle '2026-12-15', '15 dec', 'december 15th', '15 december 2027'."""
    day = month = year = None

    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})(?:\s+(\d{{4}}))?", text)
        if m:
            day, month = int(m.group(1)), MONTH_INDEX[m.group(2)]
            year = int(m.group(3)) if m.group(3) else None
        else:
            m = re.fullmatch(rf"({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s+(\d{{4}}))?", text)
            if m:
                month, day = MONTH_INDEX[m.group(1)], int(m.group(2))
                year = int(m.group(3)) if m.group(3) else None

    if day is None:
        return None

    try:
        if year is None:
            year = ref.year
            result = date(year, month, day)
            if result < ref:                      # no year given and already passed -> next year
                result = date(year + 1, month, day)
            return result
        return date(year, month, day)
    except ValueError:                            # e.g. 31 Feb
        return None


# ---------------------------------------------------------------------
# Self-test:  python -m components.deadline_resolution
# ---------------------------------------------------------------------

if __name__ == "__main__":
    TODAY = date(2026, 12, 5)  # Saturday

    # Example from the assignment (reference 10 Dec 2026)
    assert resolve("Tomorrow", date(2026, 12, 10)).resolved_date == date(2026, 12, 11)

    tests = [
        "tomorrow EOD", "Tomorrow", "today", "EOD", "day after tomorrow",
        "Monday", "by Monday", "Friday", "this Friday", "next Friday",
        "end of this week", "End of week", "end of next week", "end of month",
        "in 3 days", "in 2 weeks", "15 Dec", "December 20th", "2026-12-31", "1 Jan",
        "soon", "ASAP", "next week", "sometime later", "after the audit",
        None, "",
    ]

    print(f"Reference date: {TODAY.strftime('%A, %d %B %Y')}\n")
    print(f"{'Expression':22} {'Resolved date':22} {'Status':13} EOD  Note")
    print("-" * 100)
    for expr in tests:
        r = resolve(expr, TODAY)
        d = r.resolved_date.strftime("%a %d %b %Y") if r.resolved_date else "-"
        print(f"{str(expr):22} {d:22} {r.status.value:13} {'yes' if r.is_eod else '-':4} {r.note or ''}")