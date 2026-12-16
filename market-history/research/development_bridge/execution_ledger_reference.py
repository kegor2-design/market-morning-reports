"""Offline single-position execution accounting, not a portfolio simulator."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class Fill:
    event_id: str
    at: datetime
    side: str
    qty: int
    price: Decimal
    fee: Decimal
    tax: Decimal


def amount(x, positive=False):
    if not isinstance(x, Decimal) or not x.is_finite() or x < 0 or (positive and x == 0):
        raise ValueError('invalid monetary input')
    return x


def aware(x):
    return isinstance(x, datetime) and x.utcoffset() is not None


def account(fills, *, mark_at=None, mark_price=None):
    """Long-only ledger; require actual explicit fees and tax for every fill.

    Return marked P&L divided by total gross buys, not portfolio return/MDD.
    Residual inventory is marked, not treated as liquidated; no future exit
    cost is assumed. Caller authenticates source, ordering and mark evidence.
    """
    cash = Decimal(0)
    gross_buys = Decimal(0)
    qty = 0
    seen = set()
    last = None
    for f in fills:
        if (not isinstance(f.event_id, str) or not f.event_id or f.event_id in seen
                or not aware(f.at) or (last is not None and f.at < last)
                or type(f.qty) is not int or f.qty <= 0 or f.side not in ('BUY', 'SELL')):
            raise ValueError('invalid fill sequence')
        seen.add(f.event_id)
        last = f.at
        value = amount(f.price, positive=True) * f.qty
        charges = amount(f.fee) + amount(f.tax)
        if f.side == 'BUY':
            gross_buys += value
            cash -= value + charges
            qty += f.qty
        else:
            if f.qty > qty:
                raise ValueError('oversold inventory')
            cash += value - charges
            qty -= f.qty
    if gross_buys == 0:
        raise ValueError('no executed entry; no return')
    if qty:
        if not aware(mark_at) or mark_at < last:
            raise ValueError('residual inventory requires valid terminal mark')
        inventory = amount(mark_price, positive=True) * qty
    else:
        inventory = Decimal(0)
    pnl = cash + inventory
    return {'cash_delta': cash, 'remaining_qty': qty, 'inventory_value': inventory,
            'pnl': pnl, 'return_on_gross_buys': pnl / gross_buys,
            'status': 'OPEN_MARKED' if qty else 'CLOSED'}
