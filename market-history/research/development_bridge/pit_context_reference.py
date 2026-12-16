"""Offline, fail-closed reference for a subset of historical context features.

Source contract: ops/build_symbol_historical_context_mart.py at production
1626920da2e99d8904767baedd48ad97114fef39. No DB connection or production writes.
A caller must supply independently authenticated, complete version histories,
publication timestamps, and exchange sessions. This is not PIT certification.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from typing import Mapping

KST = timezone(timedelta(hours=9))


class PITBlocked(ValueError):
    """Required evidence missing or ambiguous."""


@dataclass(frozen=True)
class Observation:
    source: str
    symbol: str
    session: date
    available_at: datetime
    version_id: str
    vintage_verified: bool
    values: Mapping[str, float]


def aware(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def select_asof(rows, *, source, symbol, session, decision_at):
    candidates = [r for r in rows if (r.source, r.symbol, r.session) ==
                  (source, symbol, session)]
    if not aware(decision_at) or any(not aware(r.available_at) for r in candidates):
        raise PITBlocked(f"unknown time: {source}/{session}")
    visible = [r for r in candidates if r.available_at <= decision_at]
    if not visible:
        raise PITBlocked(f"missing as-of version: {source}/{session}")
    latest = max(r.available_at for r in visible)
    chosen = [r for r in visible if r.available_at == latest]
    if len(chosen) != 1:
        raise PITBlocked(f"ambiguous version: {source}/{session}")
    row = chosen[0]
    if row.vintage_verified is not True or not isinstance(row.version_id, str) or not row.version_id:
        raise PITBlocked(f"unverified version: {source}/{session}")
    return row


def number(row, name, *, positive=False, nonnegative=False):
    value = row.values.get(name)
    if (type(value) not in (int, float) or not isfinite(value)
            or (positive and value <= 0) or (nonnegative and value < 0)):
        raise PITBlocked(f"invalid {row.source}/{row.session}/{name}")
    return value


def build_context(rows, *, symbol, sessions, context_date, decision_at,
                  session_calendar_verified=False, version_history_verified=False):
    """Compute six features only, using 20 exact sessions and as-of versions.

    Missing credit/short data blocks this strict combined-feature contract;
    price-only models need a separate preregistered feature contract.
    Caller verification flags are prerequisites, not proof generated here.
    """
    if session_calendar_verified is not True or version_history_verified is not True:
        raise PITBlocked("unverified calendar or source-version history")
    if not aware(decision_at) or type(context_date) is not date:
        raise PITBlocked("unknown decision time/context date")
    if context_date > decision_at.astimezone(KST).date():
        raise PITBlocked("future context date")
    sessions = tuple(sessions)
    if (len(sessions) < 20 or any(type(s) is not date for s in sessions)
            or tuple(sorted(set(sessions))) != sessions or sessions[-1] != context_date):
        raise PITBlocked("invalid session sequence")
    rows = tuple(rows)
    def get(source, session):
        return select_asof(rows, source=source, symbol=symbol, session=session,
                           decision_at=decision_at)
    prices = [get("price", s) for s in sessions[-20:]]
    flows = [get("investor", s) for s in sessions[-5:]]
    credit = get("credit", context_date)
    short = get("short", context_date)
    closes = [number(r, "close", positive=True) for r in prices[-2:]]
    volumes = [number(r, "volume", nonnegative=True) for r in prices]
    avg = sum(volumes) / len(volumes)
    if avg <= 0:
        raise PITBlocked("zero average volume")
    features = {
        "ret_1d": closes[-1] / closes[-2] - 1,
        "volume_ratio_20d": volumes[-1] / avg,
        "foreign_net_qty_5d": sum(number(r, "foreign_net_qty") for r in flows),
        "institution_net_qty_5d": sum(number(r, "institution_net_qty") for r in flows),
        "credit_balance_rate": number(credit, "credit_balance_rate", nonnegative=True),
        "short_ratio": number(short, "short_ratio", nonnegative=True),
    }
    if not all(isfinite(v) for v in features.values()):
        raise PITBlocked("nonfinite derived feature")
    used = prices + flows + [credit, short]
    return {"features": features,
            "available_at": max(r.available_at.astimezone(timezone.utc) for r in used),
            "lineage": tuple((r.source, r.session.isoformat(), r.version_id) for r in used)}
