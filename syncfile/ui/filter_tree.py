import os
import posixpath

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QIcon
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem

from syncfile.filter import FilterMode, FilterRule


INCLUDED_BG = QColor(220, 248, 220)   # light green
EXCLUDED_BG = QColor(255, 220, 220)   # light red
INCLUDED_FG = QColor(20, 100, 20)
EXCLUDED_FG = QColor(160, 30, 30)


class FilterTreeWidget(QTreeWidget):
    """Recursive file tree that visualizes the effective filter result.

    Each file/folder shows:
    - Green row  = will be transferred (passes filter)
    - Red row    = will be skipped (filtered out)
    - Status column text: [包含] / [排除]
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabels(["名稱", "大小", "狀態"])
        self.setColumnWidth(0, 360)
        self.setColumnWidth(1, 90)
        self.setColumnWidth(2, 80)
        self.setAlternatingRowColors(False)
        self.setUniformRowHeights(True)
        self._local_root: str = ""
        self._rule: FilterRule = FilterRule()
        self._max_items = 20000
        self._counter = 0

    def load(self, local_root: str, rule: FilterRule):
        self.clear()
        self._counter = 0
        self._local_root = local_root
        self._rule = rule
        if not local_root or not os.path.isdir(local_root):
            root = QTreeWidgetItem(self, ["(請先選擇有效的本地資料夾)", "", ""])
            root.setFlags(Qt.ItemFlag.NoItemFlags)
            return
        root_item = QTreeWidgetItem(
            self, [os.path.basename(local_root.rstrip("/\\")) or local_root, "", ""]
        )
        root_item.setIcon(0, self.style().standardIcon(
            self.style().StandardPixmap.SP_DirIcon))
        self._populate(root_item, local_root, "")
        root_item.setExpanded(True)

    def _fmt_size(self, n: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024:
                return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024
        return f"{n:.1f} TB"

    def _style_row(self, item: QTreeWidgetItem, included: bool):
        text = "包含" if included else "排除"
        bg = INCLUDED_BG if included else EXCLUDED_BG
        fg = INCLUDED_FG if included else EXCLUDED_FG
        item.setText(2, text)
        brush_bg = QBrush(bg)
        brush_fg = QBrush(fg)
        for col in range(self.columnCount()):
            item.setBackground(col, brush_bg)
            item.setForeground(col, brush_fg)

    def _populate(self, parent_item: QTreeWidgetItem, abs_path: str, rel_path: str):
        if self._counter >= self._max_items:
            return
        try:
            entries = sorted(os.listdir(abs_path), key=str.lower)
        except OSError:
            return
        # dirs first
        dirs = []
        files = []
        for name in entries:
            full = os.path.join(abs_path, name)
            try:
                if os.path.isdir(full):
                    dirs.append(name)
                else:
                    files.append(name)
            except OSError:
                continue

        for name in dirs:
            if self._counter >= self._max_items:
                break
            self._counter += 1
            full = os.path.join(abs_path, name)
            sub_rel = posixpath.join(rel_path, name) if rel_path else name
            include_dir = self._rule.should_traverse_dir(sub_rel)
            item = QTreeWidgetItem(parent_item, [name + "/", "", ""])
            item.setIcon(0, self.style().standardIcon(
                self.style().StandardPixmap.SP_DirIcon))
            self._style_row(item, include_dir)
            if include_dir:
                self._populate(item, full, sub_rel)

        for name in files:
            if self._counter >= self._max_items:
                break
            self._counter += 1
            full = os.path.join(abs_path, name)
            sub_rel = posixpath.join(rel_path, name) if rel_path else name
            included = self._rule.should_include_file(sub_rel)
            try:
                size = os.path.getsize(full)
            except OSError:
                size = 0
            item = QTreeWidgetItem(parent_item, [name, self._fmt_size(size), ""])
            item.setIcon(0, self.style().standardIcon(
                self.style().StandardPixmap.SP_FileIcon))
            self._style_row(item, included)
