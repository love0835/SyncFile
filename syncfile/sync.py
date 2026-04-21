import os
import posixpath
import stat
from pathlib import Path
from typing import Callable, Optional

import paramiko

from syncfile.filter import FilterRule


LogFn = Callable[[str], None]


class SFTPSyncEngine:
    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: Optional[str] = None,
        key_path: Optional[str] = None,
        log: LogFn = print,
    ):
        self.host = host
        self.port = port
        self.user = user
        self.password = password or None
        self.key_path = key_path or None
        self.log = log
        self.ssh: Optional[paramiko.SSHClient] = None
        self.sftp: Optional[paramiko.SFTPClient] = None

    # ---------- connection ----------
    def connect(self) -> None:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(
            hostname=self.host,
            port=int(self.port),
            username=self.user,
            timeout=15,
            allow_agent=True,
            look_for_keys=True,
        )
        if self.key_path:
            kwargs["key_filename"] = self.key_path
        if self.password:
            kwargs["password"] = self.password
        client.connect(**kwargs)
        self.ssh = client
        self.sftp = client.open_sftp()

    def close(self) -> None:
        if self.sftp is not None:
            try:
                self.sftp.close()
            except Exception:
                pass
            self.sftp = None
        if self.ssh is not None:
            try:
                self.ssh.close()
            except Exception:
                pass
            self.ssh = None

    def is_connected(self) -> bool:
        return self.sftp is not None

    # ---------- remote helpers ----------
    def _remote_stat(self, path: str):
        try:
            return self.sftp.stat(path)
        except IOError:
            return None

    def remote_exists(self, path: str) -> bool:
        return self._remote_stat(path) is not None

    def ensure_remote_dir(self, remote_path: str) -> None:
        remote_path = remote_path.replace("\\", "/")
        if not remote_path or remote_path == "/":
            return
        parts = remote_path.split("/")
        cur = "/" if remote_path.startswith("/") else ""
        for part in parts:
            if not part:
                continue
            cur = cur + part if cur in ("", "/") else cur + "/" + part
            if not cur.startswith("/"):
                cur_test = cur
            else:
                cur_test = cur
            s = self._remote_stat(cur_test)
            if s is None:
                try:
                    self.sftp.mkdir(cur_test)
                except IOError as e:
                    # race / already exists
                    if not self.remote_exists(cur_test):
                        raise

    def upload_file(self, local_path: str, remote_path: str) -> None:
        remote_path = remote_path.replace("\\", "/")
        parent = posixpath.dirname(remote_path)
        if parent:
            self.ensure_remote_dir(parent)
        self.sftp.put(local_path, remote_path)
        try:
            s = os.stat(local_path)
            self.sftp.utime(remote_path, (s.st_atime, s.st_mtime))
        except Exception:
            pass

    def _needs_upload(self, local_path: str, remote_path: str) -> bool:
        rs = self._remote_stat(remote_path)
        if rs is None:
            return True
        try:
            ls = os.stat(local_path)
        except OSError:
            return False
        if ls.st_size != rs.st_size:
            return True
        # 2s tolerance (FAT / SFTP rounding)
        if abs(int(ls.st_mtime) - int(rs.st_mtime)) > 2:
            return True
        return False

    def _list_remote_recursive(self, remote_root: str) -> dict:
        """Return {relpath: ('file'|'dir', attrs)}."""
        out: dict = {}

        def walk(rel: str):
            abs_path = posixpath.join(remote_root, rel) if rel else remote_root
            try:
                entries = self.sftp.listdir_attr(abs_path)
            except IOError:
                return
            for e in entries:
                sub = posixpath.join(rel, e.filename) if rel else e.filename
                if stat.S_ISDIR(e.st_mode):
                    out[sub] = ("dir", e)
                    walk(sub)
                else:
                    out[sub] = ("file", e)

        walk("")
        return out

    # ---------- main sync ----------
    def sync(
        self,
        local_root: str,
        remote_root: str,
        filter_rule: FilterRule,
        delete_extra: bool = True,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> dict:
        """One-way mirror: local -> remote.

        Returns stats dict: {uploaded, skipped, deleted, errors}.
        """
        remote_root = remote_root.replace("\\", "/").rstrip("/") or "/"
        stats = {"uploaded": 0, "skipped": 0, "deleted": 0, "errors": 0}

        self.ensure_remote_dir(remote_root)

        # --- enumerate local ---
        local_files: dict = {}  # rel -> abs
        local_dirs: set = set()
        for root, dirs, files in os.walk(local_root):
            rel_root = os.path.relpath(root, local_root).replace("\\", "/")
            if rel_root == ".":
                rel_root = ""
            dirs[:] = [
                d
                for d in dirs
                if filter_rule.should_traverse_dir(
                    posixpath.join(rel_root, d) if rel_root else d
                )
            ]
            for d in dirs:
                rel = posixpath.join(rel_root, d) if rel_root else d
                local_dirs.add(rel)
            for f in files:
                rel = posixpath.join(rel_root, f) if rel_root else f
                if filter_rule.should_include_file(rel):
                    local_files[rel] = os.path.join(root, f)

        # --- ensure remote dirs ---
        for rel in sorted(local_dirs):
            if should_stop():
                return stats
            self.ensure_remote_dir(posixpath.join(remote_root, rel))

        # --- upload files ---
        for rel, abs_local in local_files.items():
            if should_stop():
                return stats
            remote_abs = posixpath.join(remote_root, rel)
            try:
                if self._needs_upload(abs_local, remote_abs):
                    self.log(f"[上傳] {rel}")
                    self.upload_file(abs_local, remote_abs)
                    stats["uploaded"] += 1
                else:
                    stats["skipped"] += 1
            except Exception as e:
                self.log(f"[錯誤] 上傳失敗 {rel}: {e}")
                stats["errors"] += 1

        # --- mirror delete ---
        if delete_extra:
            remote_items = self._list_remote_recursive(remote_root)
            # files first (deepest first), then dirs deepest first
            files_sorted = sorted(
                (k for k, v in remote_items.items() if v[0] == "file"),
                key=lambda p: -p.count("/"),
            )
            for rel in files_sorted:
                if should_stop():
                    return stats
                if not filter_rule.should_include_file(rel):
                    continue  # not managed by this rule
                if rel not in local_files:
                    try:
                        self.sftp.remove(posixpath.join(remote_root, rel))
                        self.log(f"[刪除] {rel}")
                        stats["deleted"] += 1
                    except Exception as e:
                        self.log(f"[錯誤] 刪除失敗 {rel}: {e}")
                        stats["errors"] += 1

            dirs_sorted = sorted(
                (k for k, v in remote_items.items() if v[0] == "dir"),
                key=lambda p: -p.count("/"),
            )
            for rel in dirs_sorted:
                if should_stop():
                    return stats
                if not filter_rule.should_traverse_dir(rel):
                    continue
                if rel not in local_dirs:
                    try:
                        self.sftp.rmdir(posixpath.join(remote_root, rel))
                        self.log(f"[刪除目錄] {rel}")
                    except Exception:
                        # probably not empty (contains ignored files) - fine
                        pass

        return stats

    # ---------- incremental ops (used by auto-sync) ----------
    def sync_one_file(self, local_root: str, remote_root: str, rel: str) -> bool:
        remote_root = remote_root.replace("\\", "/").rstrip("/") or "/"
        abs_local = os.path.join(local_root, rel)
        remote_abs = posixpath.join(remote_root, rel.replace("\\", "/"))
        if not os.path.exists(abs_local):
            # deleted locally
            try:
                if self.remote_exists(remote_abs):
                    self.sftp.remove(remote_abs)
                    self.log(f"[刪除] {rel}")
                return True
            except Exception as e:
                self.log(f"[錯誤] 刪除失敗 {rel}: {e}")
                return False
        if os.path.isdir(abs_local):
            self.ensure_remote_dir(remote_abs)
            return True
        try:
            if self._needs_upload(abs_local, remote_abs):
                self.log(f"[上傳] {rel}")
                self.upload_file(abs_local, remote_abs)
            return True
        except Exception as e:
            self.log(f"[錯誤] 上傳失敗 {rel}: {e}")
            return False
