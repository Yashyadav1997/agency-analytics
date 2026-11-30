"""Command line: agency-analytics {init,clients,portfolio,fee-check,client-report}."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from analytics_core.schema import DataError
from .demo import create
from .fee import fee_check
from .portfolio import analyse, render_portfolio, run_portfolio
from .report import client_report
from .workspace import list_clients, load_client


def cmd_init(a) -> int:
    made = create(a.workspace)
    print(f"Created an invented demo workspace at {a.workspace} with {len(made)} clients: {', '.join(made)}.")
    print("Two are deliberately awkward (oak-home has a bad date; pine-foods has no ledger) to show that one client never blocks the rest.")
    print(f"Try: agency-analytics portfolio --workspace {a.workspace}")
    return 0


def cmd_clients(a) -> int:
    print("\n".join(list_clients(a.workspace)))
    return 0


def cmd_portfolio(a) -> int:
    results = run_portfolio(a.workspace)
    print(render_portfolio(results))
    return 1 if any(r.status == "ERROR" for r in results) else 0


def cmd_fee(a) -> int:
    cd = load_client(a.workspace, a.client)
    print(fee_check(cd.config, cd.orders, cd.costs).reading)
    return 0


def cmd_report(a) -> int:
    text = client_report(a.workspace, a.client)
    if a.out:
        Path(a.out).write_text(text + "\n")
        print(f"Wrote {a.out}")
    else:
        print(text)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="agency-analytics", description="Per-client profit, reconciliation and fee checks. Runs locally; nothing is uploaded.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    for name, fn, help_, needs_client in (("init", cmd_init, "create an invented demo workspace", False), ("clients", cmd_clients, "list clients", False),
                                          ("portfolio", cmd_portfolio, "summarise every client, each analysed separately", False),
                                          ("fee-check", cmd_fee, "is this client's fee commercially viable?", True),
                                          ("client-report", cmd_report, "write a report for one client", True)):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--workspace", default="workspace")
        if needs_client:
            s.add_argument("--client", required=True)
        if name == "client-report":
            s.add_argument("--out")
        s.set_defaults(func=fn)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except DataError as exc:
        print(f"Input problem:\n{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
