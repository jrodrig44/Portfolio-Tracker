"""Disposable-instance harness, loaded by Python at interpreter start via PYTHONPATH (tests/test_shutdown_integration.py).

It lets the *real* ``nicegui_app/main.py`` run unmodified, as ``python main.py``, from a throw-away project copy while:
  * refusing every non-loopback socket connection and name lookup (no external request can leave the machine);
  * binding the web server to loopback only;
  * optionally adding fault routes and a slow market refresh, selected with HARNESS_* variables.
It must never be on PYTHONPATH for a real run.
"""
import os
import socket
import sys
import time

if os.environ.get("PORTFOLIO_SHUTDOWN_HARNESS") == "1":
    _real_connect = socket.socket.connect
    _real_getaddrinfo = socket.getaddrinfo

    def _loopback(host):
        return isinstance(host, str) and (host in {"localhost", "::1"} or host.startswith("127."))

    def _guarded_connect(self, address):
        if isinstance(address, tuple) and address and not _loopback(address[0]):
            raise OSError("harness: outbound connection to %r is blocked" % (address[0],))
        return _real_connect(self, address)

    def _guarded_getaddrinfo(host, *args, **kwargs):
        if host not in (None, "", "0.0.0.0") and not _loopback(host):
            raise socket.gaierror("harness: name lookup for %r is blocked" % (host,))
        return _real_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = _guarded_connect
    socket.getaddrinfo = _guarded_getaddrinfo

    import nicegui.ui as _ui_module

    _original_run = _ui_module.run

    def _harness_run(**kwargs):
        import asyncio

        from nicegui import app
        from nicegui_app.process_lifecycle import lifecycle

        if os.environ.get("HARNESS_ROUTES") == "1":
            @app.get("/__stall")
            async def _stall():
                # A request task that ignores its first cancellation, like a stuck background task.
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    if os.environ.get("HARNESS_SWALLOW_CANCEL") == "1":
                        await asyncio.sleep(3600)
                    raise
                return "never"

            @app.get("/__protected")
            async def _protected(seconds: float = 2.0):
                def work():
                    with lifecycle.critical_operation("harness_protected_write"):
                        time.sleep(seconds)
                await asyncio.to_thread(work)
                return "done"

            @app.get("/__thread")
            async def _thread():
                import threading

                # A non-daemon background thread that never ends: Python waits for it at interpreter exit.
                threading.Thread(target=lambda: time.sleep(3600), name="harness-stuck-thread").start()
                return "started"

            @app.get("/__ping")
            async def _ping():
                return "pong"

        refresh_seconds = float(os.environ.get("HARNESS_MARKET_REFRESH_SECONDS", "0") or 0)
        if refresh_seconds > 0:
            from nicegui_app import market_refresh_worker as market

            def _slow_run_once(self):
                time.sleep(refresh_seconds)

            market.MarketRefreshWorker.run_once = _slow_run_once
            market._worker.check_interval_seconds = 0.2
        return _original_run(**{**kwargs, "host": "127.0.0.1"})

    _ui_module.run = _harness_run
