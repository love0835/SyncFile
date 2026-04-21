import os
import sys
import traceback

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from syncfile import __version__
from syncfile.config import (
    SyncProfile,
    delete_profile,
    list_profiles,
    load_profile,
    save_profile,
)
from syncfile.filter import FilterMode, FilterRule
from syncfile.sync import SFTPSyncEngine
from syncfile.ui.filter_tree import FilterTreeWidget
from syncfile.ui.workers import ConnectWorker, FullSyncWorker, SignalLogger
from syncfile.watcher import AutoSyncController


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"SyncFile 檔案同步工具 v{__version__}")
        self.resize(1100, 780)

        self.profile = SyncProfile()
        self.engine: SFTPSyncEngine | None = None
        self.auto_ctrl: AutoSyncController | None = None
        self._sync_worker: FullSyncWorker | None = None
        self._connect_worker: ConnectWorker | None = None

        self.logger = SignalLogger()
        self.logger.line.connect(self._append_log)

        self._build_ui()
        self._refresh_profile_combo()
        self._update_state()

    # ----------------------------------------------------------------- UI
    def _build_ui(self):
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)

        # --- profile toolbar ---
        bar = QHBoxLayout()
        bar.addWidget(QLabel("方案:"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(220)
        self.profile_combo.activated.connect(self._on_load_profile)
        bar.addWidget(self.profile_combo)

        btn_new = QPushButton("新增")
        btn_new.clicked.connect(self._on_new_profile)
        bar.addWidget(btn_new)

        btn_save = QPushButton("儲存")
        btn_save.clicked.connect(self._on_save_profile)
        bar.addWidget(btn_save)

        btn_save_as = QPushButton("另存為…")
        btn_save_as.clicked.connect(self._on_save_as_profile)
        bar.addWidget(btn_save_as)

        btn_del = QPushButton("刪除")
        btn_del.clicked.connect(self._on_delete_profile)
        bar.addWidget(btn_del)

        bar.addStretch(1)
        root.addLayout(bar)

        # --- splitter with tabs + log ---
        split = QSplitter(Qt.Orientation.Vertical)
        root.addWidget(split, 1)

        tabs = QTabWidget()
        tabs.addTab(self._build_connection_tab(), "連線與路徑")
        tabs.addTab(self._build_filter_tab(), "黑／白名單規則")
        tabs.addTab(self._build_sync_tab(), "同步控制")
        split.addWidget(tabs)

        log_box = QGroupBox("日誌")
        log_v = QVBoxLayout(log_box)
        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.log_edit.setFont(f)
        log_v.addWidget(self.log_edit)
        clear_btn = QPushButton("清除日誌")
        clear_btn.clicked.connect(lambda: self.log_edit.clear())
        log_v.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignRight)
        split.addWidget(log_box)
        split.setSizes([520, 260])

        self.setCentralWidget(central)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status_label = QLabel("未連線")
        self.status.addWidget(self.status_label)

    # ---------------- Connection tab ----------------
    def _build_connection_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        local_row = QHBoxLayout()
        self.local_path_edit = QLineEdit()
        btn_browse = QPushButton("瀏覽…")
        btn_browse.clicked.connect(self._browse_local)
        local_row.addWidget(self.local_path_edit, 1)
        local_row.addWidget(btn_browse)
        form.addRow("本地資料夾:", self._wrap(local_row))

        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("例如 192.168.1.100 或 example.com")
        form.addRow("遠端主機:", self.host_edit)

        self.port_edit = QSpinBox()
        self.port_edit.setRange(1, 65535)
        self.port_edit.setValue(22)
        form.addRow("SSH 連接埠:", self.port_edit)

        self.user_edit = QLineEdit()
        form.addRow("使用者:", self.user_edit)

        self.pwd_edit = QLineEdit()
        self.pwd_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pwd_edit.setPlaceholderText("若使用金鑰認證可留空")
        form.addRow("密碼:", self.pwd_edit)

        self.save_pwd_chk = QCheckBox("連同密碼存入方案檔（明文，請評估風險）")
        form.addRow("", self.save_pwd_chk)

        key_row = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("選填：私鑰檔案路徑，例如 C:\\Users\\me\\.ssh\\id_rsa")
        btn_key = QPushButton("瀏覽…")
        btn_key.clicked.connect(self._browse_key)
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(btn_key)
        form.addRow("SSH 金鑰:", self._wrap(key_row))

        self.remote_path_edit = QLineEdit()
        self.remote_path_edit.setPlaceholderText("例如 /home/user/backup")
        form.addRow("遠端目錄:", self.remote_path_edit)

        btns = QHBoxLayout()
        self.btn_connect = QPushButton("連線測試")
        self.btn_connect.clicked.connect(self._on_connect)
        self.btn_disconnect = QPushButton("中斷")
        self.btn_disconnect.clicked.connect(self._on_disconnect)
        btns.addWidget(self.btn_connect)
        btns.addWidget(self.btn_disconnect)
        btns.addStretch(1)
        form.addRow("", self._wrap(btns))

        return w

    # ---------------- Filter tab ----------------
    def _build_filter_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        mode_box = QGroupBox("模式")
        mode_h = QHBoxLayout(mode_box)
        self.rb_black = QRadioButton("黑名單 (排除符合規則的檔案)")
        self.rb_white = QRadioButton("白名單 (只包含符合規則的檔案)")
        self.rb_black.setChecked(True)
        self.rb_black.toggled.connect(self._on_filter_changed)
        mode_h.addWidget(self.rb_black)
        mode_h.addWidget(self.rb_white)
        mode_h.addStretch(1)
        v.addWidget(mode_box)

        split = QSplitter(Qt.Orientation.Horizontal)
        v.addWidget(split, 1)

        # Left: patterns
        left = QGroupBox("規則 (支援 glob: *.log、temp/、build*/、node_modules)")
        lv = QVBoxLayout(left)
        self.pattern_list = QListWidget()
        self.pattern_list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection
        )
        lv.addWidget(self.pattern_list, 1)

        input_row = QHBoxLayout()
        self.pattern_edit = QLineEdit()
        self.pattern_edit.setPlaceholderText("輸入規則後按 Enter 或「新增」")
        self.pattern_edit.returnPressed.connect(self._add_pattern)
        input_row.addWidget(self.pattern_edit, 1)
        btn_add = QPushButton("新增")
        btn_add.clicked.connect(self._add_pattern)
        btn_del = QPushButton("刪除所選")
        btn_del.clicked.connect(self._del_pattern)
        input_row.addWidget(btn_add)
        input_row.addWidget(btn_del)
        lv.addLayout(input_row)

        hints = QLabel(
            "常用範例：\n"
            "  *.log          — 所有 .log 檔\n"
            "  .git/          — 整個 .git 目錄\n"
            "  node_modules   — 任一層的 node_modules\n"
            "  temp/*.tmp     — temp 目錄下 .tmp 檔"
        )
        hints.setStyleSheet("color: gray;")
        lv.addWidget(hints)
        split.addWidget(left)

        # Right: tree preview
        right = QGroupBox("效果預覽（綠=會傳輸，紅=會略過）")
        rv = QVBoxLayout(right)
        self.tree = FilterTreeWidget()
        rv.addWidget(self.tree, 1)
        tree_btns = QHBoxLayout()
        btn_refresh = QPushButton("重新掃描")
        btn_refresh.clicked.connect(self._refresh_tree)
        btn_expand = QPushButton("全部展開")
        btn_expand.clicked.connect(lambda: self.tree.expandAll())
        btn_collapse = QPushButton("全部收合")
        btn_collapse.clicked.connect(lambda: self.tree.collapseAll())
        tree_btns.addWidget(btn_refresh)
        tree_btns.addWidget(btn_expand)
        tree_btns.addWidget(btn_collapse)
        tree_btns.addStretch(1)
        rv.addLayout(tree_btns)
        split.addWidget(right)
        split.setSizes([360, 640])

        return w

    # ---------------- Sync tab ----------------
    def _build_sync_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        opt_box = QGroupBox("選項")
        of = QFormLayout(opt_box)
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 3600)
        self.interval_spin.setValue(5)
        self.interval_spin.setSuffix(" 秒")
        of.addRow("週期性完整掃描:", self.interval_spin)

        self.delete_chk = QCheckBox("在遠端刪除本地已不存在的檔案（鏡像模式）")
        self.delete_chk.setChecked(True)
        of.addRow("", self.delete_chk)
        v.addWidget(opt_box)

        btn_box = QGroupBox("動作")
        bh = QHBoxLayout(btn_box)
        self.btn_full = QPushButton("立即完整同步")
        self.btn_full.clicked.connect(self._on_full_sync)
        self.btn_auto_start = QPushButton("啟動自動同步")
        self.btn_auto_start.clicked.connect(self._on_auto_start)
        self.btn_auto_stop = QPushButton("停止自動同步")
        self.btn_auto_stop.clicked.connect(self._on_auto_stop)
        self.btn_cancel = QPushButton("取消目前同步")
        self.btn_cancel.clicked.connect(self._on_cancel_sync)
        for b in (self.btn_full, self.btn_auto_start,
                  self.btn_auto_stop, self.btn_cancel):
            bh.addWidget(b)
        bh.addStretch(1)
        v.addWidget(btn_box)

        self.sync_status = QLabel("狀態: 閒置")
        self.sync_status.setStyleSheet("font-weight: bold;")
        v.addWidget(self.sync_status)

        v.addStretch(1)
        return w

    # ---------------- helpers ----------------
    def _wrap(self, layout) -> QWidget:
        w = QWidget()
        w.setLayout(layout)
        return w

    # ----------------------------------------------------- Log
    def _append_log(self, msg: str):
        self.log_edit.appendPlainText(msg)

    def _log(self, msg: str):
        self.logger(msg)

    # ----------------------------------------------------- Browse
    def _browse_local(self):
        d = QFileDialog.getExistingDirectory(self, "選擇本地資料夾",
                                              self.local_path_edit.text() or "")
        if d:
            self.local_path_edit.setText(d)
            self._refresh_tree()

    def _browse_key(self):
        f, _ = QFileDialog.getOpenFileName(self, "選擇 SSH 私鑰",
                                            self.key_edit.text() or "")
        if f:
            self.key_edit.setText(f)

    # ----------------------------------------------------- Filter state
    def _current_rule(self) -> FilterRule:
        mode = FilterMode.BLACKLIST if self.rb_black.isChecked() else FilterMode.WHITELIST
        patterns = [self.pattern_list.item(i).text()
                    for i in range(self.pattern_list.count())]
        return FilterRule(mode=mode, patterns=patterns)

    def _on_filter_changed(self):
        self._refresh_tree()

    def _add_pattern(self):
        text = self.pattern_edit.text().strip()
        if not text:
            return
        # avoid duplicates
        existing = {self.pattern_list.item(i).text()
                    for i in range(self.pattern_list.count())}
        if text in existing:
            self.pattern_edit.clear()
            return
        self.pattern_list.addItem(QListWidgetItem(text))
        self.pattern_edit.clear()
        self._refresh_tree()

    def _del_pattern(self):
        for item in self.pattern_list.selectedItems():
            self.pattern_list.takeItem(self.pattern_list.row(item))
        self._refresh_tree()

    def _refresh_tree(self):
        local = self.local_path_edit.text().strip()
        self.tree.load(local, self._current_rule())

    # ----------------------------------------------------- Profile
    def _refresh_profile_combo(self):
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        names = list_profiles()
        self.profile_combo.addItems(names)
        if self.profile.name in names:
            self.profile_combo.setCurrentText(self.profile.name)
        self.profile_combo.blockSignals(False)

    def _collect_profile(self) -> SyncProfile:
        p = SyncProfile(
            name=self.profile.name or "default",
            local_path=self.local_path_edit.text().strip(),
            remote_host=self.host_edit.text().strip(),
            remote_port=int(self.port_edit.value()),
            remote_user=self.user_edit.text().strip(),
            remote_password=self.pwd_edit.text(),
            remote_key_path=self.key_edit.text().strip(),
            remote_path=self.remote_path_edit.text().strip(),
            filter_mode=("blacklist" if self.rb_black.isChecked() else "whitelist"),
            patterns=[self.pattern_list.item(i).text()
                      for i in range(self.pattern_list.count())],
            sync_interval=int(self.interval_spin.value()),
            delete_extra_remote=self.delete_chk.isChecked(),
            save_password=self.save_pwd_chk.isChecked(),
        )
        return p

    def _apply_profile(self, p: SyncProfile):
        self.profile = p
        self.local_path_edit.setText(p.local_path)
        self.host_edit.setText(p.remote_host)
        self.port_edit.setValue(int(p.remote_port or 22))
        self.user_edit.setText(p.remote_user)
        self.pwd_edit.setText(p.remote_password)
        self.key_edit.setText(p.remote_key_path)
        self.remote_path_edit.setText(p.remote_path)
        if p.filter_mode == "whitelist":
            self.rb_white.setChecked(True)
        else:
            self.rb_black.setChecked(True)
        self.pattern_list.clear()
        for pat in p.patterns:
            self.pattern_list.addItem(QListWidgetItem(pat))
        self.interval_spin.setValue(int(p.sync_interval or 5))
        self.delete_chk.setChecked(bool(p.delete_extra_remote))
        self.save_pwd_chk.setChecked(bool(p.save_password))
        self._refresh_tree()

    def _on_new_profile(self):
        name, ok = QInputDialog.getText(self, "新增方案", "方案名稱:")
        if not ok or not name.strip():
            return
        p = SyncProfile(name=name.strip())
        save_profile(p)
        self._refresh_profile_combo()
        self.profile_combo.setCurrentText(p.name)
        self._apply_profile(p)
        self._log(f"[方案] 已建立: {p.name}")

    def _on_load_profile(self, _idx: int = 0):
        name = self.profile_combo.currentText().strip()
        if not name:
            return
        try:
            p = load_profile(name)
        except Exception as e:
            QMessageBox.warning(self, "載入失敗", str(e))
            return
        self._apply_profile(p)
        self._log(f"[方案] 已載入: {name}")

    def _on_save_profile(self):
        p = self._collect_profile()
        if not p.name:
            self._on_save_as_profile()
            return
        save_profile(p)
        self.profile = p
        self._refresh_profile_combo()
        self._log(f"[方案] 已儲存: {p.name}")

    def _on_save_as_profile(self):
        name, ok = QInputDialog.getText(self, "另存方案", "方案名稱:",
                                         text=self.profile.name)
        if not ok or not name.strip():
            return
        p = self._collect_profile()
        p.name = name.strip()
        save_profile(p)
        self.profile = p
        self._refresh_profile_combo()
        self.profile_combo.setCurrentText(p.name)
        self._log(f"[方案] 已另存: {p.name}")

    def _on_delete_profile(self):
        name = self.profile_combo.currentText().strip()
        if not name:
            return
        ret = QMessageBox.question(self, "刪除方案", f"確定要刪除方案「{name}」嗎？")
        if ret != QMessageBox.StandardButton.Yes:
            return
        delete_profile(name)
        self._refresh_profile_combo()
        self._log(f"[方案] 已刪除: {name}")

    # ----------------------------------------------------- Connection
    def _on_connect(self):
        p = self._collect_profile()
        if not p.remote_host or not p.remote_user:
            QMessageBox.warning(self, "資料不完整", "請輸入遠端主機與使用者。")
            return
        if self.engine is not None:
            self._log("[連線] 先中斷既有連線")
            self._on_disconnect()
        self._log(f"[連線] 嘗試連線 {p.remote_user}@{p.remote_host}:{p.remote_port}")
        self.btn_connect.setEnabled(False)
        self._connect_worker = ConnectWorker(
            p.remote_host, p.remote_port, p.remote_user,
            p.remote_password, p.remote_key_path, self.logger,
        )
        self._connect_worker.finished_ok.connect(self._on_connected)
        self._connect_worker.failed.connect(self._on_connect_failed)
        self._connect_worker.start()

    def _on_connected(self, engine: SFTPSyncEngine):
        self.engine = engine
        self._log("[連線] 成功")
        self.status_label.setText(
            f"已連線: {self.user_edit.text()}@{self.host_edit.text()}"
        )
        self._update_state()

    def _on_connect_failed(self, err: str):
        self._log(f"[連線] 失敗: {err}")
        QMessageBox.critical(self, "連線失敗", err)
        self._update_state()

    def _on_disconnect(self):
        self._on_auto_stop()
        if self.engine is not None:
            self.engine.close()
            self.engine = None
            self._log("[連線] 已中斷")
        self.status_label.setText("未連線")
        self._update_state()

    # ----------------------------------------------------- Sync actions
    def _validate_for_sync(self) -> bool:
        p = self._collect_profile()
        if not p.local_path or not os.path.isdir(p.local_path):
            QMessageBox.warning(self, "路徑錯誤", "請先選擇有效的本地資料夾。")
            return False
        if not p.remote_path:
            QMessageBox.warning(self, "路徑錯誤", "請輸入遠端目錄。")
            return False
        if self.engine is None:
            QMessageBox.warning(self, "尚未連線", "請先點「連線測試」建立連線。")
            return False
        return True

    def _on_full_sync(self):
        if not self._validate_for_sync():
            return
        if self._sync_worker is not None and self._sync_worker.isRunning():
            QMessageBox.information(self, "正在同步", "已有同步任務進行中。")
            return
        p = self._collect_profile()
        rule = self._current_rule()
        self.sync_status.setText("狀態: 完整同步中…")
        self._log("[同步] 開始完整同步")
        self._sync_worker = FullSyncWorker(
            self.engine, p.local_path, p.remote_path, rule, p.delete_extra_remote
        )
        self._sync_worker.finished_ok.connect(self._on_sync_done)
        self._sync_worker.failed.connect(self._on_sync_failed)
        self._sync_worker.start()
        self._update_state()

    def _on_sync_done(self, stats: dict):
        msg = (
            f"完成：上傳 {stats.get('uploaded', 0)}、"
            f"略過 {stats.get('skipped', 0)}、"
            f"刪除 {stats.get('deleted', 0)}、"
            f"錯誤 {stats.get('errors', 0)}"
        )
        self._log(f"[同步] {msg}")
        self.sync_status.setText(f"狀態: 閒置（上次 {msg}）")
        self._update_state()

    def _on_sync_failed(self, err: str):
        self._log(f"[同步] 失敗: {err}")
        self.sync_status.setText("狀態: 失敗")
        QMessageBox.critical(self, "同步失敗", err)
        self._update_state()

    def _on_cancel_sync(self):
        if self._sync_worker is not None and self._sync_worker.isRunning():
            self._sync_worker.request_stop()
            self._log("[同步] 使用者要求取消")

    # ----------------------------------------------------- Auto sync
    def _on_auto_start(self):
        if not self._validate_for_sync():
            return
        if self.auto_ctrl is not None:
            return
        p = self._collect_profile()
        rule = self._current_rule()
        local = p.local_path
        remote = p.remote_path
        delete_extra = p.delete_extra_remote
        engine = self.engine

        def cb(rel):
            try:
                if rel is None:
                    engine.sync(local, remote, rule, delete_extra=delete_extra)
                else:
                    engine.sync_one_file(local, remote, rel)
            except Exception as e:
                self.logger(f"[自動同步] {e}")

        self.auto_ctrl = AutoSyncController(
            local, cb, log=self.logger,
            debounce_sec=1.0,
            full_scan_every=int(p.sync_interval),
        )
        self.auto_ctrl.start()
        self.sync_status.setText("狀態: 自動同步中")
        self._update_state()

    def _on_auto_stop(self):
        if self.auto_ctrl is not None:
            self.auto_ctrl.stop()
            self.auto_ctrl = None
            self.sync_status.setText("狀態: 閒置")
        self._update_state()

    # ----------------------------------------------------- State
    def _update_state(self):
        connected = self.engine is not None
        syncing = self._sync_worker is not None and self._sync_worker.isRunning()
        auto = self.auto_ctrl is not None
        self.btn_disconnect.setEnabled(connected)
        self.btn_connect.setEnabled(not syncing)
        self.btn_full.setEnabled(connected and not syncing)
        self.btn_auto_start.setEnabled(connected and not auto and not syncing)
        self.btn_auto_stop.setEnabled(auto)
        self.btn_cancel.setEnabled(syncing)

    # ----------------------------------------------------- Close
    def closeEvent(self, event):
        try:
            self._on_auto_stop()
            if self._sync_worker is not None and self._sync_worker.isRunning():
                self._sync_worker.request_stop()
                self._sync_worker.wait(3000)
            if self.engine is not None:
                self.engine.close()
        except Exception:
            traceback.print_exc()
        event.accept()
