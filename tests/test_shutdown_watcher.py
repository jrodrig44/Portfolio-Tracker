from __future__ import annotations

import asyncio
import inspect
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import uvicorn

from nicegui_app import main as application
from nicegui_app.process_lifecycle import (
    REQUIRED_WORKERS,
    SERVER_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
    SERVER_STALL_DETECTION_MARGIN_SECONDS,
    LifecycleCoordinator,
    ShutdownInProgress,
    format_thread_stacks,
    start_shutdown_request_watcher,
    write_shutdown_status,
)
from nicegui_app.research_worker_lifecycle import ResearchWorkerStopOutcome


def run_watcher(coordinator: LifecycleCoordinator, **options):
    """Start the watcher against a request file and return (events, finished) for the caller to inspect."""
    events: list[tuple[str, dict]] = []
    directory = tempfile.TemporaryDirectory()
    request = Path(directory.name) / "stop.request"
    patches = [
        patch("nicegui_app.process_lifecycle.lifecycle", coordinator),
        patch("nicegui_app.process_lifecycle.configure_nicegui_logging"),
        patch("nicegui_app.process_lifecycle.log_event", lambda _l, name, _m, **f: events.append((name, f))),
        patch.dict("os.environ", {"NICEGUI_SHUTDOWN_REQUEST_FILE": str(request)}),
    ]
    for item in patches:
        item.start()
    finished = threading.Event()
    return events, request, finished, patches, directory


class ShutdownWatcherTests(unittest.TestCase):
    def finish(self, patches, directory) -> None:
        for item in patches:
            item.stop()
        directory.cleanup()

    def test_stalled_web_server_makes_the_watcher_stop_the_workers_then_ask_the_server_to_stop_waiting(self) -> None:
        coordinator = LifecycleCoordinator()
        order: list[str] = []
        events, request, finished, patches, directory = run_watcher(coordinator)
        self.addCleanup(self.finish, patches, directory)

        def stop_workers() -> None:
            order.append("workers")
            coordinator.claim_worker_shutdown()
            coordinator.mark_worker_shutdown_done()

        def force_exit() -> None:
            order.append("force_exit")
            finished.set()

        start_shutdown_request_watcher(
            lambda: order.append("signal"),
            worker_shutdown_callback=stop_workers,
            force_exit_callback=force_exit,
            server_state_callback=lambda: {"open_connections": 2, "running_request_task_count": 1},
            stall_detection_seconds=0.1,
            process_exit_grace_seconds=0.05,
        )
        request.touch()
        self.assertTrue(finished.wait(3))
        self.assertEqual(order, ["signal", "workers", "force_exit"])
        names = [name for name, _ in events]
        self.assertIn("web_server_shutdown_stalled", names)
        stalled = dict(events)["web_server_shutdown_stalled"]
        self.assertEqual(stalled["server_state"]["open_connections"], 2)
        self.assertTrue(stalled["thread_stacks"])
        self.assertIn("shutdown_elapsed_ms", stalled)
        self.assertEqual(coordinator.forced_shutdown_stages().count("web_server"), 1)
        self.assertNotIn("web_server_reached_lifespan_shutdown", names)

    def test_healthy_web_server_that_reaches_lifespan_shutdown_is_left_alone(self) -> None:
        coordinator = LifecycleCoordinator()
        events, request, finished, patches, directory = run_watcher(coordinator)
        self.addCleanup(self.finish, patches, directory)
        fallback = threading.Event()

        def server_reaches_lifespan() -> None:
            threading.Timer(0.05, lambda: (coordinator.claim_worker_shutdown(), coordinator.mark_worker_shutdown_done())).start()

        start_shutdown_request_watcher(
            server_reaches_lifespan,
            worker_shutdown_callback=fallback.set,
            force_exit_callback=fallback.set,
            stall_detection_seconds=2.0,
            process_exit_grace_seconds=30.0,
        )
        request.touch()
        deadline = threading.Event()
        deadline.wait(1.0)
        self.assertFalse(fallback.is_set())
        self.assertIn("web_server_reached_lifespan_shutdown", [name for name, _ in events])
        self.assertEqual(coordinator.forced_shutdown_stages(), ())

    def test_exit_guard_only_ends_an_idle_process_whose_workers_have_stopped(self) -> None:
        for scenario in ("active_operation", "idle"):
            with self.subTest(scenario):
                coordinator = LifecycleCoordinator()
                events, request, finished, patches, directory = run_watcher(coordinator)
                exited = threading.Event()
                release = threading.Event()
                entered = threading.Event()
                if scenario == "active_operation":
                    def hold() -> None:
                        with coordinator.critical_operation("write"):
                            entered.set()
                            release.wait(5)
                    threading.Thread(target=hold, daemon=True).start()
                    entered.wait(2)

                def lifespan() -> None:
                    coordinator.claim_worker_shutdown()
                    for worker in REQUIRED_WORKERS:
                        coordinator.record_worker_termination(worker, True)
                    coordinator.mark_worker_shutdown_done()

                try:
                    with patch("nicegui_app.process_lifecycle.write_shutdown_status") as write_status:
                        start_shutdown_request_watcher(
                            lifespan,
                            worker_shutdown_callback=lambda: None,
                            force_exit_callback=lambda: None,
                            final_exit_callback=exited.set,
                            drain_timeout_seconds=0.05,
                            stall_detection_seconds=1.0,
                            process_exit_grace_seconds=0.05,
                        )
                        request.touch()
                        waited = exited.wait(1.5)
                    names = [name for name, _ in events]
                    self.assertIn("process_exit_stalled", names)
                    if scenario == "idle":
                        self.assertTrue(waited)
                        write_status.assert_called_once_with("forced", {"process_exit": "stalled"})
                    else:
                        self.assertFalse(waited)
                        self.assertIn("process_exit_guard_declined", names)
                        write_status.assert_not_called()
                finally:
                    release.set()
                    self.finish(patches, directory)


class WorkerShutdownOnceTests(unittest.TestCase):
    def test_concurrent_callers_stop_each_worker_exactly_once(self) -> None:
        coordinator = LifecycleCoordinator()
        calls = {"market": 0, "research": 0}
        gate = threading.Event()

        def stop_market() -> bool:
            calls["market"] += 1
            gate.wait(0.3)
            return True

        def stop_research() -> ResearchWorkerStopOutcome:
            calls["research"] += 1
            return ResearchWorkerStopOutcome.STOPPED

        async def both() -> None:
            await asyncio.gather(application.stop_background_workers(), application.stop_background_workers())

        with patch("nicegui_app.main.lifecycle", coordinator), patch(
            "nicegui_app.main.stop_market_refresh_worker", stop_market
        ), patch("nicegui_app.main.stop_research_worker", stop_research), patch(
            "nicegui_app.main.write_shutdown_status"
        ) as write_status, patch("nicegui_app.main.log_event"), patch("nicegui_app.main.log_shutdown_stage"):
            asyncio.run(both())
        self.assertEqual(calls, {"market": 1, "research": 1})
        write_status.assert_called_once()
        self.assertTrue(coordinator.worker_shutdown_finished())

    def test_stalled_web_server_is_reported_as_forced_not_graceful(self) -> None:
        coordinator = LifecycleCoordinator()
        coordinator.record_forced_shutdown("web_server")
        with patch("nicegui_app.main.lifecycle", coordinator), patch(
            "nicegui_app.main.stop_market_refresh_worker", return_value=True
        ), patch("nicegui_app.main.stop_research_worker", return_value=ResearchWorkerStopOutcome.STOPPED), patch(
            "nicegui_app.main.write_shutdown_status"
        ) as write_status, patch("nicegui_app.main.log_event"), patch("nicegui_app.main.log_shutdown_stage"):
            asyncio.run(application.stop_background_workers())
        write_status.assert_called_once_with(
            "forced",
            {"market_refresh_worker": "stopped", "supplemental_research_worker": "stopped", "web_server": "stalled"},
        )

    def test_failed_worker_shutdown_is_still_marked_done_so_nothing_waits_forever(self) -> None:
        coordinator = LifecycleCoordinator()
        with patch("nicegui_app.main.lifecycle", coordinator), patch(
            "nicegui_app.main.stop_market_refresh_worker", side_effect=RuntimeError("boom")
        ), patch("nicegui_app.main.stop_research_worker", return_value=ResearchWorkerStopOutcome.STOPPED), patch(
            "nicegui_app.main.write_shutdown_status"
        ), patch("nicegui_app.main.log_event"), patch("nicegui_app.main.log_shutdown_stage"):
            with self.assertRaises(BaseExceptionGroup):
                asyncio.run(application.stop_background_workers())
        self.assertTrue(coordinator.worker_shutdown_finished())


class BoundedServerShutdownConfigurationTests(unittest.TestCase):
    def test_installed_uvicorn_supports_the_graceful_shutdown_timeout(self) -> None:
        self.assertIn("timeout_graceful_shutdown", inspect.signature(uvicorn.Config.__init__).parameters)

    def test_application_passes_a_bounded_timeout_to_the_server(self) -> None:
        source = Path(application.__file__).read_text(encoding="utf-8")
        self.assertIn("timeout_graceful_shutdown=SERVER_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS", source)
        self.assertGreater(SERVER_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS, 0)
        self.assertLessEqual(SERVER_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS + SERVER_STALL_DETECTION_MARGIN_SECONDS, 15)

    def test_yahoo_sessions_are_closed_when_present_and_ignored_when_absent(self) -> None:
        from nicegui_app.services import yahoo

        class Session:
            closed = 0

            def close(self) -> None:
                Session.closed += 1

        class Data:
            _session = Session()

        class Meta(type):
            _instances = {object: Data()}

        class FakeYfData(metaclass=Meta):
            pass

        with patch("yfinance.data.YfData", FakeYfData):
            self.assertEqual(yahoo.close_yahoo_sessions(), 1)
        self.assertEqual(Session.closed, 1)
        Meta._instances = {}
        with patch("yfinance.data.YfData", FakeYfData):
            self.assertEqual(yahoo.close_yahoo_sessions(), 0)


class ExitSafetyReviewTests(unittest.TestCase):
    """Review items: no forced exit during protected work, no admission after shutdown, confirmed workers first."""

    def finished(self, coordinator: LifecycleCoordinator, confirmed=REQUIRED_WORKERS) -> None:
        coordinator.claim_worker_shutdown()
        for worker in confirmed:
            coordinator.record_worker_termination(worker, True)
        coordinator.mark_worker_shutdown_done()

    def test_clearance_requires_closed_admission_idle_database_no_issues_and_both_workers_confirmed(self) -> None:
        coordinator = LifecycleCoordinator()
        self.finished(coordinator)
        self.assertFalse(coordinator.final_exit_cleared(), "admission must be closed first")
        coordinator.begin_shutdown()
        self.assertTrue(coordinator.final_exit_cleared())
        for missing in REQUIRED_WORKERS:
            partial = LifecycleCoordinator()
            partial.begin_shutdown()
            self.finished(partial, confirmed=tuple(w for w in REQUIRED_WORKERS if w != missing))
            self.assertFalse(partial.final_exit_cleared(), f"{missing} unconfirmed must block the exit")
        unconfirmed = LifecycleCoordinator()
        unconfirmed.begin_shutdown()
        self.finished(unconfirmed)
        unconfirmed.record_worker_termination(REQUIRED_WORKERS[0], False)
        self.assertFalse(unconfirmed.final_exit_cleared())
        issue = LifecycleCoordinator()
        issue.begin_shutdown()
        self.finished(issue)
        issue.record_shutdown_issue("market_refresh_worker")
        self.assertFalse(issue.final_exit_cleared())
        busy = LifecycleCoordinator()
        busy.begin_shutdown()
        self.finished(busy)
        release = threading.Event()
        entered = threading.Event()
        # An operation admitted before shutdown that outlived the drain.
        early = LifecycleCoordinator()

        def hold() -> None:
            with early.critical_operation("financial_write"):
                entered.set()
                release.wait(5)

        threading.Thread(target=hold, daemon=True).start()
        entered.wait(2)
        early.begin_shutdown()
        self.finished(early)
        self.assertFalse(early.final_exit_cleared(), "an active protected operation must block the exit")
        release.set()
        deadline = threading.Event()
        for _ in range(50):
            if early.final_exit_cleared():
                break
            deadline.wait(0.05)
        self.assertTrue(early.final_exit_cleared())

    def test_no_protected_write_can_be_admitted_once_clearance_is_granted(self) -> None:
        coordinator = LifecycleCoordinator()
        coordinator.begin_shutdown()
        self.finished(coordinator)
        admitted_after_clearance = []
        cleared = threading.Event()
        stop = threading.Event()

        def hammer() -> None:
            while not stop.is_set():
                try:
                    with coordinator.critical_operation("late_write"):
                        if cleared.is_set():
                            admitted_after_clearance.append(1)
                except ShutdownInProgress:
                    pass

        threads = [threading.Thread(target=hammer, daemon=True) for _ in range(4)]
        for thread in threads:
            thread.start()
        self.assertTrue(coordinator.final_exit_cleared())
        cleared.set()
        threading.Event().wait(0.2)
        stop.set()
        for thread in threads:
            thread.join(1)
        self.assertEqual(admitted_after_clearance, [])
        with self.assertRaises(ShutdownInProgress):
            with coordinator.critical_operation("another_late_write"):
                pass

    def test_exit_guard_is_not_used_when_the_watcher_declines(self) -> None:
        coordinator = LifecycleCoordinator()
        events, request, finished, patches, directory = run_watcher(coordinator)
        self.addCleanup(lambda: ([p.stop() for p in patches], directory.cleanup()))
        exited = threading.Event()

        def lifespan() -> None:
            # Only one of the two workers is confirmed (the other is unconfirmed).
            coordinator.claim_worker_shutdown()
            coordinator.record_worker_termination(REQUIRED_WORKERS[0], True)
            coordinator.record_worker_termination(REQUIRED_WORKERS[1], False)
            coordinator.record_shutdown_issue(REQUIRED_WORKERS[1])
            coordinator.mark_worker_shutdown_done()

        with patch("nicegui_app.process_lifecycle.write_shutdown_status") as write_status:
            start_shutdown_request_watcher(
                lifespan,
                worker_shutdown_callback=lambda: None,
                force_exit_callback=lambda: None,
                final_exit_callback=exited.set,
                stall_detection_seconds=1.0,
                process_exit_grace_seconds=0.05,
            )
            request.touch()
            self.assertFalse(exited.wait(1.0))
        self.assertIn("process_exit_guard_declined", [name for name, _ in events])
        write_status.assert_not_called()

    def test_yahoo_session_is_not_closed_while_a_protected_operation_is_active(self) -> None:
        coordinator = LifecycleCoordinator()
        entered = threading.Event()
        release = threading.Event()

        def hold() -> None:
            with coordinator.critical_operation("financial_write"):
                entered.set()
                release.wait(5)

        threading.Thread(target=hold, daemon=True).start()
        entered.wait(2)
        coordinator.begin_shutdown()
        try:
            with patch("nicegui_app.main.lifecycle", coordinator), patch(
                "nicegui_app.main.stop_market_refresh_worker", return_value=True
            ), patch("nicegui_app.main.stop_research_worker", return_value=ResearchWorkerStopOutcome.STOPPED), patch(
                "nicegui_app.main.write_shutdown_status"
            ), patch("nicegui_app.main.log_event"), patch("nicegui_app.main.log_shutdown_stage") as stage, patch(
                "nicegui_app.services.yahoo.close_yahoo_sessions"
            ) as close:
                asyncio.run(application.stop_background_workers())
            close.assert_not_called()
            self.assertIn("outbound_http_sessions_close_skipped", [call.args[0] for call in stage.call_args_list])
        finally:
            release.set()

    def test_both_workers_are_recorded_as_confirmed_after_a_normal_worker_shutdown(self) -> None:
        coordinator = LifecycleCoordinator()
        coordinator.begin_shutdown()
        with patch("nicegui_app.main.lifecycle", coordinator), patch(
            "nicegui_app.main.stop_market_refresh_worker", return_value=True
        ), patch("nicegui_app.main.stop_research_worker", return_value=ResearchWorkerStopOutcome.STOPPED), patch(
            "nicegui_app.main.write_shutdown_status"
        ), patch("nicegui_app.main.log_event"), patch("nicegui_app.main.log_shutdown_stage"):
            asyncio.run(application.stop_background_workers())
        self.assertTrue(coordinator.final_exit_cleared())

    def test_unconfirmed_worker_blocks_clearance(self) -> None:
        coordinator = LifecycleCoordinator()
        coordinator.begin_shutdown()
        with patch("nicegui_app.main.lifecycle", coordinator), patch(
            "nicegui_app.main.stop_market_refresh_worker", return_value=False
        ), patch("nicegui_app.main.stop_research_worker", return_value=ResearchWorkerStopOutcome.STOPPED), patch(
            "nicegui_app.main.write_shutdown_status"
        ), patch("nicegui_app.main.log_event"), patch("nicegui_app.main.log_shutdown_stage"):
            asyncio.run(application.stop_background_workers())
        self.assertFalse(coordinator.final_exit_cleared())

    def test_thread_stack_diagnostics_carry_no_values_only_locations(self) -> None:
        import json
        import re

        secret = "sk-PRIVATE-API-KEY-9f3a"
        holding = {"ticker": "PRIVATE-HOLDING", "shares": 12345.678}
        ready = threading.Event()
        release = threading.Event()

        def worker_with_secrets(api_key=secret, portfolio=holding) -> None:
            token = "bearer-" + secret
            ready.set()
            release.wait(5)
            return token, api_key, portfolio

        thread = threading.Thread(target=worker_with_secrets, name="diagnostic-subject", daemon=True)
        thread.start()
        ready.wait(2)
        try:
            text = json.dumps(format_thread_stacks())
        finally:
            release.set()
        for forbidden in (secret, "PRIVATE-HOLDING", "12345.678", "bearer-"):
            self.assertNotIn(forbidden, text)
        subject = next(item for item in format_thread_stacks() if item["thread"] == "diagnostic-subject")
        self.assertTrue(all(re.fullmatch(r"[\w.\-]+:\d+ [\w<>.]+", frame) for frame in subject["stack"]), subject)

    def test_status_file_written_by_the_application_maps_to_the_launcher_exit_codes(self) -> None:
        import os
        import shutil
        import subprocess

        if os.name != "nt" or not shutil.which("powershell"):
            self.skipTest("Windows PowerShell is required")
        root = Path(__file__).resolve().parents[1]
        cases = {
            ("graceful", "stopped"): 0,
            ("forced", "stalled"): 2,       # web server stalled or process exit guard used
            ("unconfirmed", "unconfirmed"): 3,
            ("failed", "failed"): 1,
        }
        with tempfile.TemporaryDirectory() as directory:
            results = {}
            for (outcome, detail), expected in cases.items():
                status = Path(directory) / f"{outcome}.json"
                with patch.dict("os.environ", {"NICEGUI_SHUTDOWN_STATUS_FILE": str(status)}):
                    write_shutdown_status(outcome, {"web_server": detail, "process_exit": detail})
                results[outcome] = (str(status), expected)
            command = r"""
$source = Get-Content -Raw -LiteralPath $env:TRACKER_LAUNCHER_SCRIPT
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$errors)
foreach ($name in @("Read-ApplicationShutdownStatus", "Get-IntentionalShutdownExitCode")) {
    $definition = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name }, $true)
    if ($null -eq $definition) { throw "Missing function $name" }
    Invoke-Expression $definition.Extent.Text
}
foreach ($pair in ($env:TRACKER_STATUS_CASES | ConvertFrom-Json).PSObject.Properties) {
    $status = Read-ApplicationShutdownStatus -Path $pair.Value.path
    $code = Get-IntentionalShutdownExitCode -ApplicationStatus $status -ServerExitCode 0 -ForcedTreeTermination $false -TreeTerminationConfirmed $true
    if ($status.outcome -ne $pair.Name -or $code -ne $pair.Value.expected) { throw "$($pair.Name): outcome $($status.outcome) code $code, expected $($pair.Value.expected)" }
}
"""
            environment = os.environ.copy()
            environment["TRACKER_LAUNCHER_SCRIPT"] = str(root / "run_nicegui.ps1")
            environment["TRACKER_STATUS_CASES"] = json.dumps({k: {"path": v[0], "expected": v[1]} for k, v in results.items()})
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                capture_output=True, text=True, env=environment, timeout=60,
            )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
