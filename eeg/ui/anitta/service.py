"""Anitta's process: node apps/chat/run.mjs, started when she is first opened and ended with GIOVA.

One thread does it all: it starts the process, waits until the page answers, watches it afterwards and ends it. The
window only hears `changed`. An Anitta that already answers is used as she is and never ended from here.

Her launcher starts an engine, a chat server and a Python service of its own. A Windows job holds all of them, so
none outlives GIOVA, not even when GIOVA is ended by force. Normally she is asked to stop first, because she then
clears her temporary copies.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from urllib import error, request

from pyqtgraph.Qt import QtCore

ADDRESS = "http://127.0.0.1:3217"
APP = "anitta-maverick"
IDLE, STARTING, READY, FAILED = "idle", "starting", "ready", "failed"
#: Seconds. Her own program waits as long for the first answer: a cold disk reads a large model slowly.
PATIENCE = 300
GOODBYE = 8
#: The launcher of her old exe holds the same gate while it starts or ends her, so the two never cross.
GATE = "GIOVA-Anitta-launcher"
NO_WINDOW = 0x08000000

_direct = request.build_opener(request.ProxyHandler({}))      # never through a proxy: it is this computer


class Job:
    """A Windows job: every program in it ends when it is closed, also when Windows closes it after a crash."""

    def __init__(self):
        self.handle = None
        if os.name != "nt":
            return
        from ctypes import wintypes as w

        class Basic(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD),
                        ("least", ctypes.c_size_t), ("most", ctypes.c_size_t), ("processes", w.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]

        class Limits(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
        self.kernel = kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = w.HANDLE
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        kernel.CloseHandle.argtypes = [w.HANDLE]
        limits = Limits()
        limits.basic.flags = 0x2000                           # kill on close
        self.handle = kernel.CreateJobObjectW(None, None)
        kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))

    def add(self, process):
        return bool(self.handle) and bool(self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)))

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class Gate:
    """One program at a time starts or ends Anitta. Belongs to the thread that entered it."""

    def __init__(self, name, seconds, given_up=lambda: False):
        self.name, self.seconds, self.given_up, self.handle = name, seconds, given_up, None

    def __enter__(self):
        if os.name == "nt" and self.name:
            from ctypes import wintypes as w
            self.kernel = kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.restype = w.HANDLE
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
            for function in (kernel.ReleaseMutex, kernel.CloseHandle):
                function.argtypes = [w.HANDLE]
            kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
            self.handle = kernel.CreateMutexW(None, False, self.name)
            end = time.monotonic() + self.seconds
            while True:
                self.mine = kernel.WaitForSingleObject(self.handle, 300) in (0, 0x80)       # free, or left behind
                if self.mine or self.given_up() or time.monotonic() > end:
                    break
        return self

    def __exit__(self, *_):
        if self.handle:
            if self.mine:
                self.kernel.ReleaseMutex(self.handle)
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def last_words(log):
    """The line of `log` that says why: the last error, else the last line that is not a stack."""
    try:
        lines = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    said = [line.strip() for line in lines
            if line.strip(" ^~\t") and not re.match(r"\s+at |Node\.js v|file:///|\s*\[?[{}\]]", line)]
    errors = [line for line in said if re.match(r"(?:Uncaught )?\w*Error(?: \[\w+\])?: ", line)]
    line = (errors or said or [""])[-1]
    return re.sub(r"^(?:Uncaught )?\w*Error(?: \[\w+\])?: ", "", line)[:400]


class Service(QtCore.QObject):
    #: the state, one sentence about it, and the last line of her log when she failed
    changed = QtCore.Signal(str, str, str)

    def __init__(self, setup, log, address=None, gate=GATE, patience=PATIENCE):
        super().__init__()
        self.setup, self.log, self.address = setup, Path(log), address or ADDRESS
        self.gate, self.patience = gate, patience
        self.state, self.sentence, self.detail = IDLE, "", ""
        self.process, self.job = None, None
        self.leaving = threading.Event()
        self.worker = None

    # ---------------- for the window ----------------

    def start(self):
        """Start her, or find her running. Again after a failure."""
        if self.leaving.is_set() or self.state in (STARTING, READY):
            return
        if self.setup.problem:
            self._say(FAILED, self.setup.problem)
            return
        self._say(STARTING, "Anitta is starting")
        self.worker = threading.Thread(target=self._work, name="Anitta", daemon=True)
        self.worker.start()

    def stop(self):
        """End what was started here. Returns at once; the program itself ends when that is done."""
        self.leaving.set()
        if self.worker is not None and self.worker.is_alive():
            threading.Thread(target=self.worker.join, name="Anitta ends").start()

    # ---------------- the thread ----------------

    def _say(self, state, sentence="", detail=""):
        self.state, self.sentence, self.detail = state, sentence, detail
        if not self.leaving.is_set():
            self.changed.emit(state, sentence, detail)

    def _work(self):
        """`failure`: what to say when she is not there, once everything started here has ended."""
        failure = None
        try:
            with Gate(self.gate, self.patience, self.leaving.is_set):
                if not self.leaving.is_set() and not self.answers():
                    failure = self._launch()
            if failure is None and not self.leaving.is_set():
                self._say(READY)
                failure = self._watch()
        except Exception as exc:              # a thread that dies silently would leave "starting" on the screen
            failure = "Anitta could not start.", "{}: {}".format(type(exc).__name__, exc)
        self._end()
        if failure is not None:
            self._say(FAILED, *failure)

    def _launch(self):
        """Start the process and wait for its first answer. None, or the failure."""
        if self.is_open():
            return ("Another program uses the address {}.".format(self.address),)
        self.log.parent.mkdir(parents=True, exist_ok=True)
        setup = self.setup
        # not the program's own Python and Qt settings
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "QT", "_PYI", "_MEI"))}
        env.update(ANITTA_ASSETS=str(setup.assets), ANITTA_GIOVA=str(setup.giova or ""))
        self.job = Job()
        with open(self.log, "wb") as log, own_libraries_only():
            self.process = subprocess.Popen([str(setup.node), "apps/chat/run.mjs"], cwd=str(setup.code), env=env,
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                            creationflags=NO_WINDOW if os.name == "nt" else 0)
        # node reads its first file after this, so nothing is started outside the job
        self.job.add(self.process)
        end = time.monotonic() + self.patience
        while not self.leaving.wait(0.25):
            if self.process.poll() is not None:
                return "Anitta could not start.", last_words(self.log)
            if self.answers():
                return None
            if time.monotonic() > end:
                return "Anitta did not answer in time.", last_words(self.log)
        return None

    def _watch(self):
        """Until GIOVA closes, or she is gone: then the failure."""
        silent = 0
        while not self.leaving.wait(2):
            if self.process is not None:
                if self.process.poll() is not None:
                    return "Anitta stopped.", last_words(self.log)
                continue
            silent = 0 if self.is_open() else silent + 1
            if silent > 1:                    # started elsewhere, and closed there
                return ("Anitta was closed.",)
        return None

    def _end(self):
        process, job = self.process, self.job
        self.process, self.job = None, None
        if process is None:
            return
        with Gate(self.gate, 5):
            if self.state == READY and process.poll() is None:
                self._ask_to_stop(process)
            job.close()
            if process.poll() is None and os.name != "nt":
                process.kill()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                pass

    def _ask_to_stop(self, process):
        end = time.monotonic() + GOODBYE
        asked = False
        while process.poll() is None and time.monotonic() < end:
            if not asked:
                try:
                    wish = request.Request(self.address + "/stop", b"", {"X-Anitta-Control": "stop-maverick"})
                    with _direct.open(wish, timeout=3) as answer:
                        asked = answer.status == 200
                except (OSError, error.URLError):
                    pass                      # still ending the reply of a page that has just closed
            time.sleep(0.1 if asked else 0.4)

    # ---------------- the address ----------------

    def is_open(self):
        """Whether any program listens there. A short limit: Windows tries a closed port for two seconds."""
        host, port = self.address.split("//")[1].split(":")
        with socket.socket() as probe:
            probe.settimeout(0.4)
            return probe.connect_ex((host, int(port))) == 0

    def answers(self):
        """Whether Anitta answers there, with her model loaded."""
        if not self.is_open():
            return False
        try:
            with _direct.open(self.address + "/status", timeout=8) as answer:
                said = json.loads(answer.read(200_000))
            return isinstance(said, dict) and said.get("app") == APP and said.get("installed") is True
        except (OSError, ValueError):
            return False


class own_libraries_only:
    """The packaged program looks for DLLs in its own folder first, and Windows hands that on to every program it
    starts. Node and the engine must find their own."""

    def __enter__(self):
        if os.name == "nt" and getattr(sys, "frozen", False):
            ctypes.windll.kernel32.SetDllDirectoryW(None)

    def __exit__(self, *_):
        if os.name == "nt" and getattr(sys, "frozen", False):
            ctypes.windll.kernel32.SetDllDirectoryW(ctypes.c_wchar_p(sys._MEIPASS))
