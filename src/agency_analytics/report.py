"""A report for ONE client. It is built only from that client's folder and says so in its header."""

from __future__ import annotations

from datetime import date

from analytics_core.economics import cohort_curves, monthly_economics, pooled_payback
from analytics_core.reconcile import reconcile
from analytics_core.render import render_economics, render_reconciliation
from .fee import fee_check
from .workspace import load_client


def client_report(workspace, slug) -> str:
    cd = load_client(workspace, slug)
    cfg = cd.config
    cur = cfg.currency
    out = [f"# {cfg.name}: profit, reconciliation and fee check", "",
           f"Prepared {date.today().isoformat()} from this client's files only (folder `{slug}`). No other client's data is used.", ""]
    rows = monthly_economics(cd.orders, cd.costs, window=1)
    cohorts = cohort_curves(cd.orders)
    ages, curve, cac, pb = pooled_payback(cohorts, {r.month: r.loaded_cac for r in rows})
    text, _ = render_economics(rows, cohorts, ages, curve, cac, pb, currency=cur, window=1)
    out += ["## Unit economics", "", "```", text, "```", ""]
    out += ["## Reconciliation with the ledger", ""]
    if cd.analytics is not None:
        text, _ = render_reconciliation(reconcile(cd.analytics, cd.ledger), currency=cur)
        out += ["```", text, "```", ""]
    else:
        out += [f"Not run: {cd.reconciliation_note}.", ""]
    out += ["## Fee viability", ""]
    if cfg.monthly_fee is None:
        out += ["No monthly fee is recorded for this client.", ""]
    else:
        fc = fee_check(cfg, cd.orders, cd.costs)
        out += [fc.reading, "",
                f"- Margin used: {fc.margin:.1%} ({fc.margin_source})",
                f"- Required incremental revenue per month: {fc.required_incremental_revenue:,.0f}",
                f"- Required lift on recent revenue: {fc.required_lift:.1%} ({fc.band})"]
        if fc.fee_share_of_marketing is not None:
            out.append(f"- Fee as a share of the client's recent monthly marketing spend: {fc.fee_share_of_marketing:.1%}")
        out += ["", "If the requirement looks too high, the options are to narrow the scope, to move part of the fee to a result-linked component "
                "with the measurement agreed in advance, or to find cost savings that raise margin. Offering the same scope at a lower price teaches the "
                "client that the original price was negotiable.", ""]
    out += ["---", "This report describes arithmetic on the exports provided. It makes no claim about causation or about what the agency's work achieved."]
    return "\n".join(out)
