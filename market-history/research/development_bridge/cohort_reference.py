"""Fixed offline intended-order cohort accounting; not a portfolio backtest."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from execution_ledger_reference import account, amount, aware


@dataclass(frozen=True)
class Intent:
    order_id: str
    decision_at: datetime
    requested_qty: int
    reference_price: Decimal
    fills: tuple
    terminal_status: str
    mark_at: datetime | None = None
    mark_price: Decimal | None = None


def evaluate(intents, *, cutoff):
    """Evaluate a frozen, complete intended-order cohort with explicit costs.

    No-fill orders stay in denominator. Reject ambiguous or inconsistent data.
    The caller must verify cohort completeness, source rights and PIT before use.
    Gross intended notional is not capital; never label output portfolio return.
    """
    if not aware(cutoff) or not isinstance(intents, (tuple, list)) or not 1 <= len(intents) <= 10000:
        raise ValueError('invalid cohort or cutoff')
    ids, events = set(), set()
    zero = Decimal(0)
    intended = bought = pnl = fees = taxes = residual = zero
    counts = dict(no_fill=0, full_entry=0, partial_entry=0, open_marked=0, closed=0)
    for i in intents:
        if (not isinstance(i, Intent) or not isinstance(i.order_id, str) or not i.order_id
                or i.order_id in ids or not aware(i.decision_at) or i.decision_at > cutoff
                or type(i.requested_qty) is not int or i.requested_qty <= 0
                or not isinstance(i.fills, tuple) or len(i.fills) > 1000
                or i.terminal_status not in ('NO_FILL', 'FILLED', 'PARTIAL')):
            raise ValueError('invalid intent')
        ids.add(i.order_id)
        intended += i.requested_qty * amount(i.reference_price, positive=True)
        if not i.fills:
            if i.terminal_status != 'NO_FILL' or i.mark_at is not None or i.mark_price is not None:
                raise ValueError('unresolved no-fill intent')
            counts['no_fill'] += 1
            continue
        buy_qty = 0
        for f in i.fills:
            if (not aware(f.at) or not i.decision_at <= f.at <= cutoff
                    or f.event_id in events):
                raise ValueError('out-of-window or duplicate fill')
            events.add(f.event_id)
            if f.side == 'BUY':
                buy_qty += f.qty
                bought += f.qty * amount(f.price, positive=True)
            fees += amount(f.fee)
            taxes += amount(f.tax)
        if not 0 < buy_qty <= i.requested_qty:
            raise ValueError('entry quantity mismatch')
        expected = 'FILLED' if buy_qty == i.requested_qty else 'PARTIAL'
        if i.terminal_status != expected:
            raise ValueError('entry status mismatch')
        counts['full_entry' if expected == 'FILLED' else 'partial_entry'] += 1
        if i.mark_at is not None and (not aware(i.mark_at) or i.mark_at != cutoff):
            raise ValueError('mark must match cohort cutoff')
        r = account(i.fills, mark_at=i.mark_at, mark_price=i.mark_price)
        pnl += r['pnl']
        residual += r['inventory_value']
        counts['open_marked' if r['status'] == 'OPEN_MARKED' else 'closed'] += 1
    return dict(intent_count=len(intents), **counts, intended_notional=intended,
                executed_buy_notional=bought, net_marked_pnl=pnl, fees=fees, taxes=taxes,
                residual_inventory_value=residual,
                pnl_per_intended_notional=pnl / intended,
                pnl_per_executed_buy_notional=pnl / bought if bought else None,
                portfolio_return=None, max_drawdown=None,
                classification='DIAGNOSTIC_NOT_STRATEGY_VALIDATION')
