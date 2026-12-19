"""Named-pipe server that receives links from NymphHandler.exe.

On Windows QLocalServer("NymphNerdsMO2") listens on \\\\.\\pipe\\NymphNerdsMO2.
The handler writes one UTF-8 line (the link) and we reply "OK\\n" or "ERR <msg>\\n".
"""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

PIPE_NAME = "NymphNerdsMO2"


class LinkServer(QObject):
    def __init__(self, on_link: Callable[[str], str | None]):
        super().__init__()
        self._on_link = on_link
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._accept)
        self._buffers: dict[int, bytes] = {}

    def start(self) -> bool:
        if self._server.listen(PIPE_NAME):
            return True
        # A crashed MO2 can leave a stale name behind; only clear it if nobody answers.
        probe = QLocalSocket()
        probe.connectToServer(PIPE_NAME)
        if probe.waitForConnected(300):
            probe.abort()
            return False  # another MO2 instance already owns the links
        QLocalServer.removeServer(PIPE_NAME)
        return self._server.listen(PIPE_NAME)

    def stop(self) -> None:
        self._server.close()

    def is_listening(self) -> bool:
        return self._server.isListening()

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                return
            self._buffers[id(sock)] = b""
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._drop(s))

    def _read(self, sock: QLocalSocket) -> None:
        buf = self._buffers.get(id(sock), b"") + bytes(sock.readAll())
        if len(buf) > 8192:
            sock.abort()
            return
        if b"\n" not in buf:
            self._buffers[id(sock)] = buf
            return
        line = buf.split(b"\n", 1)[0].decode("utf-8", "replace").strip()
        self._buffers[id(sock)] = b""
        try:
            error = self._on_link(line)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
        reply = "OK\n" if not error else f"ERR {error}\n"
        sock.write(reply.encode("utf-8"))
        sock.flush()
        sock.disconnectFromServer()

    def _drop(self, sock: QLocalSocket) -> None:
        self._buffers.pop(id(sock), None)
        sock.deleteLater()
