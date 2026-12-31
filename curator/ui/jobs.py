"""Long work (scanning, copying, exporting) off the window's thread, so the window keeps drawing.

GIOVA's eeg/ui/jobs.py delivers the newest result of an analysis and drops the rest. Copying a person's files
is another kind of work: it says what it is doing, how far it is, and it must be able to stop between two
files before the window closes.
"""
import threading
import time
import traceback

from pyqtgraph.Qt import QtCore, QtWidgets


class Stopped(Exception):
    """Raised inside the work at its next message after `Job.stop`."""


class _Signals(QtCore.QObject):
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    message = QtCore.Signal(str)
    progress = QtCore.Signal(int, int)


class Job(QtCore.QRunnable):
    """Runs `work(log, progress)` on the pool; its result, failure, log lines and progress come back as signals."""

    def __init__(self, work):
        super().__init__()
        self.work = work
        self.signals = _Signals()
        self.stopping = threading.Event()
        self.ended = threading.Event()

    def stop(self):
        """Ask the work to end where it next says something: between two files, never inside one."""
        self.stopping.set()

    @property
    def running(self):
        return not self.ended.is_set()

    def run(self):
        try:
            result = self.work(self._say, self._progress)
        except Stopped:
            self._emit(self.signals.failed, "Stopped")
        except Exception as exc:  # shown to the user, never lost
            traceback.print_exc()
            self._emit(self.signals.failed, str(exc) or exc.__class__.__name__)
        else:
            self._emit(self.signals.done, result)
        finally:
            self.ended.set()

    @staticmethod
    def _emit(signal, *args):
        try:
            signal.emit(*args)
        except RuntimeError:     # the window closed while the job ran: nobody is left to tell
            pass

    def _say(self, text):
        self._emit(self.signals.message, text)
        if self.stopping.is_set():
            raise Stopped

    def _progress(self, done, total):
        self._emit(self.signals.progress, done, total)
        if self.stopping.is_set():
            raise Stopped


#: jobs still running, kept alive until they report: a job dropped by its caller must still finish cleanly
_running = set()


def start(work, done, failed, message=None, progress=None):
    job = Job(work)
    job.setAutoDelete(False)
    _running.add(job)
    job.signals.done.connect(done)
    job.signals.failed.connect(failed)
    job.signals.done.connect(lambda _r, j=job: _running.discard(j))
    job.signals.failed.connect(lambda _m, j=job: _running.discard(j))
    if message:
        job.signals.message.connect(message)
    if progress:
        job.signals.progress.connect(progress)
    QtCore.QThreadPool.globalInstance().start(job)
    return job


def stop_and_wait(job, seconds=60.0):
    """Stop `job` and wait for the file in hand. False when it has not ended after `seconds`."""
    job.stop()
    until = time.monotonic() + seconds
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
    try:
        while job.running and time.monotonic() < until:
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 50)
            time.sleep(0.01)
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()
    return not job.running
