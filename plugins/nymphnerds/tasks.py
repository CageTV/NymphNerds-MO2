"""Run blocking work on a background thread and deliver the result on MO2's UI thread."""

from __future__ import annotations

import threading
from typing import Any, Callable

from PyQt6.QtCore import QObject, pyqtSignal


class _Bridge(QObject):
    done = pyqtSignal(object, object, object)  # callback, result, error

    def __init__(self):
        super().__init__()
        self.done.connect(self._dispatch)

    @staticmethod
    def _dispatch(callback, result, error):
        callback(result, error)


_bridge: _Bridge | None = None


def init() -> None:
    """Call once from the UI thread (plugin init)."""
    global _bridge
    if _bridge is None:
        _bridge = _Bridge()


def run(work: Callable[[], Any], callback: Callable[[Any, Exception | None], None]) -> None:
    assert _bridge is not None, "tasks.init() was not called"
    bridge = _bridge

    def worker():
        try:
            result = work()
        except Exception as exc:  # noqa: BLE001 - handed to the callback
            bridge.done.emit(callback, None, exc)
        else:
            bridge.done.emit(callback, result, None)

    threading.Thread(target=worker, daemon=True, name="NymphNerdsTask").start()
