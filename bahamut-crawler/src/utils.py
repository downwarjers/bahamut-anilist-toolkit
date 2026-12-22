from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from urllib.parse import urlparse

from .models import FuzzyDate


def to_date(d_obj: FuzzyDate | None, maximize: bool = False) -> date | None:
    if not d_obj or not d_obj.year:
        return None
    year = d_obj.year
    if maximize:
        month = d_obj.month or 12
        day = d_obj.day or calendar.monthrange(year, month)[1]
    else:
        month = d_obj.month or 1
        day = d_obj.day or 1
    try:
        return date(year, month, day)
    except ValueError:
        return None


def date_to_int(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def get_fuzzy_date_range(
    d_obj: FuzzyDate | None, tolerance_days: int
) -> tuple[int, int] | None:
    target = to_date(d_obj)
    if not target:
        return None
    min_d = target - timedelta(days=tolerance_days)
    max_d = target + timedelta(days=tolerance_days)
    return date_to_int(min_d), date_to_int(max_d)


def is_date_close_enough(
    target_obj: FuzzyDate | None,
    check_obj: FuzzyDate | None,
    tolerance_days: int = 2,
) -> bool:
    target = to_date(target_obj)
    check = to_date(check_obj)
    if not target or not check:
        return False
    return abs((target - check).days) <= tolerance_days


def parse_date_str(s: str | None) -> FuzzyDate | None:
    if not s or not isinstance(s, str):
        return None
    match = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if match:
        return FuzzyDate(
            year=int(match.group(1)),
            month=int(match.group(2)),
            day=int(match.group(3)),
        )
    return None


def extract_domain(raw_url: str | None) -> str:
    if not raw_url:
        return ""
    try:
        parsed = urlparse(raw_url if "://" in raw_url else f"https://{raw_url}")
        host = (parsed.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""
