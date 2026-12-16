"""Windows-only ownership guard for launcher integration tests.

A private kill-on-close Job Object owns the supervising shell and descendants.
The shell waits for assignment before launching children. Kernel membership is
PID-reuse safe; production PID/creation-time assertions are still exercised.
All handles/streams close before bounded transient file-lock cleanup. Cleanup
errors are attached to the original exception, never substituted for it.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


class _BasicLimits(ctypes.Structure):
    _fields_ = [('ProcessTime',ctypes.c_longlong),('JobTime',ctypes.c_longlong),
                ('LimitFlags',wintypes.DWORD),('MinWorkingSet',ctypes.c_size_t),
                ('MaxWorkingSet',ctypes.c_size_t),('ActiveProcessLimit',wintypes.DWORD),
                ('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),('SchedulingClass',wintypes.DWORD)]


class _IOCounters(ctypes.Structure):
    _fields_ = [(name,ctypes.c_ulonglong) for name in ['ReadOps','WriteOps','OtherOps','ReadBytes','WriteBytes','OtherBytes']]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [('Basic',_BasicLimits),('IO',_IOCounters),('ProcessMemory',ctypes.c_size_t),
                ('JobMemory',ctypes.c_size_t),('PeakProcessMemory',ctypes.c_size_t),('PeakJobMemory',ctypes.c_size_t)]


class _Accounting(ctypes.Structure):
    _fields_ = [('User',ctypes.c_longlong),('Kernel',ctypes.c_longlong),('PeriodUser',ctypes.c_longlong),
                ('PeriodKernel',ctypes.c_longlong),('PageFaults',wintypes.DWORD),('Total',wintypes.DWORD),
                ('Active',wintypes.DWORD),('Terminated',wintypes.DWORD)]


class OwnedWindowsShell:
    """Bound every exit path to one test-owned kernel job and temporary root."""
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix='pt-startup-'))
        self.events = [{'temporary_root': str(self.root)}]
        self.process = None
        self.job = None
        self.started = time.monotonic()
        self.kernel = ctypes.WinDLL('kernel32',use_last_error=True)
        for name, args, result in [
            ('CreateJobObjectW',[ctypes.c_void_p,wintypes.LPCWSTR],wintypes.HANDLE),
            ('SetInformationJobObject',[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD],wintypes.BOOL),
            ('AssignProcessToJobObject',[wintypes.HANDLE,wintypes.HANDLE],wintypes.BOOL),
            ('TerminateJobObject',[wintypes.HANDLE,wintypes.UINT],wintypes.BOOL),
            ('QueryInformationJobObject',[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD,ctypes.c_void_p],wintypes.BOOL),
            ('CloseHandle',[wintypes.HANDLE],wintypes.BOOL),
        ]:
            function=getattr(self.kernel,name); function.argtypes=args; function.restype=result

    def _check(self, result):
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def __enter__(self):
        return self

    def run(self, command, environment, timeout=20):
        """Assign the waiting shell before allowing any test child to start."""
        self.job=self._check(self.kernel.CreateJobObjectW(None,None))
        limits=_ExtendedLimits(); limits.Basic.LimitFlags=0x2000
        self._check(self.kernel.SetInformationJobObject(self.job,9,ctypes.byref(limits),ctypes.sizeof(limits)))
        gate=self.root/'shell.ready'
        environment=dict(environment,TRACKER_TEST_SHELL_GATE=str(gate))
        prefix="while (-not (Test-Path -LiteralPath $env:TRACKER_TEST_SHELL_GATE)) { Start-Sleep -Milliseconds 20 }; "
        self.process=subprocess.Popen(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-Command',prefix+command],
                                      stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=environment,
                                      creationflags=subprocess.CREATE_NO_WINDOW)
        self.events.append({'supervisor_pid':self.process.pid,'elapsed':time.monotonic()-self.started})
        # Popen owns this exact process handle; no PID discovery can match a reuse.
        self._check(self.kernel.AssignProcessToJobObject(self.job,int(self.process._handle)))
        gate.touch()
        try:
            stdout,stderr=self.process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            self._check(self.kernel.TerminateJobObject(self.job,1))
            stdout,stderr=self.process.communicate(timeout=5)
            error.output=stdout; error.stderr=stderr
            raise
        self.events.append({'returncode':self.process.returncode,'stdout':stdout,'stderr':stderr,
                            'elapsed':time.monotonic()-self.started})
        return subprocess.CompletedProcess(self.process.args,self.process.returncode,stdout,stderr)

    def __exit__(self, kind, original, traceback):
        """Confirm all owned processes exited, then close resources and remove files."""
        failures=[]
        try:
            if self.job:
                # On success this is empty; on exceptions/timeouts it is the
                # backstop for undiscovered descendants, never unrelated PIDs.
                self._check(self.kernel.TerminateJobObject(self.job,1))
                deadline=time.monotonic()+5
                while True:
                    accounting=_Accounting()
                    self._check(self.kernel.QueryInformationJobObject(self.job,1,ctypes.byref(accounting),ctypes.sizeof(accounting),None))
                    if accounting.Active==0: break
                    if time.monotonic()>=deadline: raise RuntimeError('Test-owned job did not drain within 5 seconds')
                    time.sleep(.02)
                self.events.append({'owned_active_after_cleanup':int(accounting.Active)})
        except BaseException as error:
            failures.append(repr(error))
        finally:
            if self.job:
                try: self._check(self.kernel.CloseHandle(self.job))
                except OSError as error: failures.append(repr(error))
            if self.process:
                try:
                    if self.process.poll() is None:
                        self.process.kill()  # Exact handle, including assignment failure before the gate.
                    self.process.wait(timeout=5)
                except BaseException as error:
                    failures.append(repr(error))
                finally:
                    for stream in [self.process.stdout,self.process.stderr]:
                        if stream:
                            try: stream.close()
                            except OSError as error: failures.append(repr(error))
                    try: self.process._handle.Close()
                    except OSError as error: failures.append(repr(error))
        # External file sharing can outlive confirmed process exit. Retry only
        # access/lock failures, bounded to 2 seconds, without hiding a final failure.
        deadline=time.monotonic()+2
        attempts=0
        while True:
            attempts+=1
            try:
                shutil.rmtree(self.root)
                self.events.append({'temporary_root_removed':True,'cleanup_attempts':attempts})
                break
            except PermissionError as error:
                if attempts == 1:
                    self.events.append({'cleanup_error': str(error), 'winerror': error.winerror,
                                        'filename': error.filename})
                if time.monotonic()>=deadline:
                    failures.append(repr(error)); break
                time.sleep(.05)
            except OSError as error:
                failures.append(repr(error)); break
        print('WINDOWS_OWNERSHIP_DIAGNOSTICS '+json.dumps(self.events),flush=True)
        if failures:
            message='Test-owned cleanup failed: '+'; '.join(failures)
            if original is not None: original.add_note(message)
            else: raise RuntimeError(message)
        return False
