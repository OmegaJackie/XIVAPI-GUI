"""Generic background worker built on Qt's global thread pool.

Every network call the app makes is blocking, so it must run off the GUI
thread. `Worker` wraps an arbitrary callable and reports back through
queued signals that are delivered safely on the main thread.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Signal, Slot


class WorkerSignals(QObject):
    """Signals available from a running :class:`Worker`.

    result -- emitted with the callable's return value on success.
    error  -- emitted with a human-readable message on failure.
    finished -- always emitted once, after result/error.
    """

    result = Signal(object)
    error = Signal(str)
    finished = Signal()


class Worker(QRunnable):
    """Run ``fn(*args, **kwargs)`` on a pool thread and report the outcome."""

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self.signals = WorkerSignals()
        # Python owns this object's lifetime. Without this, Qt's thread pool
        # frees the C++ runnable right after run() while Python may still hold
        # a reference — and the WorkerSignals object can be garbage-collected
        # mid-flight ("Signal source has been deleted"). The caller keeps a
        # reference until `finished` fires instead.
        self.setAutoDelete(False)

    @Slot()
    def run(self) -> None:  # noqa: D401 - Qt entry point
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI intentionally
            self.signals.error.emit(str(exc))
        else:
            self.signals.result.emit(result)
        finally:
            self.signals.finished.emit()
