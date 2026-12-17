"""Deterministically reproduce the original flag/ack assertion race."""
import tempfile,threading
from pathlib import Path
from unittest.mock import patch
from nicegui_app.process_lifecycle import LifecycleCoordinator,start_shutdown_request_watcher
coordinator=LifecycleCoordinator();reached=threading.Event();release=threading.Event();callback=threading.Event()
original=Path.touch
with tempfile.TemporaryDirectory() as directory:
    request=Path(directory)/'stop.request';waiting=Path(directory)/'stop.waiting'
    def pause_ack(path,*args,**kwargs):
        """Hold the watcher at the exact operation following begin_shutdown."""
        if path==waiting:
            reached.set()
            if not release.wait(2): raise RuntimeError('Acknowledgment synchronization timeout')
        return original(path,*args,**kwargs)
    with patch('nicegui_app.process_lifecycle.lifecycle',coordinator),patch.dict('os.environ',{'NICEGUI_SHUTDOWN_REQUEST_FILE':str(request),'NICEGUI_SHUTDOWN_WAIT_FILE':str(waiting)}),patch.object(Path,'touch',pause_ack):
        with coordinator.critical_operation('save'):
            start_shutdown_request_watcher(callback.set);request.touch()
            assert reached.wait(2)
            assert coordinator.is_shutting_down and not waiting.is_file()
            try: assert waiting.is_file()
            except AssertionError: print('Original assertion reproduced: AssertionError: waiting.is_file() is False while is_shutting_down is True')
            release.set()
        assert callback.wait(2)
print('Worker callback completed; marked temporary directory cleaned')
