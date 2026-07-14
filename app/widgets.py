"""Reusable custom widgets: a wrapping chip layout, a search-result row,
and the detail panel that inspects a selected result.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


# --------------------------------------------------------------------------- #
# Field helpers
# --------------------------------------------------------------------------- #
def display_name(sheet: str, row_id: Any, fields: dict) -> str:
    """Best-effort human label for a row."""
    for key in ("Name", "Singular", "Text", "Description"):
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0]
    return f"{sheet} #{row_id}"


def icon_path(fields: dict) -> Optional[str]:
    """Extract the best asset path from an ``Icon`` field, if present."""
    icon = fields.get("Icon")
    if isinstance(icon, dict):
        return icon.get("path_hr1") or icon.get("path")
    return None


def is_reference(value: dict) -> bool:
    return "row_id" in value and "sheet" in value and "fields" in value


def is_icon(value: dict) -> bool:
    return "path" in value and ("path_hr1" in value or "id" in value)


# --------------------------------------------------------------------------- #
# FlowLayout — lays out chips left-to-right, wrapping to new rows as needed.
# Adapted from the standard Qt "Flow Layout" example.
# --------------------------------------------------------------------------- #
class FlowLayout(QLayout):
    def __init__(self, parent=None, margin=0, spacing=6):
        super().__init__(parent)
        self._items: list = []
        self.setContentsMargins(QMargins(margin, margin, margin, margin))
        self.setSpacing(spacing)

    def __del__(self):
        while self._items:
            self._items.pop()

    def addItem(self, item):  # noqa: N802 - Qt override
        self._items.append(item)

    def count(self):  # noqa: N802
        return len(self._items)

    def itemAt(self, index):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, width):  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(
            margins.left() + margins.right(), margins.top() + margins.bottom()
        )
        return size

    def _do_layout(self, rect, test_only):
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        x, y = effective.x(), effective.y()
        line_height = 0
        spacing = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + spacing
            if next_x - spacing > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + spacing
                next_x = x + hint.width() + spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


# --------------------------------------------------------------------------- #
# Result row widget
# --------------------------------------------------------------------------- #
class ResultItemWidget(QWidget):
    """One search hit: icon thumbnail + name + 'Sheet · #id · score'."""

    ICON_SIZE = 40

    def __init__(self, result: dict, parent=None):
        super().__init__(parent)
        self.result = result
        sheet = result.get("sheet", "?")
        row_id = result.get("row_id", "?")
        fields = result.get("fields", {}) or {}
        score = result.get("score")

        self._icon = QLabel()
        self._icon.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon.setScaledContents(True)

        name = QLabel(display_name(sheet, row_id, fields))
        name.setObjectName("Title")
        name.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

        score_txt = f" · {score:.2f}" if isinstance(score, (int, float)) else ""
        subtitle = QLabel(f"{sheet} · #{row_id}{score_txt}")
        subtitle.setObjectName("Hint")

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        text_col.addWidget(name)
        text_col.addWidget(subtitle)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)
        layout.addWidget(self._icon)
        layout.addLayout(text_col, 1)

    def icon_path(self) -> Optional[str]:
        return icon_path(self.result.get("fields", {}) or {})

    def set_icon(self, pixmap: QPixmap) -> None:
        self._icon.setPixmap(pixmap)


# --------------------------------------------------------------------------- #
# Detail panel
# --------------------------------------------------------------------------- #
class DetailPanel(QWidget):
    """Shows the fields of the selected result and offers a full-row fetch."""

    ICON_SIZE = 64
    load_full_requested = Signal(str, object)  # (sheet, row_id)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sheet: Optional[str] = None
        self._row_id: Any = None
        self._fields: dict = {}

        # header
        self._icon = QLabel()
        self._icon.setFixedSize(self.ICON_SIZE, self.ICON_SIZE)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon.setScaledContents(True)

        self._name = QLabel("Select a result")
        self._name.setObjectName("DetailName")
        self._name.setWordWrap(True)
        self._meta = QLabel("")
        self._meta.setObjectName("DetailMeta")

        header_text = QVBoxLayout()
        header_text.setContentsMargins(0, 0, 0, 0)
        header_text.setSpacing(2)
        header_text.addStretch(1)
        header_text.addWidget(self._name)
        header_text.addWidget(self._meta)
        header_text.addStretch(1)

        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(header_text, 1)

        # fields tree
        self._tree = QTreeWidget()
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels(["Field", "Value"])
        self._tree.setRootIsDecorated(True)
        self._tree.setAlternatingRowColors(False)
        self._tree.header().setStretchLastSection(True)
        self._tree.setColumnWidth(0, 200)

        # actions
        self._full_btn = QPushButton("Load full row")
        self._full_btn.clicked.connect(self._emit_load_full)
        self._copy_btn = QPushButton("Copy JSON")
        self._copy_btn.clicked.connect(self._copy_json)
        actions = QHBoxLayout()
        actions.addWidget(self._full_btn)
        actions.addWidget(self._copy_btn)
        actions.addStretch(1)

        # placeholder shown before anything is selected
        self._placeholder = QLabel(
            "Search on the left, then select a result to inspect its fields."
        )
        self._placeholder.setObjectName("Placeholder")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setWordWrap(True)

        self._body = QWidget()
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(10)
        body_layout.addLayout(header)
        body_layout.addWidget(self._tree, 1)
        body_layout.addLayout(actions)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._placeholder, 1)
        outer.addWidget(self._body, 1)
        self._show_placeholder(True)

    # -- public API ------------------------------------------------------ #
    def show_result(self, result: dict) -> None:
        self._sheet = result.get("sheet")
        self._row_id = result.get("row_id")
        self._fields = result.get("fields", {}) or {}
        self._name.setText(display_name(self._sheet or "?", self._row_id, self._fields))
        score = result.get("score")
        score_txt = f"  ·  score {score:.3f}" if isinstance(score, (int, float)) else ""
        self._meta.setText(f"{self._sheet}  ·  row #{self._row_id}{score_txt}")
        self._icon.clear()
        self._populate(self._fields)
        self._full_btn.setEnabled(self._sheet is not None and self._row_id is not None)
        self._show_placeholder(False)

    def set_fields(self, fields: dict) -> None:
        """Replace the displayed fields (used after a full-row fetch)."""
        self._fields = fields or {}
        self._populate(self._fields)

    def detail_icon_path(self) -> Optional[str]:
        return icon_path(self._fields)

    def set_full_enabled(self, enabled: bool) -> None:
        """Enable/disable the 'Load full row' action (guarded by busy state)."""
        self._full_btn.setEnabled(
            enabled and self._sheet is not None and self._row_id is not None
        )

    def set_detail_icon(self, pixmap: QPixmap) -> None:
        self._icon.setPixmap(pixmap)

    def clear(self) -> None:
        self._sheet = None
        self._row_id = None
        self._fields = {}
        self._tree.clear()
        self._icon.clear()
        self._show_placeholder(True)

    # -- internals ------------------------------------------------------- #
    def _show_placeholder(self, visible: bool) -> None:
        self._placeholder.setVisible(visible)
        self._body.setVisible(not visible)

    def _populate(self, fields: dict) -> None:
        self._tree.clear()
        for key, value in fields.items():
            self._add_node(self._tree.invisibleRootItem(), key, value)
        self._tree.expandToDepth(0)

    def _add_node(self, parent, key: str, value: Any) -> None:
        item = QTreeWidgetItem(parent)
        item.setText(0, str(key))
        if isinstance(value, dict):
            if is_reference(value):
                item.setText(1, f"→ {value['sheet']} #{value['row_id']}")
                for k, v in (value.get("fields") or {}).items():
                    self._add_node(item, k, v)
            elif is_icon(value):
                item.setText(1, value.get("path", ""))
            else:
                for k, v in value.items():
                    self._add_node(item, k, v)
        elif isinstance(value, list):
            item.setText(1, f"[{len(value)} items]")
            for index, entry in enumerate(value):
                self._add_node(item, str(index), entry)
        else:
            text = str(value)
            flat = " ".join(text.split())
            item.setText(1, flat[:400])
            if flat != text or len(flat) > 400:
                item.setToolTip(1, text)

    def _emit_load_full(self) -> None:
        if self._sheet is not None and self._row_id is not None:
            self.load_full_requested.emit(self._sheet, self._row_id)

    def _copy_json(self) -> None:
        payload = {
            "sheet": self._sheet,
            "row_id": self._row_id,
            "fields": self._fields,
        }
        QGuiApplication.clipboard().setText(json.dumps(payload, indent=2, ensure_ascii=False))
