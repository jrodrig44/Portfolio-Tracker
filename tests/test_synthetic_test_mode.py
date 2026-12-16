"""Synthetic test mode must preserve restart state and refuse production paths."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from tests.manual_closed_positions import available_port, seed, session_root, MARKER


class SyntheticTestModeTests(unittest.TestCase):
    def setUp(self):
        self.root=session_root(None)

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_seed_has_required_financial_totals(self):
        from nicegui_app.services.portfolio_data import load_holdings,portfolio_summary
        seed(self.root/'portfolio.db',self.root/'history.db')
        summary=portfolio_summary(load_holdings(self.root/'portfolio.db'))
        self.assertEqual((summary['holding_count'],summary['portfolio_value'],summary['cost_basis'],summary['annual_income']),(2,8850,7700,500))

    def test_resume_preserves_changes(self):
        portfolio=self.root/'portfolio.db';history=self.root/'history.db'
        seed(portfolio,history)
        with closing(sqlite3.connect(portfolio)) as connection:
            connection.execute("UPDATE holdings SET shares=75 WHERE ticker='JEPI'");connection.commit()
        self.assertEqual(session_root(self.root),self.root)
        seed(portfolio,history)
        with closing(sqlite3.connect(portfolio)) as connection:
            self.assertEqual(connection.execute("SELECT shares FROM holdings WHERE ticker='JEPI'").fetchone()[0],75)

    def test_reset_only_marked_synthetic_root(self):
        (self.root/'sentinel').write_text('synthetic')
        session_root(self.root,reset=True)
        self.assertFalse((self.root/'sentinel').exists())
        self.assertTrue((self.root/MARKER).is_file())
        with self.assertRaises(ValueError):session_root(Path(__file__).resolve().parents[1],reset=True)

    def test_nonproduction_loopback_port(self):
        with self.assertRaises(ValueError):available_port(8501)
        self.assertNotEqual(available_port(),8501)

    def test_wrong_marker_is_rejected(self):
        (self.root/MARKER).write_text('not test-owned')
        with self.assertRaises(ValueError):session_root(self.root)

    def test_provider_and_sqlite_guard_are_process_local(self):
        # Never monkeypatch the regression runner globally. The child fixture
        # proves an attempted outside-root DB is refused before it is created.
        outside=self.root.parent/(self.root.name+'-outside.db')
        code="""
import sqlite3,sys
from pathlib import Path
from tests.manual_closed_positions import install_isolation
root=Path(sys.argv[1]);outside=Path(sys.argv[2])
install_isolation(root)
try: sqlite3.connect(outside)
except RuntimeError: pass
else: raise AssertionError('outside SQLite was allowed')
import yfinance
try: yfinance.Ticker('JEPI')
except RuntimeError: pass
else: raise AssertionError('external provider was allowed')
assert not outside.exists()
assert 'ONEMIN_AI_API_KEY' not in __import__('os').environ
"""
        result=subprocess.run([sys.executable,'-c',code,str(self.root),str(outside)],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertFalse(outside.exists())
