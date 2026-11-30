"""Is a fee commercially viable for this client? (Module 1, Lesson 4 of the course repository.)

The test: a fee is repaid only out of the margin on revenue the engagement adds, so the engagement
must add roughly fee / incremental_contribution_margin of revenue each month just to pay for itself.
That figure is compared with the client's recent monthly revenue to give a required lift.

If the client's incremental contribution margin is not supplied, gross margin from the orders file is
used and the result is labelled as a lower bound on the required revenue, because gross margin is
higher than contribution margin once fulfilment, returns handling and payment costs are taken out.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import defaultdict

from analytics_core.economics import month_from_index, month_index, month_of, net_revenue, gross_profit
from analytics_core.schema import DataError


@dataclass
class FeeCheck:
    fee: float
    margin: float
    margin_source: str                  # "supplied" or "gross margin from orders (upper bound)"
    required_incremental_revenue: float
    avg_monthly_revenue: float
    required_lift: float
    fee_share_of_marketing: float | None
    months_used: list
    band: str
    reading: str


def recent_complete_months(orders, n=3):
    last = max(o["order_date"] for o in orders)
    last_complete = month_index(month_of(last)) - 1            # the latest month may be partial
    return [month_from_index(i) for i in range(last_complete - n + 1, last_complete + 1)]


def fee_check(cfg, orders, costs, n_months=3) -> FeeCheck:
    if cfg.monthly_fee is None:
        raise DataError(f"[{cfg.slug}] client.json has no monthly_fee")
    months = recent_complete_months(orders, n_months)
    rev, gp = defaultdict(float), defaultdict(float)
    for o in orders:
        if o["status"] == "delivered" and month_of(o["order_date"]) in months:
            rev[month_of(o["order_date"])] += net_revenue(o)
            gp[month_of(o["order_date"])] += gross_profit(o)
    total_rev = sum(rev.values())
    if total_rev <= 0:
        raise DataError(f"[{cfg.slug}] no delivered revenue in the last {n_months} complete months ({months[0]} to {months[-1]})")
    if cfg.incremental_contribution_margin:
        margin, source = cfg.incremental_contribution_margin, "supplied"
    else:
        margin, source = sum(gp.values()) / total_rev, "gross margin from orders (upper bound on contribution margin)"
        if margin <= 0:
            raise DataError(f"[{cfg.slug}] gross margin is not positive; supply incremental_contribution_margin in client.json")
    avg_rev = total_rev / len(months)
    needed = cfg.monthly_fee / margin
    lift = needed / avg_rev
    spend = sum(c["amount"] for c in costs if c["month"] in months)
    share = cfg.monthly_fee / (spend / len(months)) if spend > 0 else None
    lo, hi = cfg.lift_bands
    band = "modest" if lift < lo else ("demanding" if lift < hi else "very demanding")
    reading = (f"To repay a {cfg.monthly_fee:,.0f} monthly fee at a {margin:.0%} margin the engagement must add about {needed:,.0f} of revenue a month, "
               f"which is {lift:.1%} of the client's recent average monthly revenue ({avg_rev:,.0f}). Illustrative bands: under {lo:.0%} modest, "
               f"{lo:.0%} to {hi:.0%} demanding, over {hi:.0%} very demanding. Bands are editable defaults, not benchmarks.")
    if source != "supplied":
        reading += " The margin used is gross margin, so the true requirement is higher."
    return FeeCheck(cfg.monthly_fee, margin, source, needed, avg_rev, lift, share, months, band, reading)
