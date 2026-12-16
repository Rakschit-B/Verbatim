# Copyright © 2026 Infinite Story LLP. All rights reserved.
# VERBATIM is proprietary software of Infinite Story LLP. Unauthorised copying, modification or
# distribution of this file, via any medium, is strictly prohibited.
"""Safe background threads for the Qt UI.

3.5 crash fix: a QThread that is garbage-collected while still running aborts the whole app
("QThread: Destroyed while thread is still running"). That happened when a second update check or model
download replaced the attribute holding a running thread. Every worker now goes through `start()`, which
keeps the thread and worker alive in a registry until the thread has really finished, and `shutdown()`
waits for them when the app quits.
"""
from __future__ import annotations

import functools
import logging

from PySide6.QtCore import QCoreApplication, QObject, QThread, Qt, Signal, Slot

log = logging.getLogger(__name__)

_LIVE: set = set()


class _Invoker(QObject):
    """Lives on the GUI thread; runs callables posted from any thread (3.8 crash fix)."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run, Qt.QueuedConnection)

    @Slot(object)
    def _run(self, pack):
        fn, a, k = pack
        try:
            fn(*a, **k)
        except Exception:  # noqa: BLE001 - a UI callback must never take the app down
            log.exception("UI callback failed")


_INV: _Invoker | None = None


def _gui_thread():
    app = QCoreApplication.instance()
    return app.thread() if app is not None else None


def _inv() -> _Invoker:
    global _INV
    if _INV is None:
        _INV = _Invoker()
        gt = _gui_thread()
        if gt is not None and _INV.thread() is not gt:
            _INV.moveToThread(gt)
    return _INV


def init():
    """Create the invoker on the GUI thread. Call once after QApplication exists."""
    _inv()


def on_gui_thread() -> bool:
    gt = _gui_thread()
    return gt is None or QThread.currentThread() is gt


def main_thread(fn):
    """Wrap `fn` so it always runs on the GUI thread.

    3.7 crashed on macOS ("NSWindow should only be instantiated on the main thread") because closures
    connected to a worker's `done` signal ran inside the worker thread and built widgets there. Every
    worker callback that touches the UI now goes through this wrapper.
    """
    @functools.wraps(fn)
    def w(*a, **k):
        if on_gui_thread():
            return fn(*a, **k)
        _inv().call.emit((fn, a, k))
    return w


def connect_main(signal, fn):
    """`signal.connect(fn)`, but `fn` always runs on the GUI thread."""
    signal.connect(main_thread(fn))


def start(worker: QObject, run_slot, finished_signals=(), parent=None) -> QThread:
    """Move `worker` to a new thread, start `run_slot`, quit the thread when any of `finished_signals` fires."""
    th = QThread(parent)
    worker.moveToThread(th)
    th.started.connect(run_slot)
    for sig in finished_signals:
        sig.connect(th.quit)
    pair = (th, worker)
    _LIVE.add(pair)
    th.finished.connect(lambda: _LIVE.discard(pair))
    th.start()
    return th


def running() -> int:
    return sum(1 for th, _ in _LIVE if th.isRunning())


def shutdown(timeout_ms: int = 3000):
    """Ask every thread to finish (used on quit). Threads stuck in network I/O are left to the OS."""
    for th, _ in list(_LIVE):
        th.quit()
    for th, _ in list(_LIVE):
        th.wait(timeout_ms)
