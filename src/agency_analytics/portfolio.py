"""Run every client independently and summarise. One client's bad data never stops the others."""

from __future__ import annotations

from dataclasses import dataclass, field

from analytics_core.economics import cohort_curves, monthly_economics, pooled_payback
from analytics_core.reconcile import reconcile
from analytics_core.schema import DataError
from .fee import fee_check
from .workspace import list_clients, load_client

RECON_GAP_FLAG = 0.05          # flag a net reconciliation gap beyond +/- 5% (a default, not a benchmark)
MIN_NEW_RECENT = 30


@dataclass
class ClientResult:
    slug: str
    name: str = ""
    status: str = "OK"                       # OK, ATTENTION, ERROR
    error: str | None = None
    loaded_cac: float | None = None
    gross_margin: float | None = None
    break_even_roas: float | None = None
    payback_months: float | None = None
    payback_note: str = ""
    recon_gap: float | None = None
    required_lift: float | None = None
    fee_band: str | None = None
    flags: list = field(default_factory=list)
    data: object = None


def analyse(workspace, slug) -> ClientResult:
    res = ClientResult(slug=slug)
    try:
        cd = load_client(workspace, slug)
    except DataError as exc:
        res.status, res.error = "ERROR", str(exc)
        return res
    res.name, res.data = cd.config.name, cd
    rows = monthly_economics(cd.orders, cd.costs, window=3)
    with_cac = [r for r in rows if r.loaded_cac is not None]
    if with_cac:
        last = with_cac[-1]
        res.loaded_cac, res.gross_margin, res.break_even_roas = last.loaded_cac, last.gross_margin, last.break_even_roas
        if last.new_customers < MIN_NEW_RECENT:
            res.flags.append(f"only {last.new_customers} new customers in {last.month}; CAC is noisy")
    else:
        res.flags.append("no month has both new customers and costs, so CAC cannot be computed")
    cohorts = cohort_curves(cd.orders)
    loaded = {r.month: r.loaded_cac for r in monthly_economics(cd.orders, cd.costs, window=1)}
    ages, curve, cac, pb = pooled_payback(cohorts, loaded)
    res.payback_months = pb
    if cac is not None and curve:
        if pb is None:
            res.payback_note = f"not repaid within {ages[-1]} months"
            res.flags.append(f"acquisition cost not repaid by gross profit within {ages[-1]} months")
        else:
            res.payback_note = f"{pb:.1f} months"
    if cd.analytics is not None:
        wf = reconcile(cd.analytics, cd.ledger)
        res.recon_gap = wf.net_gap / wf.ledger_total if wf.ledger_total else None
        if res.recon_gap is not None and abs(res.recon_gap) > RECON_GAP_FLAG:
            res.flags.append(f"analytics is {res.recon_gap:+.1%} against the ledger")
        if wf.offsetting:
            res.flags.append("reconciliation components are large and of opposite sign (errors may be cancelling)")
    else:
        res.flags.append(cd.reconciliation_note or "no reconciliation")
    if cd.config.monthly_fee is not None:
        try:
            fc = fee_check(cd.config, cd.orders, cd.costs)
            res.required_lift, res.fee_band = fc.required_lift, fc.band
            if fc.band == "very demanding":
                res.flags.append(f"fee needs a {fc.required_lift:.1%} revenue lift to repay itself ({fc.band})")
        except DataError as exc:
            res.flags.append(str(exc))
    res.status = "ATTENTION" if res.flags else "OK"
    return res


def run_portfolio(workspace) -> list[ClientResult]:
    return [analyse(workspace, s) for s in list_clients(workspace)]


def render_portfolio(results: list[ClientResult]) -> str:
    head = f"{'client':16s} {'status':10s} {'loaded CAC':>11s} {'GM':>6s} {'payback':>22s} {'vs ledger':>10s} {'req. lift':>10s}"
    lines = ["Portfolio summary (each client analysed separately; loaded CAC uses a 3-month window)", "", head, "-" * len(head)]
    for r in results:
        if r.status == "ERROR":
            lines.append(f"{r.slug:16s} {'ERROR':10s}")
            continue
        cac = "n/a" if r.loaded_cac is None else f"{r.loaded_cac:,.0f}"
        gm = "n/a" if r.gross_margin is None else f"{r.gross_margin:.0%}"
        gap = "n/a" if r.recon_gap is None else f"{r.recon_gap:+.1%}"
        lift = "n/a" if r.required_lift is None else f"{r.required_lift:.1%}"
        lines.append(f"{r.slug:16s} {r.status:10s} {cac:>11s} {gm:>6s} {r.payback_note or 'n/a':>22s} {gap:>10s} {lift:>10s}")
    for r in results:
        if r.status == "ERROR":
            lines += ["", f"{r.slug}: could not be analysed", *("  " + l for l in (r.error or "").splitlines())]
        elif r.flags:
            lines += ["", f"{r.slug} ({r.name}):", *(f"  - {f}" for f in r.flags)]
    ok = sum(r.status == "OK" for r in results)
    lines += ["", f"{len(results)} clients: {ok} OK, {sum(r.status == 'ATTENTION' for r in results)} need attention, {sum(r.status == 'ERROR' for r in results)} could not be analysed."]
    lines.append("Flag thresholds are defaults for triage, not benchmarks.")
    return "\n".join(lines)
