"""Create a demo workspace of invented clients, including two deliberately awkward ones."""

from __future__ import annotations

import json
from pathlib import Path

from analytics_core import demo as core_demo

CLIENTS = [
    # slug, name, seed, new customers per month, client.json settings. Fees are scaled to each invented client's revenue.
    ("north-skin", "North Skin (invented)", 3, 600, dict(monthly_fee=25000, incremental_contribution_margin=0.20, currency="Rs ")),
    ("kite-apparel", "Kite Apparel (invented, small)", 5, 120, dict(monthly_fee=30000, currency="Rs ")),
    ("oak-home", "Oak Home (invented, has a bad file)", 8, 400, dict(monthly_fee=15000, incremental_contribution_margin=0.25, currency="Rs ")),
    ("pine-foods", "Pine Foods (invented, no ledger)", 9, 300, dict(monthly_fee=8000, incremental_contribution_margin=0.18, currency="Rs ")),
]


def create(workspace) -> list[str]:
    ws = Path(workspace)
    made = []
    for slug, name, seed, new_per_month, cfg in CLIENTS:
        d = ws / "clients" / slug
        core_demo.generate(d, seed=seed, months=12, new_per_month=new_per_month)
        (d / "client.json").write_text(json.dumps({"name": name, **cfg}, indent=2))
        if slug == "oak-home":                                   # a corrupted row, to show error isolation
            lines = (d / "orders.csv").read_text().splitlines()
            parts = lines[5].split(",")
            parts[2] = "31/02/2026"
            lines[5] = ",".join(parts)
            (d / "orders.csv").write_text("\n".join(lines) + "\n")
        if slug == "pine-foods":
            (d / "ledger.csv").unlink()
        made.append(slug)
    return made
