"""v2.3.8: the browser-suite runner never reports a missing or incomplete suite result as a successful validation chain."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_browser_suites as R  # noqa: E402

GOOD = "PASS  a\nPASS  b\nPASS  c\n\n3/3 passed\n"


class VerifySuiteLog(unittest.TestCase):
    def test_complete_suite_passes(self):
        self.assertEqual(R.verify_suite_log(GOOD, 0)["status"], "PASS")

    def test_missing_completion_marker_is_incomplete_even_with_all_pass_lines(self):
        result = R.verify_suite_log("PASS  a\nPASS  b\n", 0)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIn("completion marker", result["reason"])

    def test_runner_killed_before_the_suite_finished_is_incomplete(self):
        self.assertEqual(R.verify_suite_log(GOOD, None)["status"], "INCOMPLETE")

    def test_nonzero_exit_fails_even_when_the_marker_says_all_passed(self):
        self.assertEqual(R.verify_suite_log(GOOD, 1)["status"], "FAIL")

    def test_failed_assertion_fails(self):
        self.assertEqual(R.verify_suite_log("PASS  a\nFAIL  b\n\n1/2 passed\n", 1)["status"], "FAIL")

    def test_hidden_or_missing_assertion_lines_are_incomplete(self):
        result = R.verify_suite_log("PASS  a\nPASS  b\n\n3/3 passed\n", 0)       # the marker claims three assertions, the log shows two
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIn("do not match", result["reason"])

    def test_zero_assertions_is_incomplete(self):
        self.assertEqual(R.verify_suite_log("\n0/0 passed\n", 0)["status"], "INCOMPLETE")

    def test_stall_line_wins(self):
        self.assertEqual(R.verify_suite_log("PASS  a\nSTALL browser_x: no progress\n", 3)["status"], "STALL")


class ChainLine(unittest.TestCase):
    ORDER = ["one", "two", "three"]

    def test_complete_chain_only_when_every_suite_passed(self):
        line, code = R.final_line(self.ORDER, {n: dict(status="PASS") for n in self.ORDER})
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("CHAIN COMPLETE"))

    def test_a_suite_with_no_result_is_never_a_complete_chain(self):
        line, code = R.final_line(self.ORDER, {"one": dict(status="PASS"), "two": dict(status="PASS")})
        self.assertEqual(code, 4)
        self.assertIn("three", line)
        self.assertIn("NOT a complete validation chain", line)
        self.assertFalse(line.startswith("CHAIN COMPLETE"))

    def test_interrupted_chain_is_labelled_and_fails(self):
        line, code = R.final_line(self.ORDER, {"one": dict(status="PASS")}, interrupted=True)
        self.assertTrue(line.startswith("CHAIN INTERRUPTED"))
        self.assertEqual(code, 4)

    def test_failure_and_stall_exit_codes(self):
        self.assertEqual(R.final_line(self.ORDER, {"one": dict(status="PASS"), "two": dict(status="FAIL"), "three": dict(status="PASS")})[1], 1)
        self.assertEqual(R.final_line(self.ORDER, {"one": dict(status="STALL")})[1], 3)


if __name__ == "__main__":
    unittest.main()
