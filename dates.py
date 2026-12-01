"""Parsing and formatting of deadlines, in plain local time.

Accepts natural language ("friday", "tomorrow 5pm", "in 2 hours", "18/09",
French works too) plus shorthands like 2h / 3d / 1w.
"""
import re
from datetime import datetime, timedelta

import dateparser

DT_FMT = "%Y-%m-%d %H:%M"
DEFAULT_HOUR = 9  # used when the user gives a date without a time

_SHORTHAND = re.compile(r"^\s*(\d+)\s*([hdw])\s*$", re.IGNORECASE)
_NO_DUE = {"", "-", "skip", "none", "no", "aucune", "non"}


def parse_due(text: str) -> datetime | None:
    """Returns a due datetime, None for 'no deadline', raises ValueError if unparseable."""
    raw = text.strip()
    if raw.lower() in _NO_DUE:
        return None

    now = datetime.now().replace(second=0, microsecond=0)

    m = _SHORTHAND.match(raw)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        delta = {"h": timedelta(hours=n), "d": timedelta(days=n), "w": timedelta(weeks=n)}
        return now + delta[unit]

    dt = dateparser.parse(
        raw,
        languages=["en", "fr"],
        settings={
            "PREFER_DATES_FROM": "future",
            "DATE_ORDER": "DMY",
            "RELATIVE_BASE": now,
        },
    )
    if dt is None:
        raise ValueError(f"Could not understand the date: {raw!r}")
    dt = dt.replace(second=0, microsecond=0)
    # When the input has no time part, dateparser yields midnight (weekday
    # names, explicit dates) or the current time ("tomorrow"); default to a
    # fixed morning hour instead.
    no_time_given = not re.search(r"\d\s*(h|:|am|pm|min)", raw, re.I)
    if no_time_given and dt.time() in (datetime.min.time(), now.time()):
        dt = dt.replace(hour=DEFAULT_HOUR, minute=0)
    return dt


def parse_stored(due_at: str) -> datetime:
    return datetime.strptime(due_at, DT_FMT)


def fmt_due(due_at: str | None) -> str:
    """'Fri 18 Jul 09:00 (in 2d)' or 'no deadline'."""
    if not due_at:
        return "no deadline"
    dt = parse_stored(due_at)
    return f"{dt.strftime('%a %d %b %H:%M')} ({fmt_delta(dt)})"


def fmt_delta(dt: datetime) -> str:
    seconds = (dt - datetime.now()).total_seconds()
    late = seconds < 0
    seconds = abs(seconds)
    if seconds >= 86400:
        amount = f"{int(seconds // 86400)}d"
    elif seconds >= 3600:
        amount = f"{int(seconds // 3600)}h"
    else:
        amount = f"{max(1, int(seconds // 60))}min"
    return f"{amount} overdue" if late else f"in {amount}"
