"""A live connection to one server together with its background monitor."""
from __future__ import annotations

from typing import Callable

from .remote.logs import SERVER_LOG
from .remote.perf import Sampler
from .ssh import Connection
from .storage import Storage


class ServerSession:
    def __init__(self, server: dict, storage: Storage, settings: dict,
                 on_alert: Callable[[str, str], None], on_disconnect: Callable[["ServerSession"], None]):
        self.server = server
        self.storage = storage
        self.conn = Connection(server, str(storage.known_hosts), storage.get_key)
        self.sampler = Sampler(
            self.conn, interval=2.0, on_alert=on_alert,
            on_disconnect=lambda: on_disconnect(self),
            cpu_limit=int(settings.get("cpu_alert", 90)), ram_limit=int(settings.get("ram_alert", 90)))
        self.closed = False

    @property
    def name(self) -> str:
        return self.server.get("name", "")

    @property
    def host(self) -> str:
        return self.server.get("host", "")

    def open(self) -> None:
        """Blocking: connects and starts monitoring. Raises SSHError."""
        self.conn.connect()
        self.conn.log_event(SERVER_LOG, "info", f"Connected as {self.conn.user}")
        self.sampler.start()

    def close(self) -> None:
        self.closed = True
        self.sampler.on_disconnect = None
        self.sampler.stop()
        self.conn.close()
