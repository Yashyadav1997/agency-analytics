import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agency_analytics import cli, demo, fee, portfolio, workspace as W  # noqa: E402
from agency_analytics.core import economics as E  # noqa: E402
from agency_analytics.core.schema import DataError  # noqa: E402


def order(oid, cid, d, gross, disc=0.0, cogs=0.0, status="delivered"):
    return dict(order_id=oid, customer_id=cid, order_date=date.fromisoformat(d), gross_value=gross, discount=disc, cogs=cogs, status=status)


def steady_orders(monthly_net=10_000_000.0, cogs_share=0.4):
    """Three complete months (Jan-Mar) of exactly monthly_net revenue, plus a partial April order."""
    out = []
    for i, m in enumerate(("2026-01", "2026-02", "2026-03")):
        out.append(order(f"o{i}", f"c{i}", f"{m}-10", monthly_net, 0.0, monthly_net * cogs_share))
    out.append(order("o9", "c9", "2026-04-02", 1000.0, 0.0, 400.0))
    return out


class Slugs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        (Path(self.tmp.name) / "clients" / "acme").mkdir(parents=True)

    def test_valid_slug(self):
        self.assertEqual(W.client_dir(self.tmp.name, "acme").name, "acme")

    def test_invalid_slugs_rejected(self):
        for bad in ("../acme", "acme/..", "Acme", "a b", "", "-x", "a" * 60, "..", "/etc"):
            with self.assertRaises(DataError, msg=bad):
                W.client_dir(self.tmp.name, bad)

    def test_unknown_client(self):
        with self.assertRaises(DataError):
            W.client_dir(self.tmp.name, "nobody")

    def test_symlink_escape_blocked(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        link = Path(self.tmp.name) / "clients" / "escape"
        try:
            link.symlink_to(outside.name)
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaises(DataError):
            W.client_dir(self.tmp.name, "escape")


class Config(unittest.TestCase):
    def cfg(self, obj):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "acme"
        p.mkdir()
        (p / "client.json").write_text(json.dumps(obj) if not isinstance(obj, str) else obj)
        return p

    def test_valid(self):
        c = W.load_config(self.cfg({"name": "Acme", "monthly_fee": 1000, "incremental_contribution_margin": 0.2, "lift_bands": [0.1, 0.3]}))
        self.assertEqual((c.monthly_fee, c.incremental_contribution_margin, c.lift_bands), (1000.0, 0.2, (0.1, 0.3)))

    def test_invalid_values(self):
        for bad in ({"monthly_fee": -1}, {"monthly_fee": "x"}, {"monthly_fee": True}, {"incremental_contribution_margin": 0},
                    {"incremental_contribution_margin": 1.5}, {"lift_bands": [0.3, 0.1]}, {"lift_bands": [0.1]}, [1, 2], "not json"):
            with self.assertRaises(DataError, msg=str(bad)):
                W.load_config(self.cfg(bad))

    def test_missing_file(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        (Path(d.name) / "acme").mkdir()
        with self.assertRaises(DataError):
            W.load_config(Path(d.name) / "acme")


class FeeMath(unittest.TestCase):
    def test_module_one_example(self):
        # a 2 lakh fee at a 20% incremental margin needs 10 lakh a month; against 1 crore of revenue that is a 10% lift
        cfg = W.ClientConfig(slug="a", name="A", monthly_fee=200_000.0, incremental_contribution_margin=0.20)
        fc = fee.fee_check(cfg, steady_orders(), [])
        self.assertAlmostEqual(fc.required_incremental_revenue, 1_000_000.0)
        self.assertAlmostEqual(fc.avg_monthly_revenue, 10_000_000.0)
        self.assertAlmostEqual(fc.required_lift, 0.10)
        self.assertEqual(fc.band, "demanding")
        self.assertEqual(fc.margin_source, "supplied")

    def test_gross_margin_fallback_is_labelled_an_upper_bound(self):
        cfg = W.ClientConfig(slug="a", name="A", monthly_fee=200_000.0)
        fc = fee.fee_check(cfg, steady_orders(cogs_share=0.4), [])
        self.assertAlmostEqual(fc.margin, 0.6)
        self.assertIn("upper bound", fc.margin_source)
        self.assertIn("higher", fc.reading)

    def test_bands(self):
        for fee_amt, band in ((50_000.0, "modest"), (200_000.0, "demanding"), (400_000.0, "very demanding")):
            cfg = W.ClientConfig(slug="a", name="A", monthly_fee=fee_amt, incremental_contribution_margin=0.20)
            self.assertEqual(fee.fee_check(cfg, steady_orders(), []).band, band)

    def test_latest_month_excluded_as_partial(self):
        self.assertEqual(fee.recent_complete_months(steady_orders()), ["2026-01", "2026-02", "2026-03"])

    def test_marketing_share(self):
        cfg = W.ClientConfig(slug="a", name="A", monthly_fee=100_000.0, incremental_contribution_margin=0.2)
        costs = [dict(month=m, category="media", amount=1_000_000.0) for m in ("2026-01", "2026-02", "2026-03")]
        self.assertAlmostEqual(fee.fee_check(cfg, steady_orders(), costs).fee_share_of_marketing, 0.10)

    def test_no_fee_or_no_revenue_errors(self):
        with self.assertRaises(DataError):
            fee.fee_check(W.ClientConfig(slug="a", name="A"), steady_orders(), [])
        cancelled = [order("o1", "c1", "2026-01-10", 100, status="cancelled"), order("o2", "c2", "2026-02-10", 100, status="cancelled"),
                     order("o3", "c3", "2026-05-02", 100, status="cancelled")]
        with self.assertRaises(DataError):
            fee.fee_check(W.ClientConfig(slug="a", name="A", monthly_fee=10.0, incremental_contribution_margin=0.2), cancelled, [])


class CoreFix(unittest.TestCase):
    def test_month_without_costs_has_no_cac(self):
        orders = [order("1", "A", "2026-01-05", 1000, cogs=400), order("2", "B", "2026-02-05", 1000, cogs=400)]
        costs = [dict(month="2026-01", category="media", amount=500.0)]
        rows = {r.month: r for r in E.monthly_economics(orders, costs)}
        self.assertEqual(rows["2026-01"].loaded_cac, 500.0)
        self.assertIsNone(rows["2026-02"].loaded_cac)


class Isolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ws = Path(cls.tmp.name) / "ws"
        demo.create(cls.ws)
        cls.results = {r.slug: r for r in portfolio.run_portfolio(cls.ws)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_clients_listed(self):
        self.assertEqual(sorted(self.results), ["kite-apparel", "north-skin", "oak-home", "pine-foods"])

    def test_bad_file_isolated_to_its_client(self):
        bad = self.results["oak-home"]
        self.assertEqual(bad.status, "ERROR")
        self.assertIn("row 6", bad.error)
        self.assertIn("oak-home", bad.error)
        for slug in ("north-skin", "kite-apparel", "pine-foods"):
            self.assertNotEqual(self.results[slug].status, "ERROR", slug)
            self.assertIsNotNone(self.results[slug].loaded_cac, slug)

    def test_missing_ledger_skips_reconciliation_only(self):
        r = self.results["pine-foods"]
        self.assertIsNone(r.recon_gap)
        self.assertTrue(any("reconciliation skipped" in f for f in r.flags))
        self.assertIsNotNone(r.required_lift)

    def test_loaded_cac_is_never_zero(self):
        for r in self.results.values():
            if r.loaded_cac is not None:
                self.assertGreater(r.loaded_cac, 0)

    def test_results_do_not_depend_on_other_clients(self):
        alone = Path(self.tmp.name) / "alone"
        (alone / "clients").mkdir(parents=True)
        import shutil
        shutil.copytree(self.ws / "clients" / "north-skin", alone / "clients" / "north-skin")
        solo = portfolio.analyse(alone, "north-skin")
        together = self.results["north-skin"]
        self.assertAlmostEqual(solo.loaded_cac, together.loaded_cac)
        self.assertAlmostEqual(solo.recon_gap, together.recon_gap)
        self.assertAlmostEqual(solo.required_lift, together.required_lift)

    def test_report_contains_only_its_client(self):
        from agency_analytics.report import client_report
        text = client_report(self.ws, "north-skin")
        self.assertIn("North Skin", text)
        for other in ("Kite", "Oak Home", "Pine Foods"):
            self.assertNotIn(other, text)
        ledger_total = sum(r["net_revenue"] for r in W.load_client(self.ws, "north-skin").ledger)
        self.assertIn(f"{ledger_total:,.0f}", text)
        self.assertIn("No other client's data is used", text)


class Cli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ws = str(Path(cls.tmp.name) / "ws")
        demo.create(cls.ws)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_portfolio_exit_code_reflects_errors(self):
        code, out, _ = self.run_cli("portfolio", "--workspace", self.ws)
        self.assertEqual(code, 1)
        self.assertIn("could not be analysed", out)

    def test_fee_check(self):
        code, out, _ = self.run_cli("fee-check", "--workspace", self.ws, "--client", "north-skin")
        self.assertEqual(code, 0)
        self.assertIn("monthly fee", out)
        self.assertIn("recent average monthly revenue", out)

    def test_client_report_to_file(self):
        target = Path(self.tmp.name) / "r.md"
        code, _, _ = self.run_cli("client-report", "--workspace", self.ws, "--client", "kite-apparel", "--out", str(target))
        self.assertEqual(code, 0)
        self.assertIn("Kite Apparel", target.read_text())

    def test_bad_client_and_bad_slug_exit_2(self):
        for name in ("oak-home", "../x", "nobody"):
            code, _, err = self.run_cli("client-report", "--workspace", self.ws, "--client", name)
            self.assertEqual(code, 2, name)
            self.assertIn("Input problem", err)

    def test_clients_listing(self):
        code, out, _ = self.run_cli("clients", "--workspace", self.ws)
        self.assertEqual(out.split(), ["kite-apparel", "north-skin", "oak-home", "pine-foods"])


if __name__ == "__main__":
    unittest.main()
