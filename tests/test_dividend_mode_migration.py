import sqlite3
import tempfile
import unittest
from pathlib import Path

import dividend_mode_migration as m
from portfolio_dividends import dividend_mode


class DividendModeMigrationTests(unittest.TestCase):
    def make(self, root):
        path = Path(root) / "p.db"
        with sqlite3.connect(path) as c:
            c.execute("CREATE TABLE holdings (ticker TEXT, annual_div_per_share REAL, effective_annual_div_per_share REAL, reported_annual_div_per_share REAL)")
            c.executemany("INSERT INTO holdings VALUES (?,?,?,?)", [("AAA", 0.0, 0.0, 0.0), ("BBB", 1.25, 1.25, None), ("CCC", None, None, None)])
        return path

    def rows(self, path):
        with sqlite3.connect(path) as c:
            return c.execute("SELECT ticker, dividend_mode, annual_div_per_share, effective_annual_div_per_share FROM holdings ORDER BY rowid").fetchall()

    def test_dry_run_apply_and_revert(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.make(root)
            classes = {r["ticker"]: r["class"] for r in m.survey(path)}
            self.assertEqual(classes, {"AAA": "LEGACY_ZERO", "BBB": "MANUAL_POSITIVE", "CCC": "LEGACY_ZERO"})
            self.assertEqual(dividend_mode({"annual_div_per_share": 0.0}), "manual")  # the defect being corrected
            with sqlite3.connect(path) as c:  # dry run wrote nothing
                self.assertNotIn("dividend_mode", [r[1] for r in c.execute("PRAGMA table_info(holdings)")])
            result = m.apply(path)
            self.assertEqual(result["changed"], ["AAA", "CCC"])
            after = {r[0]: r[1:] for r in self.rows(path)}
            self.assertEqual(after["AAA"], ("automatic", None, None))
            self.assertEqual(after["BBB"], (None, 1.25, 1.25))  # intentional value untouched
            self.assertEqual(m.apply(path)["changed"], [])  # idempotent
            self.assertEqual(m.revert(path)["restored"], ["AAA", "CCC"])
            back = {r[0]: r[1:] for r in self.rows(path)}
            self.assertEqual(back["AAA"], (None, 0.0, 0.0))
            self.assertEqual(back["BBB"], (None, 1.25, 1.25))

    def test_revert_skips_rows_edited_after_migration(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.make(root)
            m.apply(path)
            with sqlite3.connect(path) as c:
                c.execute("UPDATE holdings SET dividend_mode='manual', annual_div_per_share=2.0 WHERE ticker='AAA'")
            result = m.revert(path)
            self.assertEqual(result["skipped"], ["AAA"])
            self.assertEqual(result["restored"], ["CCC"])

    def test_explicit_manual_zero_is_never_touched(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.make(root)
            with sqlite3.connect(path) as c:
                c.execute("ALTER TABLE holdings ADD COLUMN dividend_mode TEXT")
                c.execute("UPDATE holdings SET dividend_mode='manual' WHERE ticker='AAA'")
            self.assertEqual(m.apply(path)["changed"], ["CCC"])

    def test_dry_run_writes_nothing_even_to_a_read_only_file(self):
        import hashlib, os, stat
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.make(root)
            digest = lambda: hashlib.sha256(path.read_bytes()).hexdigest()  # noqa: E731
            before = digest()
            os.chmod(path, stat.S_IREAD)
            try:
                self.assertEqual(m.main([str(path)]), 0)  # report mode
                self.assertEqual(len(m.survey(path)), 3)
            finally:
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            self.assertEqual(digest(), before)
            self.assertFalse(Path(str(path) + "-journal").exists())

    def test_apply_is_all_or_nothing(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.make(root)
            with sqlite3.connect(path) as c:  # an incompatible pre-existing log table forces a mid-transaction failure
                c.execute(f"CREATE TABLE {m.LOG_TABLE} (batch TEXT)")
            with self.assertRaises(sqlite3.Error):
                m.apply(path)
            with sqlite3.connect(path) as c:
                self.assertNotIn("dividend_mode", [r[1] for r in c.execute("PRAGMA table_info(holdings)")])
                self.assertEqual(c.execute("SELECT COUNT(*) FROM holdings WHERE annual_div_per_share=0").fetchone()[0], 1)

    def migrated(self, root):
        path = self.make(root)
        with sqlite3.connect(path) as c:
            c.execute("INSERT INTO holdings VALUES ('DDD', 0.0, 0.0, 0.0)")
            c.execute("UPDATE holdings SET annual_div_per_share=0.0, effective_annual_div_per_share=0.0 WHERE ticker='DDD'")
        m.apply(path)
        return path

    def state(self, path):
        with sqlite3.connect(path) as c:
            return {r[0]: r[1:] for r in c.execute("SELECT ticker, dividend_mode, annual_div_per_share, effective_annual_div_per_share FROM holdings")}

    def test_revert_never_gives_one_holding_another_holdings_settings(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.migrated(root)
            with sqlite3.connect(path) as c:  # reorder: swap what the rowids point at (e.g. a table rebuilt in another order)
                c.execute("UPDATE holdings SET ticker='TMP' WHERE ticker='AAA'")
                c.execute("UPDATE holdings SET ticker='AAA' WHERE ticker='CCC'")
                c.execute("UPDATE holdings SET ticker='CCC' WHERE ticker='TMP'")
            result = m.revert(path)
            self.assertEqual(sorted(result["restored"]), ["DDD"])
            self.assertEqual(sorted(result["skipped"]), ["AAA", "CCC"])
            self.assertTrue(all("identity changed" in r["reason"] for r in result["skipped_reasons"]))
            after = self.state(path)
            self.assertEqual(after["AAA"][:2], ("automatic", None))  # nothing was handed over
            self.assertEqual(after["CCC"][:2], ("automatic", None))

    def test_revert_skips_removed_rows_and_ignores_rows_added_afterwards(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.migrated(root)
            with sqlite3.connect(path) as c:
                c.execute("DELETE FROM holdings WHERE ticker='AAA'")
                c.execute("INSERT INTO holdings (ticker) VALUES ('NEW')")  # may reuse a freed rowid
                c.execute("ALTER TABLE holdings ADD COLUMN dividend_mode_marker TEXT")
            before_new = self.state(path)["NEW"]
            result = m.revert(path)
            self.assertIn("AAA", result["skipped"])
            self.assertNotIn("NEW", result["restored"] + result["skipped"])
            self.assertEqual(self.state(path)["NEW"], before_new)
            self.assertNotIn("AAA", self.state(path))

    def test_revert_keeps_newer_dividend_data(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            path = self.migrated(root)
            with sqlite3.connect(path) as c:
                c.execute("UPDATE holdings SET dividend_mode='manual', annual_div_per_share=3.5 WHERE ticker='AAA'")  # edited since
                c.execute("UPDATE holdings SET effective_annual_div_per_share=4.25 WHERE ticker='CCC'")  # newer derived value
            result = m.revert(path)
            after = self.state(path)
            self.assertEqual(after["AAA"][:2], ("manual", 3.5))
            self.assertEqual(result["skipped_reasons"][0]["reason"], "dividend setting edited since the migration")
            self.assertEqual(after["CCC"], (None, None, 4.25))  # setting restored, newer derived value not overwritten
            self.assertEqual(after["DDD"], (None, 0.0, 0.0))
            self.assertEqual(m.revert(path)["restored"], [])  # idempotent: already-reverted log rows are not reapplied


if __name__ == "__main__":
    unittest.main()
