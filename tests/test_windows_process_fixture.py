"""Failure-path ownership and cleanup regressions for the Windows test harness."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch
from tests.windows_process_fixture import OwnedWindowsShell


@unittest.skipUnless(os.name=='nt' and shutil.which('powershell'),'Windows PowerShell is required')
class WindowsOwnershipTests(unittest.TestCase):
    def test_powershell_exception_drains_owned_children(self):
        with OwnedWindowsShell() as owned:
            root=owned.root
            result=owned.run("$null=Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile','-Command','Start-Sleep -Seconds 30'); throw 'injected discovery failure'",os.environ)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('injected discovery failure',result.stderr)
        self.assertFalse(root.exists())
        self.assertIn({'owned_active_after_cleanup':0},owned.events)

    def test_timeout_preserves_output_and_drains_owned_children(self):
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            with OwnedWindowsShell() as owned:
                root=owned.root
                owned.run("Write-Output 'timeout diagnostic'; Start-Sleep -Seconds 30",os.environ,timeout=2)
        self.assertIn('timeout diagnostic',caught.exception.output)
        self.assertFalse(root.exists())
        self.assertIn({'owned_active_after_cleanup':0},owned.events)

    def test_python_assertion_survives_cleanup(self):
        with self.assertRaisesRegex(AssertionError,'original assertion'):
            with OwnedWindowsShell() as owned:
                root=owned.root
                owned.run("Write-Output 'owned fixture'",os.environ)
                raise AssertionError('original assertion')
        self.assertFalse(root.exists())

    def test_transient_access_denied_is_retried_and_removed(self):
        actual=shutil.rmtree
        attempts=[]
        def transient(path):
            attempts.append(path)
            if len(attempts)==1:
                error=PermissionError('simulated transient sharing failure')
                error.winerror=5;error.filename=None
                raise error
            actual(path)
        with patch('tests.windows_process_fixture.shutil.rmtree',side_effect=transient):
            with OwnedWindowsShell() as owned:
                root=owned.root
        self.assertEqual(len(attempts),2)
        self.assertFalse(root.exists())

    def test_unresolved_cleanup_does_not_mask_original_exception(self):
        with patch('tests.windows_process_fixture.shutil.rmtree',side_effect=OSError('injected cleanup failure')):
            with self.assertRaisesRegex(ValueError,'original failure') as caught:
                with OwnedWindowsShell() as owned:
                    root=owned.root
                    raise ValueError('original failure')
        try:
            self.assertIn('injected cleanup failure',' '.join(caught.exception.__notes__))
        finally:
            shutil.rmtree(root)

    def test_unresolved_cleanup_is_reported_without_original_exception(self):
        with patch('tests.windows_process_fixture.shutil.rmtree',side_effect=OSError('injected cleanup failure')):
            with self.assertRaisesRegex(RuntimeError,'injected cleanup failure'):
                with OwnedWindowsShell() as owned:
                    root=owned.root
        shutil.rmtree(root)
