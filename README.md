# agency-analytics

Per-client profit, reconciliation and fee-viability checks for agencies that serve several D2C brands, from CSV exports. It answers three questions an agency lead asks every month:

1. **Which clients need attention this week?** A portfolio table in which every client is analysed on its own and flagged for triage.
2. **Is the data trustworthy?** Each client's analytics purchase export is reconciled against that client's ledger with an itemised waterfall that sums exactly, and the tool warns when large errors cancel.
3. **Can this client afford our fee?** A fee is repaid only out of the margin on revenue the engagement adds, so the tool computes the revenue lift a fee requires, as a share of the client's recent revenue.

It runs locally on files you give it. It makes no network calls and sends nothing anywhere.

> **Status: version 0.1, early.** Tested on seeded, invented data only (25 automated tests here, two of which were confirmed to fail when the code is deliberately broken, plus the 30 in `analytics-core`). It has not been run on a real agency's client files. The engine for unit economics and reconciliation comes from the shared package [analytics-core](https://github.com/Yashyadav1997/analytics-core) (see `docs/design-notes.md`).

## Try it

Python 3.10 or later. The only dependency is `analytics-core`, which `pip install .` fetches from its git repository (while that repository is private, git needs credentials with access to it).

```bash
pip install .                    # or run in place: PYTHONPATH=src python -m agency_analytics ...
agency-analytics init --workspace demo
agency-analytics portfolio --workspace demo
agency-analytics fee-check --workspace demo --client north-skin
agency-analytics client-report --workspace demo --client kite-apparel --out kite.md
```

Example portfolio output (invented clients):

```
client           status      loaded CAC     GM                payback  vs ledger  req. lift
-------------------------------------------------------------------------------------------
kite-apparel     ATTENTION        3,427    49% not repaid within 10 months     -17.5%      29.2%
north-skin       ATTENTION        1,164    49% not repaid within 10 months     -18.4%      12.3%
oak-home         ERROR
pine-foods       ATTENTION        1,923    49% not repaid within 10 months        n/a      10.1%

oak-home: could not be analysed
  [oak-home] orders.csv row 6: column 'order_date' has bad value '31/02/2026' ...
```

`oak-home` has a deliberately corrupted row and `pine-foods` has no ledger. Neither stops the others from being analysed, which is the point. The command exits with code 1 when any client could not be analysed, so it can run in a scheduled job.

## Workspace layout

```
workspace/clients/<slug>/client.json
                         orders.csv   costs.csv           required
                         analytics.csv   ledger.csv       optional pair; both needed for reconciliation
```

`<slug>` is lowercase letters, digits and hyphens (up to 41 characters). Slugs are validated, and a client folder that resolves outside the workspace (for example through a symlink) is refused.

**client.json**

| Field | Meaning |
|---|---|
| `name` | Display name |
| `currency` | Prefix for money, for example `"Rs "` |
| `monthly_fee` | Your fee for this client; needed for the fee check |
| `incremental_contribution_margin` | Margin on the *extra* revenue your work adds, in (0, 1]. If omitted, gross margin from the orders file is used and the result is labelled as understating the true requirement |
| `lift_bands` | Two increasing numbers, default `[0.05, 0.15]`: below the first is "modest", above the second "very demanding". Illustrative and editable, not benchmarks |

The CSV formats are the same as in `d2c-analytics` (orders, costs, analytics, ledger); see its README for the column definitions. Bad rows are reported with the client, file, row and column; nothing is coerced silently.

## How the fee check works

A fee must be repaid from the margin on revenue the engagement adds:

```
required incremental revenue per month = monthly fee / incremental contribution margin
required lift = that figure / the client's average monthly revenue over its last three complete months
```

For example, a fee of 2,00,000 at a 20% margin requires about 10,00,000 of extra revenue a month, which is a 10% lift for a client doing 1 crore a month. If the requirement looks too high, the options are to narrow the scope, move part of the fee to a result-linked component with the measurement agreed in advance (which needs a test design that can actually detect an effect that size), or find cost savings that raise margin. Offering the same scope at a lower price is the one move the report advises against.

## What gets flagged

Defaults for triage, not benchmarks: a reconciliation gap beyond ±5% or one that is small only because large components cancel; acquisition cost not repaid by gross profit inside the observed window; fewer than 30 recent new customers; no month with both costs and new customers; a fee needing a "very demanding" lift; reconciliation skipped for lack of files.

## Client confidentiality

- Each client is read from its own folder and analysed in isolation. A test confirms that a client's results are identical whether or not other clients are present.
- A client report contains only that client's data and names only that client.
- The portfolio table shows summary figures side by side; it does not pool customer-level data across clients.
- Customer identifiers are only needed as stable keys, so hashed values are fine. The tool keeps no copies and has no telemetry.

## What it does not do

- **No multi-user access control.** It is a local tool; whoever can read the workspace folder can read every client. A hosted version would need authentication and per-client permissions, which are not designed here.
- **No attribution or incrementality.** It does not say which channel caused sales or what your work achieved. The fee check says what an engagement must achieve to pay for itself, not whether it will.
- **Gross profit only, one currency per client, monthly granularity.**
- **Invented demo.** In the demo every client's acquisition cost exceeds its gross profit per customer, which is a property of the invented data.
- **A fix in the shared engine only reaches this tool when it adopts the new `analytics-core` tag.** The pinned version is in `pyproject.toml`.

## Development

```bash
PYTHONPATH=src:../analytics-core/src python -m unittest discover -s tests
```

No licence has been chosen yet; until one is added, all rights are reserved.
