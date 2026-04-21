from PyQt6.QtCore import QObject, QThread, pyqtSignal

from syncfile.filter import FilterRule
from syncfile.sync import SFTPSyncEngine


class SignalLogger(QObject):
    """Wraps a Qt signal so the sync engine can call it like print()."""

    line = pyqtSignal(str)

    def __call__(self, msg: str):
        self.line.emit(str(msg))


class ConnectWorker(QThread):
    finished_ok = pyqtSignal(object)  # engine
    failed = pyqtSignal(str)

    def __init__(self, host, port, user, password, key_path, logger):
        super().__init__()
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.key_path = key_path
        self.logger = logger

    def run(self):
        engine = SFTPSyncEngine(
            self.host, self.port, self.user,
            self.password, self.key_path, log=self.logger,
        )
        try:
            engine.connect()
            self.finished_ok.emit(engine)
        except Exception as e:
            self.failed.emit(str(e))


class FullSyncWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, engine: SFTPSyncEngine, local: str, remote: str,
                 filter_rule: FilterRule, delete_extra: bool):
        super().__init__()
        self.engine = engine
        self.local = local
        self.remote = remote
        self.filter = filter_rule
        self.delete_extra = delete_extra
        self._stop = False

    def request_stop(self):
        self._stop = True

    def run(self):
        try:
            stats = self.engine.sync(
                self.local, self.remote, self.filter,
                delete_extra=self.delete_extra,
                should_stop=lambda: self._stop,
            )
            self.finished_ok.emit(stats)
        except Exception as e:
            self.failed.emit(str(e))
