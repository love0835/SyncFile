import os
import threading
import time
from queue import Queue, Empty

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


class _Handler(FileSystemEventHandler):
    def __init__(self, queue: Queue):
        super().__init__()
        self._q = queue

    def on_any_event(self, event):
        if event.is_directory and event.event_type == "modified":
            return
        self._q.put(event)


class AutoSyncController:
    """Watches a local directory and triggers per-file sync through a callback.

    Events are debounced per-path so that a burst of writes to a single file
    only produces one sync call.
    """

    def __init__(
        self,
        local_root: str,
        sync_cb,
        log=print,
        debounce_sec: float = 1.0,
        full_scan_every: int = 0,
    ):
        self.local_root = os.path.abspath(local_root)
        self._sync_cb = sync_cb
        self._log = log
        self._debounce = debounce_sec
        self._full_scan_every = full_scan_every
        self._q: Queue = Queue()
        self._observer = None
        self._worker = None
        self._stop = threading.Event()

    def start(self):
        if self._observer is not None:
            return
        self._stop.clear()
        self._observer = Observer()
        self._observer.schedule(_Handler(self._q), self.local_root, recursive=True)
        self._observer.start()
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()
        self._log("[自動同步] 已啟動，正在監看本地檔案變動")

    def stop(self):
        self._stop.set()
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=5)
            except Exception:
                pass
            self._observer = None
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None
        self._log("[自動同步] 已停止")

    def _rel(self, path: str) -> str:
        try:
            return os.path.relpath(path, self.local_root).replace("\\", "/")
        except ValueError:
            return ""

    def _run(self):
        pending: dict = {}  # rel -> due_time
        last_full = time.time()
        while not self._stop.is_set():
            try:
                event = self._q.get(timeout=0.2)
            except Empty:
                event = None

            now = time.time()

            if event is not None:
                for path in filter(None, [getattr(event, "src_path", None),
                                           getattr(event, "dest_path", None)]):
                    rel = self._rel(path)
                    if rel and rel != ".":
                        pending[rel] = now + self._debounce

            # dispatch due items
            due = [rel for rel, t in pending.items() if t <= now]
            for rel in due:
                pending.pop(rel, None)
                try:
                    self._sync_cb(rel)
                except Exception as e:
                    self._log(f"[自動同步] 錯誤: {e}")

            if self._full_scan_every > 0 and now - last_full >= self._full_scan_every:
                last_full = now
                try:
                    self._sync_cb(None)  # None = request full scan
                except Exception as e:
                    self._log(f"[自動同步] 全量掃描錯誤: {e}")
