"""The application's single main window.

Threading model: every network call runs on Qt's global thread pool via
:class:`~app.workers.Worker`; results arrive back on the GUI thread through
queued signals. Fresh searches carry a monotonically increasing generation
id so that a slow, superseded response can never overwrite newer results.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Callable, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from xivapi import (
    LANGUAGES,
    XIVAPIClient,
)
from xivapi.client import DEFAULT_SHEETS, POPULAR_SHEETS

from .style import BORDER, PANEL_HI, STYLESHEET
from .widgets import DetailPanel, FlowLayout, ResultItemWidget
from .workers import Worker

# Fields requested for every search result — enough to render the result
# card (name + icon) and a short description. The API returns whichever of
# these a given sheet actually has and silently omits the rest.
DISPLAY_FIELDS = "Name,Icon,Description"

# Upper bound on the in-memory icon cache (full-resolution QPixmaps). Evicted
# least-recently-used so a long browsing session can't grow memory without end.
ICON_CACHE_MAX = 512


class MainWindow(QMainWindow):
    def __init__(self, client: Optional[XIVAPIClient] = None):
        super().__init__()
        self.client = client or XIVAPIClient()
        self._pool = self._make_thread_pool()

        # request-tracking state
        self._search_id = 0          # generation of the current fresh search
        self._detail_token = 0       # generation of the current detail view
        self._busy_count = 0         # reference count of in-flight foreground ops
        self._cursor: Optional[str] = None
        self._icon_cache: "OrderedDict[str, QPixmap]" = OrderedDict()
        self._syncing_sheets = False
        # lower-cased sheet name -> canonical casing, for the case-sensitive API.
        self._sheet_canonical: dict[str, str] = {
            s.lower(): s for s in (*POPULAR_SHEETS, *DEFAULT_SHEETS)
        }
        # Keep strong references to in-flight workers so neither the runnable
        # nor its signals are collected before delivery. Discarded on finish.
        self._workers: set[Worker] = set()

        self._ph_small = self._make_placeholder(ResultItemWidget.ICON_SIZE)
        self._ph_large = self._make_placeholder(DetailPanel.ICON_SIZE)

        self.setWindowTitle("XIVAPI Explorer")
        self.resize(1160, 740)
        self.setMinimumSize(900, 560)
        self.setStyleSheet(STYLESHEET)

        self._build_ui()
        self._load_sheets_async()
        self._update_query_hint()
        self._query_edit.setFocus()

    # ------------------------------------------------------------------ #
    # UI construction
    # ------------------------------------------------------------------ #
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 14, 16, 8)
        outer.setSpacing(10)

        outer.addLayout(self._build_query_row())
        outer.addLayout(self._build_options_row())
        outer.addWidget(self._build_sheets_area())
        outer.addWidget(self._build_body(), 1)

        self.setCentralWidget(root)
        self._build_statusbar()

    def _build_query_row(self) -> QHBoxLayout:
        self._query_edit = QLineEdit()
        self._query_edit.setObjectName("QueryEdit")
        self._query_edit.setPlaceholderText("Search game data — e.g. potion")
        self._query_edit.setToolTip(
            "Simple mode: type any term and it matches on Name.\n"
            "Advanced mode: write a full clause, e.g.\n"
            '    Name~"rainbow" +LevelItem>=100\n'
            '    ClassJob.Abbreviation="PCT"'
        )
        self._query_edit.returnPressed.connect(self._start_search)
        self._query_edit.textChanged.connect(self._update_query_hint)

        self._search_btn = QPushButton("Search")
        self._search_btn.setObjectName("PrimaryButton")
        self._search_btn.setMinimumWidth(110)
        self._search_btn.clicked.connect(self._start_search)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._query_edit, 1)
        row.addWidget(self._search_btn)
        return row

    def _build_options_row(self) -> QHBoxLayout:
        self._advanced_check = _make_toggle("Advanced query")
        self._advanced_check.toggled.connect(self._on_mode_changed)

        self._language = QComboBox()
        self._language.addItems(LANGUAGES)
        self._language.setToolTip("Language for returned text")

        self._limit = QSpinBox()
        self._limit.setRange(1, 100)
        self._limit.setValue(50)
        self._limit.setToolTip("Maximum results per page")

        self._hint = QLabel()
        self._hint.setObjectName("Hint")

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self._advanced_check)
        row.addWidget(_dim_label("Language"))
        row.addWidget(self._language)
        row.addWidget(_dim_label("Limit"))
        row.addWidget(self._limit)
        row.addSpacing(6)
        row.addWidget(self._hint, 1)
        return row

    def _build_sheets_area(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        label = _section_label("SHEETS TO SEARCH")

        self._sheets_edit = QLineEdit(", ".join(DEFAULT_SHEETS))
        self._sheets_edit.setPlaceholderText("Comma-separated sheet names, e.g. Item, Action")
        self._sheets_edit.textChanged.connect(self._on_sheets_text_changed)
        self._sheets_edit.returnPressed.connect(self._start_search)

        self._add_sheet = QComboBox()
        self._add_sheet.setEditable(True)
        self._add_sheet.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._add_sheet.setMinimumWidth(200)
        self._add_sheet.lineEdit().setPlaceholderText("Add any sheet…")
        self._add_sheet.setToolTip("Type to search all sheets, Enter to add")
        self._add_sheet.lineEdit().returnPressed.connect(self._on_add_sheet)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self._sheets_edit, 1)
        top.addWidget(self._add_sheet)

        # popular quick-pick chips
        chips_host = QWidget()
        flow = FlowLayout(chips_host, margin=0, spacing=6)
        self._chips: dict[str, QPushButton] = {}
        for name in POPULAR_SHEETS:
            chip = QPushButton(name)
            chip.setObjectName("Chip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.toggled.connect(lambda checked, n=name: self._on_chip_toggled(n, checked))
            self._chips[name] = chip
            flow.addWidget(chip)

        layout.addWidget(label)
        layout.addLayout(top)
        layout.addWidget(chips_host)
        self._sync_chips()
        return container

    def _build_body(self) -> QSplitter:
        # left: results list
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        self._results = QListWidget()
        self._results.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._results.setUniformItemSizes(False)
        self._results.currentItemChanged.connect(self._on_selection)

        self._load_more = QPushButton("Load more results")
        self._load_more.clicked.connect(self._load_more_results)
        self._load_more.setVisible(False)

        left_layout.addWidget(_section_label("RESULTS"))
        left_layout.addWidget(self._results, 1)
        left_layout.addWidget(self._load_more)

        # right: detail panel
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        self.detail = DetailPanel()
        self.detail.load_full_requested.connect(self._on_load_full)
        right_layout.addWidget(_section_label("DETAIL"))
        right_layout.addWidget(self.detail, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 5)
        splitter.setSizes([460, 640])
        splitter.setChildrenCollapsible(False)
        return splitter

    def _build_statusbar(self) -> None:
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate
        self._progress.setFixedWidth(140)
        self._progress.setTextVisible(False)
        self._progress.setVisible(False)
        self.statusBar().addPermanentWidget(self._progress)
        self._set_status("Ready. Enter a term and press Search.")

    # ------------------------------------------------------------------ #
    # Search
    # ------------------------------------------------------------------ #
    def _start_search(self) -> None:
        query = self._build_query()
        if query is None:
            return
        sheets = self._current_sheets()
        if not sheets:
            self._set_status("Add at least one sheet to search.")
            return

        self._search_id += 1
        gen = self._search_id
        self._cursor = None
        self._results.clear()
        self.detail.clear()
        self._detail_token += 1
        self._load_more.setVisible(False)
        self._push_busy("Searching…")

        self._run(
            lambda: self.client.search(
                query,
                sheets,
                fields=DISPLAY_FIELDS,
                language=self._current_language(),
                limit=self._limit.value(),
            ),
            on_result=lambda data: self._on_page(data, replace=True, gen=gen),
            on_error=lambda msg: self._on_request_error(msg, gen),
            on_finished=self._pop_busy,
        )

    def _load_more_results(self) -> None:
        if not self._cursor:
            return
        gen = self._search_id
        cursor = self._cursor
        self._push_busy("Loading more…")
        self._run(
            lambda: self.client.search("", None, cursor=cursor, limit=self._limit.value()),
            on_result=lambda data: self._on_page(data, replace=False, gen=gen),
            on_error=lambda msg: self._on_request_error(msg, gen),
            on_finished=self._pop_busy,
        )

    def _on_page(self, data: dict, replace: bool, gen: int) -> None:
        if gen != self._search_id:
            return  # a newer search superseded this one
        if not isinstance(data, dict):
            self._set_status("Unexpected response from server.")
            return
        results = data.get("results")
        if not isinstance(results, list):
            results = []
        self._cursor = data.get("next")

        if not replace and not results:
            self._cursor = None
            self._load_more.setVisible(False)
            self._set_status("No more results.")
            return

        if replace:
            self._results.clear()
        for result in results:
            if isinstance(result, dict):
                self._add_result(result, gen)

        count = self._results.count()
        version = data.get("version", "?")
        if count == 0:
            self._set_status("No results. Try a different term or sheet.")
        else:
            more = "  ·  more available" if self._cursor else ""
            plural = "s" if count != 1 else ""
            self._set_status(f"{count} result{plural}{more}  ·  game version {version}")

        self._load_more.setVisible(bool(self._cursor) and count > 0)
        if replace and count:
            self._results.setCurrentRow(0)

    def _add_result(self, result: dict, gen: int) -> None:
        item = QListWidgetItem(self._results)
        widget = ResultItemWidget(result)
        hint = widget.sizeHint()
        hint.setHeight(max(56, hint.height()))
        item.setSizeHint(hint)
        self._results.setItemWidget(item, widget)
        self._load_list_icon(widget, gen)

    # ------------------------------------------------------------------ #
    # Selection / detail
    # ------------------------------------------------------------------ #
    def _on_selection(self, current: QListWidgetItem, _previous) -> None:
        if current is None:
            return
        widget = self._results.itemWidget(current)
        if not isinstance(widget, ResultItemWidget):
            return
        self.detail.show_result(widget.result)
        self._detail_token += 1
        self.detail.set_full_enabled(self._busy_count == 0)
        self._load_detail_icon(self._detail_token)
        # Replace any stale "Loading full row…" text from a superseded fetch.
        result = widget.result
        self._set_status(f"Selected {result.get('sheet')} #{result.get('row_id')}")

    def _on_load_full(self, sheet: str, row_id: Any) -> None:
        self._detail_token += 1
        token = self._detail_token
        self._push_busy(f"Loading full row {sheet} #{row_id}…")

        def apply(data: dict) -> None:
            if token != self._detail_token:
                return
            fields = data.get("fields", {}) if isinstance(data, dict) else {}
            self.detail.set_fields(fields or {})
            self._load_detail_icon(token)
            self._set_status(f"Loaded all fields for {sheet} #{row_id}.")

        def on_error(msg: str) -> None:
            if token != self._detail_token:
                return  # a newer selection/fetch superseded this one
            self._set_status(f"Error: {msg}")

        self._run(
            lambda: self.client.row(sheet, row_id, language=self._current_language()),
            on_result=apply,
            on_error=on_error,
            on_finished=self._pop_busy,
        )

    # ------------------------------------------------------------------ #
    # Icons
    # ------------------------------------------------------------------ #
    def _load_list_icon(self, widget: ResultItemWidget, gen: int) -> None:
        path = widget.icon_path()
        if not path:
            widget.set_icon(self._ph_small)
            return
        cached = self._get_icon(path)
        if cached is not None:
            widget.set_icon(cached)
            return
        widget.set_icon(self._ph_small)

        def apply(data: bytes, p=path, w=widget, g=gen) -> None:
            pixmap = self._pixmap(data)
            if pixmap is None:
                return
            self._put_icon(p, pixmap)
            if g != self._search_id:
                return
            try:
                w.set_icon(pixmap)
            except RuntimeError:
                pass  # the row widget was recycled by a newer search

        self._run(lambda: self.client.asset_bytes(path), on_result=apply)

    def _load_detail_icon(self, token: int) -> None:
        path = self.detail.detail_icon_path()
        if not path:
            self.detail.set_detail_icon(self._ph_large)
            return
        cached = self._get_icon(path)
        if cached is not None:
            self.detail.set_detail_icon(cached)
            return
        self.detail.set_detail_icon(self._ph_large)

        def apply(data: bytes, p=path, t=token) -> None:
            pixmap = self._pixmap(data)
            if pixmap is None:
                return
            self._put_icon(p, pixmap)
            if t != self._detail_token:
                return
            self.detail.set_detail_icon(pixmap)

        self._run(lambda: self.client.asset_bytes(path), on_result=apply)

    # ------------------------------------------------------------------ #
    # Sheets field / chips
    # ------------------------------------------------------------------ #
    def _current_sheets(self) -> list[str]:
        raw = self._sheets_edit.text()
        seen: list[str] = []
        lowered: set[str] = set()
        for part in raw.split(","):
            name = part.strip()
            if name and name.lower() not in lowered:
                # Normalise to the canonical casing — the API's sheet names are
                # case-sensitive PascalCase, so "item" would otherwise miss.
                seen.append(self._sheet_canonical.get(name.lower(), name))
                lowered.add(name.lower())
        return seen

    def _set_sheets(self, sheets: list[str]) -> None:
        self._syncing_sheets = True
        self._sheets_edit.setText(", ".join(sheets))
        self._syncing_sheets = False
        self._sync_chips()

    def _on_sheets_text_changed(self, _text: str) -> None:
        if self._syncing_sheets:
            return
        self._sync_chips()

    def _sync_chips(self) -> None:
        current = {s.lower() for s in self._current_sheets()}
        self._syncing_sheets = True
        for name, chip in self._chips.items():
            chip.setChecked(name.lower() in current)
        self._syncing_sheets = False

    def _on_chip_toggled(self, name: str, checked: bool) -> None:
        if self._syncing_sheets:
            return
        sheets = self._current_sheets()
        lowered = [s.lower() for s in sheets]
        if checked and name.lower() not in lowered:
            sheets.append(name)
        elif not checked and name.lower() in lowered:
            sheets = [s for s in sheets if s.lower() != name.lower()]
        self._set_sheets(sheets)

    def _on_add_sheet(self) -> None:
        name = self._add_sheet.currentText().strip()
        if not name:
            return
        sheets = self._current_sheets()
        if name.lower() not in {s.lower() for s in sheets}:
            sheets.append(name)
            self._set_sheets(sheets)
        self._add_sheet.setCurrentText("")

    def _load_sheets_async(self) -> None:
        def apply(names: list[str]) -> None:
            if not isinstance(names, list):
                return
            # Learn the canonical casing of every real sheet name.
            self._sheet_canonical.update({n.lower(): n for n in names})
            # Preserve anything the user has already typed into the combo.
            typed = self._add_sheet.currentText()
            self._add_sheet.blockSignals(True)
            self._add_sheet.clear()
            self._add_sheet.addItems(sorted(names))
            self._add_sheet.setCurrentText(typed)
            self._add_sheet.blockSignals(False)
            completer = self._add_sheet.completer()
            if completer is not None:
                completer.setCompletionMode(completer.CompletionMode.PopupCompletion)
                completer.setFilterMode(Qt.MatchFlag.MatchContains)

        self._run(
            self.client.sheets,
            on_result=apply,
            on_error=lambda msg: self._set_status(f"Could not load sheet list: {msg}"),
        )

    # ------------------------------------------------------------------ #
    # Query building
    # ------------------------------------------------------------------ #
    def _build_query(self) -> Optional[str]:
        text = self._query_edit.text().strip()
        if self._advanced_check.isChecked():
            if not text:
                self._set_status('Enter a clause, e.g.  Name~"potion" +LevelItem>=100')
                return None
            return text
        if not text:
            self._set_status("Enter a search term.")
            return None
        return f'Name~"{self._escape(text)}"'

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("\\", "\\\\").replace('"', '\\"')

    def _on_mode_changed(self, advanced: bool) -> None:
        if advanced:
            self._query_edit.setPlaceholderText('e.g.  Name~"rainbow" +LevelItem>=100')
        else:
            self._query_edit.setPlaceholderText("Search game data — e.g. potion")
        self._update_query_hint()

    def _update_query_hint(self) -> None:
        query = self._preview_query()
        if query:
            self._hint.setText(f"query:  {query}")
        else:
            self._hint.setText("")

    def _preview_query(self) -> str:
        text = self._query_edit.text().strip()
        if not text:
            return ""
        if self._advanced_check.isChecked():
            return text
        return f'Name~"{self._escape(text)}"'

    def _current_language(self) -> str:
        return self._language.currentText()

    # ------------------------------------------------------------------ #
    # Worker plumbing / status
    # ------------------------------------------------------------------ #
    def _run(
        self,
        fn: Callable[..., Any],
        on_result: Optional[Callable[[Any], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_finished: Optional[Callable[[], None]] = None,
    ) -> None:
        worker = Worker(fn)
        if on_result is not None:
            worker.signals.result.connect(on_result)
        if on_error is not None:
            worker.signals.error.connect(on_error)
        if on_finished is not None:
            worker.signals.finished.connect(on_finished)
        # Retain until finished (see self._workers), then release so the
        # runnable and its signals are collected on the main thread.
        self._workers.add(worker)
        worker.signals.finished.connect(lambda w=worker: self._workers.discard(w))
        self._pool.start(worker)

    def _on_request_error(self, message: str, gen: int) -> None:
        if gen != self._search_id:
            return
        self._set_status(f"Error: {message}")

    def _push_busy(self, message: Optional[str] = None) -> None:
        """Begin one foreground operation. Busy is reference-counted so that a
        finishing operation can never clear the indicator while another is
        still running (e.g. a stale full-row load during a newer search)."""
        self._busy_count += 1
        self._update_busy()
        if message:
            self._set_status(message)

    def _pop_busy(self) -> None:
        self._busy_count = max(0, self._busy_count - 1)
        self._update_busy()

    def _update_busy(self) -> None:
        busy = self._busy_count > 0
        self._progress.setVisible(busy)
        self._search_btn.setEnabled(not busy)
        self._load_more.setEnabled(not busy)
        self.detail.set_full_enabled(not busy)

    def _set_status(self, text: str) -> None:
        self.statusBar().showMessage(text)

    def _get_icon(self, path: str) -> Optional[QPixmap]:
        pixmap = self._icon_cache.get(path)
        if pixmap is not None:
            self._icon_cache.move_to_end(path)
        return pixmap

    def _put_icon(self, path: str, pixmap: QPixmap) -> None:
        self._icon_cache[path] = pixmap
        self._icon_cache.move_to_end(path)
        while len(self._icon_cache) > ICON_CACHE_MAX:
            self._icon_cache.popitem(last=False)

    # ------------------------------------------------------------------ #
    # Small helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _pixmap(data: bytes) -> Optional[QPixmap]:
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            return pixmap
        return None

    @staticmethod
    def _make_placeholder(size: int) -> QPixmap:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(BORDER))
        painter.setBrush(QColor(PANEL_HI))
        painter.drawRoundedRect(1, 1, size - 2, size - 2, 8, 8)
        painter.end()
        return pixmap

    def _make_thread_pool(self):
        from PySide6.QtCore import QThreadPool

        # Own the pool (parented to the window) so shutdown is deterministic
        # and independent of the shared global pool.
        pool = QThreadPool(self)
        # Enough headroom for parallel icon downloads without hammering the API.
        pool.setMaxThreadCount(8)
        return pool

    def closeEvent(self, event):  # noqa: N802 - Qt override
        # Invalidate every pending request so any slot that still fires during
        # drain is a no-op, then wait briefly for running workers and flush the
        # queued signal deliveries while widgets are still alive.
        self._search_id += 1
        self._detail_token += 1
        self._pool.clear()  # drop queued (not-yet-started) work
        # A running request can only be interrupted by its own read timeout
        # (bounded by the client's DEFAULT_TIMEOUT). Wait a short grace period
        # for the common fast case; if something is genuinely stuck, note it
        # rather than let the pool destructor block process exit silently.
        if not self._pool.waitForDone(3000):
            import sys

            # sys.stderr is None when launched without a console (e.g. Windows
            # pythonw.exe), so guard before writing.
            if sys.stderr is not None:
                sys.stderr.write(
                    "xivapi-explorer: closing while a request is still in "
                    "flight; it will finish or time out shortly.\n"
                )
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()
        super().closeEvent(event)


# --------------------------------------------------------------------------- #
# Tiny label/toggle factories
# --------------------------------------------------------------------------- #
def _dim_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Hint")
    return label


def _section_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("SectionLabel")
    return label


def _make_toggle(text: str):
    from PySide6.QtWidgets import QCheckBox

    box = QCheckBox(text)
    box.setToolTip(
        "Off: your text matches on Name.\n"
        "On: type a full XIVAPI query clause yourself."
    )
    return box
