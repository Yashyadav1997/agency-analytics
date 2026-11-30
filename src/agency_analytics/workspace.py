"""A workspace holds one folder per client. Nothing is ever read across client folders.

    workspace/clients/<slug>/client.json
                             orders.csv  costs.csv          (required)
                             analytics.csv  ledger.csv      (optional pair, for reconciliation)

Slugs are validated so a client name can never point outside the workspace.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from analytics_core.economics import COST_CATEGORIES, validate_orders
from analytics_core.reconcile import load_analytics, load_ledger
from analytics_core.schema import DataError, parse_date, parse_money, parse_month, read_table, require_unique

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def client_dir(workspace: str | Path, slug: str) -> Path:
    if not SLUG_RE.match(slug):
        raise DataError(f"client name {slug!r} is not a valid slug (lowercase letters, digits and hyphens, up to 41 characters)")
    root = (Path(workspace) / "clients").resolve()
    d = (root / slug).resolve()
    if d.parent != root:
        raise DataError(f"client {slug!r} resolves outside the workspace")
    if not d.is_dir():
        raise DataError(f"no client folder {d}")
    return d


def list_clients(workspace: str | Path) -> list[str]:
    root = Path(workspace) / "clients"
    if not root.is_dir():
        raise DataError(f"{root} does not exist; run `agency-analytics init` or create client folders")
    return sorted(p.name for p in root.iterdir() if p.is_dir() and SLUG_RE.match(p.name))


@dataclass
class ClientConfig:
    slug: str
    name: str
    currency: str = ""
    monthly_fee: float | None = None
    incremental_contribution_margin: float | None = None
    lift_bands: tuple[float, float] = (0.05, 0.15)


def load_config(d: Path) -> ClientConfig:
    p = d / "client.json"
    try:
        raw = json.loads(p.read_text())
    except FileNotFoundError:
        raise DataError(f"{d.name}: client.json is missing")
    except json.JSONDecodeError as exc:
        raise DataError(f"{d.name}/client.json is not valid JSON ({exc})")
    if not isinstance(raw, dict):
        raise DataError(f"{d.name}/client.json must be an object")
    cfg = ClientConfig(slug=d.name, name=str(raw.get("name") or d.name), currency=str(raw.get("currency", "")))
    fee = raw.get("monthly_fee")
    if fee is not None:
        if not isinstance(fee, (int, float)) or isinstance(fee, bool) or fee < 0:
            raise DataError(f"{d.name}/client.json: monthly_fee must be a non-negative number")
        cfg.monthly_fee = float(fee)
    m = raw.get("incremental_contribution_margin")
    if m is not None:
        if not isinstance(m, (int, float)) or isinstance(m, bool) or not 0 < m <= 1:
            raise DataError(f"{d.name}/client.json: incremental_contribution_margin must be in (0, 1]")
        cfg.incremental_contribution_margin = float(m)
    bands = raw.get("lift_bands")
    if bands is not None:
        if not (isinstance(bands, list) and len(bands) == 2 and all(isinstance(b, (int, float)) for b in bands) and 0 < bands[0] < bands[1]):
            raise DataError(f"{d.name}/client.json: lift_bands must be two increasing positive numbers")
        cfg.lift_bands = (float(bands[0]), float(bands[1]))
    return cfg


def load_orders(path):
    rows = read_table(path, required={"order_id": str.strip, "customer_id": str.strip, "order_date": parse_date,
                                      "gross_value": parse_money, "discount": parse_money, "cogs": parse_money,
                                      "status": lambda s: s.strip().lower()})
    require_unique(rows, "order_id", "orders")
    validate_orders(rows)
    return rows


def load_costs(path):
    rows = read_table(path, required={"month": parse_month, "category": lambda s: s.strip().lower(), "amount": parse_money})
    for r in rows:
        if r["category"] not in COST_CATEGORIES:
            r["category"] = "other"
    return rows


@dataclass
class ClientData:
    config: ClientConfig
    orders: list
    costs: list
    analytics: list | None
    ledger: list | None
    reconciliation_note: str | None = None


def load_client(workspace, slug) -> ClientData:
    d = client_dir(workspace, slug)
    cfg = load_config(d)
    try:
        orders, costs = load_orders(d / "orders.csv"), load_costs(d / "costs.csv")
        has_a, has_l = (d / "analytics.csv").exists(), (d / "ledger.csv").exists()
        analytics = load_analytics(d / "analytics.csv") if has_a and has_l else None
        ledger = load_ledger(d / "ledger.csv") if has_a and has_l else None
    except DataError as exc:
        raise DataError(f"[{slug}] {exc}") from exc
    note = None
    if not (has_a and has_l):
        missing = [n for n, h in (("analytics.csv", has_a), ("ledger.csv", has_l)) if not h]
        note = "reconciliation skipped: missing " + ", ".join(missing)
    return ClientData(cfg, orders, costs, analytics, ledger, note)
