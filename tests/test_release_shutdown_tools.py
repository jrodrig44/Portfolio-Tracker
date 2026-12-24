"""Static safety checks for the graceful-shutdown and environment-discovery tools (behaviour was verified on disposable instances)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def text(name):
    return (ROOT / name).read_text(encoding="utf-8")


class ShutdownToolTests(unittest.TestCase):
    def test_stop_script_never_terminates_anything(self):
        script = re.sub(r"<#.*?#>", "", text("stop_portfolio_tracker.ps1"), flags=re.S)
        for forbidden in ("Stop-Process", "taskkill", ".Kill(", "Terminate", "WaitForExit", "-Force -Recurse"):
            self.assertNotIn(forbidden, script)
        self.assertIn("NICEGUI_SHUTDOWN_REQUEST_FILE", script)
        self.assertIn("nicegui_app\\main.py", script)  # only this checkout's application is ever signalled
        self.assertIn("portfolio-tracker-stop-[0-9a-f]{32}", script)

    def test_batch_wrapper_uses_the_script_and_reports_failures(self):
        bat = text("Stop Portfolio Tracker.bat")
        self.assertIn("stop_portfolio_tracker.ps1", bat)
        self.assertNotIn("taskkill", bat.lower())
        for code in ("1", "2", "3"):
            self.assertIn(f'"%STOP_EXIT_CODE%"=="{code}"', bat)

    def test_launcher_accepts_an_external_cooperative_stop_without_forcing(self):
        launcher = text("run_nicegui.ps1")
        self.assertIn("Stop Portfolio Tracker", launcher)
        block = launcher[launcher.index("asked the application directly"):]
        block = block[:block.index("NiceGUI exited unexpectedly")]
        self.assertIn("-ForcedTreeTermination $false", block)
        self.assertNotIn("Stop-TrackedProcessTree", block)

    def test_environment_discovery_is_read_only_and_matches_the_launcher_algorithm(self):
        finder, launcher = text("get_production_python.ps1"), text("run_nicegui.ps1")
        for token in ("ToUpperInvariant()", "Substring(0, 16)", "PortfolioTracker\\venvs", "portfolio-tracker-"):
            self.assertIn(token, finder)
            self.assertIn(token, launcher)
        body = re.sub(r"<#.*?#>", "", finder, flags=re.S)
        for forbidden in ("pip install", "-m venv", "Remove-Item", "Stop-Process"):
            self.assertNotIn(forbidden, body)


if __name__ == "__main__":
    unittest.main()
