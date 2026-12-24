"""Shutdown behaviour of the real NiceGUI application, run as disposable instances.

Every test copies the project (code only: no data, logs, .env or git history) into a temporary directory and starts
``nicegui_app/main.py`` there with tests/shutdown_harness/sitecustomize.py on PYTHONPATH. The harness binds loopback only
and refuses every non-loopback connection, so no production database, credential or external service is touched.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = Path(__file__).resolve().parent / "shutdown_harness"
IS_WINDOWS = os.name == "nt"
# Windows PowerShell 5.1 ships with Windows 10 and 11; PowerShell 7 is optional. Exercise whichever are installed.
SHELLS = [name for name in ("powershell", "pwsh") if shutil.which(name)]
STARTUP_TIMEOUT = 90.0
_IGNORE = shutil.ignore_patterns(
    ".git", "data", "logs", "tests", "__pycache__", ".nicegui", ".streamlit", ".env", ".env.*", "Copy.env", "smoke",
    "Statements", "docs", "validation", "node_modules", "*.md", "*.bat",
)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _scrubbed_environment() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not re.search(r"API_KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", key, re.IGNORECASE)
        and not key.upper().startswith(("PORTFOLIO_", "NICEGUI_"))
    }


class Instance:
    """One disposable application instance in its own project copy."""

    def __init__(self, **harness: str) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="pt-shutdown-")).resolve()
        self.project = self.directory / "project"
        shutil.copytree(ROOT, self.project, ignore=_IGNORE)
        self.port = _free_port()
        token = uuid.uuid4().hex
        temp = Path(tempfile.gettempdir())
        self.request = temp / f"portfolio-tracker-stop-{token}.request"
        self.waiting = temp / f"portfolio-tracker-stop-{token}.waiting"
        self.status = temp / f"portfolio-tracker-stop-{token}.json"
        environment = _scrubbed_environment()
        environment.update(
            PORTFOLIO_TRACKER_PORT=str(self.port),
            PORTFOLIO_TRACKER_SKIP_DOTENV="1",
            PORTFOLIO_SHUTDOWN_HARNESS="1",
            HARNESS_ROUTES="1",
            PYTHONPATH=str(HARNESS),
            NICEGUI_SHUTDOWN_REQUEST_FILE=str(self.request),
            NICEGUI_SHUTDOWN_WAIT_FILE=str(self.waiting),
            NICEGUI_SHUTDOWN_STATUS_FILE=str(self.status),
            PYTHONUNBUFFERED="1",
        )
        environment.update(harness)
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS) if IS_WINDOWS else 0
        self.output = open(self.directory / "output.txt", "wb")
        self.process = subprocess.Popen(
            [sys.executable, str(self.project / "nicegui_app" / "main.py")],
            cwd=self.project,
            env=environment,
            stdout=self.output,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=flags,
        )

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def wait_ready(self) -> None:
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise AssertionError(f"instance exited during startup ({self.process.returncode}):\n{self.tail()}")
            try:
                with urllib.request.urlopen(self.url + "/__ping", timeout=2) as response:
                    if response.status == 200:
                        return
            except OSError:
                time.sleep(0.25)
        raise AssertionError("instance did not become ready:\n" + self.tail())

    def tail(self) -> str:
        self.output.flush()
        return (self.directory / "output.txt").read_text(errors="replace")[-3000:]

    def request_shutdown(self) -> float:
        self.request.touch()
        return time.monotonic()

    def wait_exit(self, timeout: float) -> int:
        try:
            return self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AssertionError(f"instance did not exit within {timeout}s:\n{self.tail()}\n{self.events_summary()}")

    def events(self) -> list[dict]:
        records: list[dict] = []
        for path in sorted((self.project / "logs").glob("nicegui.*.jsonl")):
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    records.append(json.loads(line))
                except ValueError:
                    pass
        return records

    def events_summary(self) -> str:
        return " > ".join(record.get("event", "?") for record in self.events() if any(word in record.get("event", "") for word in ("shutdown", "stall", "drain", "worker_stop", "exit")))

    def names(self) -> list[str]:
        return [record.get("event", "") for record in self.events()]

    def wait_for_event(self, name: str, timeout: float = 30.0, **match: object) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for record in self.events():
                if record.get("event") == name and all(record.get(k) == v for k, v in match.items()):
                    return record
            time.sleep(0.1)
        raise AssertionError(f"event {name} {match} was not logged:\n{self.events_summary()}")

    def outcome(self) -> dict:
        return json.loads(self.status.read_text(encoding="utf-8"))

    def kill_tree(self) -> None:
        """Test cleanup only: end this test's own disposable instance and its children (never anything else)."""
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], capture_output=True)
        else:
            self.process.kill()

    def close(self) -> None:
        if self.process.poll() is None:  # only ever this test's own disposable instance
            self.kill_tree()
            self.process.wait(timeout=15)
        self.output.close()
        for path in (self.request, self.waiting, self.status):
            path.unlink(missing_ok=True)
        shutil.rmtree(self.directory, ignore_errors=True)


def open_websocket(port: int) -> socket.socket:
    """An open WebSocket (what a browser tab holds) to the NiceGUI Socket.IO endpoint."""
    connection = socket.create_connection(("127.0.0.1", port), timeout=10)
    connection.sendall(
        b"GET /_nicegui_ws/socket.io/?EIO=4&transport=websocket HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
        b"Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n"
    )
    reply = b""
    while b"\r\n\r\n" not in reply:
        chunk = connection.recv(4096)
        if not chunk:
            break
        reply += chunk
    assert reply.startswith(b"HTTP/1.1 101"), reply[:200]
    return connection


def get_in_background(url: str, sink: dict) -> threading.Thread:
    def fetch() -> None:
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                sink["status"], sink["body"] = response.status, response.read().decode()
        except Exception as exc:  # recorded for the assertion
            sink["error"] = repr(exc)

    thread = threading.Thread(target=fetch, daemon=True)
    thread.start()
    return thread


class DisposableShutdownTests(unittest.TestCase):
    def start(self, **harness: str) -> Instance:
        instance = Instance(**harness)
        self.addCleanup(instance.close)
        instance.wait_ready()
        return instance

    def assert_ordered(self, instance: Instance, expected: list[str]) -> None:
        names = instance.names()
        position = -1
        for name in expected:
            self.assertIn(name, names[position + 1:], f"{name} missing or out of order:\n{instance.events_summary()}")
            position = names.index(name, position + 1)

    STAGES = [
        "shutdown_requested", "shutdown_request_acknowledged", "protected_operation_drain_completed",
        "application_shutdown_callback_completed", "worker_shutdown_started", "web_server_reached_lifespan_shutdown",
        "application_shutdown_workers_completed", "shutdown_process_exit",
    ]

    def test_normal_shutdown_is_graceful_ordered_and_timed(self) -> None:
        instance = self.start()
        instance.request_shutdown()
        self.assertEqual(instance.wait_exit(40), 0)
        self.assert_ordered(instance, self.STAGES)
        self.assertEqual(instance.outcome()["outcome"], "graceful")
        self.assertNotIn("web_server_shutdown_stalled", instance.names())
        stage = instance.wait_for_event("worker_shutdown_started")
        self.assertIsInstance(stage["shutdown_elapsed_ms"], float)
        exit_record = instance.wait_for_event("shutdown_process_exit")
        self.assertEqual(exit_record["final_shutdown_outcome"], "graceful")

    def test_open_browser_style_connections_do_not_stall_shutdown(self) -> None:
        instance = self.start()
        websocket = open_websocket(instance.port)
        self.addCleanup(websocket.close)
        keepalive = socket.create_connection(("127.0.0.1", instance.port), timeout=10)
        self.addCleanup(keepalive.close)
        keepalive.sendall(b"GET /__ping HTTP/1.1\r\nHost: x\r\nConnection: keep-alive\r\n\r\n")
        keepalive.recv(4096)
        started = instance.request_shutdown()
        self.assertEqual(instance.wait_exit(40), 0)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(instance.outcome()["outcome"], "graceful")

    def test_active_market_refresh_is_allowed_to_finish_first(self) -> None:
        instance = self.start(HARNESS_MARKET_REFRESH_SECONDS="2.5")
        instance.wait_for_event("protected_operation_started", operation_name="market_refresh")
        instance.request_shutdown()
        self.assertEqual(instance.wait_exit(40), 0)
        names = instance.names()
        self.assertLess(
            max(i for i, record in enumerate(instance.events()) if record.get("event") == "protected_operation_completed"
                and record.get("operation_name") == "market_refresh"),
            names.index("application_shutdown_callback_requested"),
        )
        drain = instance.wait_for_event("protected_operation_drain_completed")
        self.assertGreater(drain["duration_ms"], 500)
        self.assertEqual(instance.outcome()["outcome"], "graceful")

    def test_active_protected_database_operation_completes_before_shutdown(self) -> None:
        instance = self.start()
        result: dict = {}
        thread = get_in_background(instance.url + "/__protected?seconds=3", result)
        instance.wait_for_event("protected_operation_started", operation_name="harness_protected_write")
        instance.request_shutdown()
        thread.join(30)
        self.assertEqual(json.loads(result.get("body", "null")), "done", result)
        self.assertEqual(instance.wait_exit(40), 0)
        self.assertGreater(instance.wait_for_event("protected_operation_drain_completed")["duration_ms"], 1000)
        completed = instance.events()
        write_done = next(i for i, r in enumerate(completed) if r.get("event") == "protected_operation_completed"
                          and r.get("operation_name") == "harness_protected_write")
        callback = next(i for i, r in enumerate(completed) if r.get("event") == "application_shutdown_callback_requested")
        self.assertLess(write_done, callback)

    def test_stalled_request_task_is_bounded_and_workers_still_stop(self) -> None:
        instance = self.start()
        result: dict = {}
        get_in_background(instance.url + "/__stall", result)
        time.sleep(1.0)
        started = instance.request_shutdown()
        self.assertEqual(instance.wait_exit(45), 0)
        self.assertLess(time.monotonic() - started, 35)
        self.assert_ordered(instance, ["shutdown_requested", "worker_shutdown_started", "application_shutdown_workers_completed"])

    def test_stuck_background_thread_cannot_make_the_process_hang_after_workers_stop(self) -> None:
        instance = self.start()
        with urllib.request.urlopen(instance.url + "/__thread", timeout=10) as response:
            self.assertEqual(response.status, 200)
        started = instance.request_shutdown()
        self.assertEqual(instance.wait_exit(60), 0)
        self.assertLess(time.monotonic() - started, 50)
        names = instance.names()
        self.assertIn("application_shutdown_workers_completed", names)
        self.assertIn("process_exit_stalled", names)
        self.assertIn("process_exit_guard_exiting", names)
        self.assertEqual(instance.outcome()["outcome"], "forced")
        self.assertEqual(instance.outcome()["workers"], {"process_exit": "stalled"})
        stalled = instance.wait_for_event("process_exit_stalled")
        self.assertTrue(any(item["thread"] == "harness-stuck-thread" for item in stalled["thread_stacks"]))

    def test_research_worker_child_is_stopped_cooperatively(self) -> None:
        instance = self.start()
        instance.request_shutdown()
        self.assertEqual(instance.wait_exit(40), 0)
        names = instance.names()
        self.assertIn("research_worker_stop_completed", names)
        self.assertNotIn("research_worker_force_stopped", names)
        self.assertEqual(instance.outcome()["workers"]["supplemental_research_worker"], "stopped")

    def test_repeated_start_and_stop_cycles_stay_graceful(self) -> None:
        for _ in range(3):
            instance = Instance()
            try:
                instance.wait_ready()
                instance.request_shutdown()
                self.assertEqual(instance.wait_exit(40), 0, instance.events_summary())
                self.assertEqual(instance.outcome()["outcome"], "graceful")
            finally:
                instance.close()

    def test_unrelated_processes_are_unaffected(self) -> None:
        bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.addCleanup(lambda: bystander.poll() is None and bystander.kill())
        other = self.start()
        target = self.start()
        target.request_shutdown()
        self.assertEqual(target.wait_exit(40), 0)
        self.assertIsNone(bystander.poll())
        self.assertIsNone(other.process.poll())
        with urllib.request.urlopen(other.url + "/__ping", timeout=5) as response:
            self.assertEqual(response.status, 200)
        other.request_shutdown()
        self.assertEqual(other.wait_exit(40), 0)

    @unittest.skipUnless(IS_WINDOWS, "the hidden-launcher stop script is a Windows PowerShell tool")
    def test_hidden_process_is_stopped_by_the_stop_script(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell=shell):
                instance = Instance()
                try:
                    instance.wait_ready()
                    completed = self.run_stop_script(shell, instance, 60)
                    self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
                    self.assertIn("acknowledged", completed.stdout)
                    self.assertIsNotNone(instance.process.poll())
                finally:
                    instance.close()

    @unittest.skipUnless(IS_WINDOWS, "the hidden-launcher stop script is a Windows PowerShell tool")
    def test_stop_script_distinguishes_acknowledged_but_stalled_from_unacknowledged(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell=shell):
                instance = Instance()
                try:
                    instance.wait_ready()
                    with urllib.request.urlopen(instance.url + "/__thread", timeout=10) as response:
                        self.assertEqual(response.status, 200)
                    completed = self.run_stop_script(shell, instance, 4)
                    self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
                    self.assertIn("ACKNOWLEDGED BUT STALLED", completed.stdout)
                    self.assertNotIn("did NOT acknowledge", completed.stdout)
                    self.assertEqual(instance.wait_exit(60), 0)  # the in-process exit guard ends it; nothing was killed
                    self.assertIn("process_exit_guard_exiting", instance.names())
                finally:
                    instance.close()

    def run_stop_script(self, shell: str, instance: Instance, timeout_seconds: int) -> subprocess.CompletedProcess:
        return subprocess.run(
            [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(instance.project / "stop_portfolio_tracker.ps1"),
             "-Port", str(instance.port), "-TimeoutSeconds", str(timeout_seconds), "-ProjectRoot", str(instance.project)],
            capture_output=True, text=True, timeout=180,
        )

    @unittest.skipUnless(IS_WINDOWS, "the stop script is a Windows PowerShell tool")
    def test_stop_script_reports_a_request_the_application_never_acknowledged(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell=shell):
                # The acknowledgement marker cannot be created (its directory does not exist), so the request is
                # never acknowledged; a stuck thread keeps the process alive past the script's short timeout.
                missing = Path(tempfile.gettempdir()) / f"no-such-dir-{uuid.uuid4().hex}" / "x.waiting"
                instance = Instance(NICEGUI_SHUTDOWN_WAIT_FILE=str(missing))
                try:
                    instance.wait_ready()
                    with urllib.request.urlopen(instance.url + "/__thread", timeout=10) as response:
                        self.assertEqual(response.status, 200)
                    completed = self.run_stop_script(shell, instance, 3)
                    self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
                    self.assertIn("did NOT acknowledge", completed.stdout)
                    self.assertNotIn("ACKNOWLEDGED BUT STALLED", completed.stdout)
                    # An unwritable acknowledgement is an outstanding shutdown issue, so the in-process exit guard
                    # must decline to end the process; the test's own cleanup ends this disposable instance.
                    instance.wait_for_event("process_exit_guard_declined", timeout=45)
                    self.assertIsNone(instance.process.poll())
                finally:
                    instance.close()

    @unittest.skipUnless(IS_WINDOWS, "the stop script is a Windows PowerShell tool")
    def test_stop_script_reports_an_acknowledged_request_still_draining(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell=shell):
                instance = Instance()
                try:
                    instance.wait_ready()
                    result: dict = {}
                    get_in_background(instance.url + "/__protected?seconds=12", result)
                    instance.wait_for_event("protected_operation_started", operation_name="harness_protected_write")
                    completed = self.run_stop_script(shell, instance, 4)
                    self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
                    self.assertIn("still listening", completed.stdout)
                    self.assertIn("draining a protected database operation", completed.stdout)
                    self.assertEqual(instance.wait_exit(60), 0)  # the write completed; nothing was killed
                    self.assertEqual(json.loads(result.get("body", "null")), "done")
                finally:
                    instance.close()


if __name__ == "__main__":
    unittest.main()
