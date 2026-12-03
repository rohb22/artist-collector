from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import Config, state_path
from ..download.fetch import Downloader, find_ffmpeg, js_runtime_warning
from ..filter.dedupe import CanonicalResult
from ..library.browsers import installed_browsers
from ..library.paths import artist_folder, plan_targets
from ..library.report import write_report
from ..library.state import StateDB
from ..models import Artist, CanonicalSong, ExclusionReason
from ..pipeline import DownloadOutcome, Pipeline
from ..runtime import ensure_runtime, runtime_ready

KEEP_TITLES: dict[ExclusionReason, str] = {
    ExclusionReason.REMIX: "Remixes",
    ExclusionReason.LIVE: "Live versions",
    ExclusionReason.ALT_RENDITION: "Acoustic / alternate renditions",
    ExclusionReason.SESSION: "Radio sessions",
    ExclusionReason.INSTRUMENTAL: "Instrumentals / karaoke",
    ExclusionReason.DEMO: "Demos",
    ExclusionReason.NON_SONG: "Interludes / skits",
    ExclusionReason.RE_RECORD: "Re-recordings",
}

_STYLESHEET = """
QWidget { background-color: #1b1c1f; color: #e8e8ea; font-size: 13px; }
QLineEdit, QSpinBox, QDoubleSpinBox {
    background: #26272b; border: 1px solid #3a3b40; border-radius: 6px; padding: 6px;
}
QPushButton {
    background: #2f3036; border: 1px solid #3f4046; border-radius: 6px; padding: 6px 14px;
}
QPushButton:hover { background: #3a3b42; }
QPushButton:disabled { color: #77787d; background: #242529; }
QTableWidget {
    background: #202126; alternate-background-color: #24252a;
    gridline-color: #303136; border: 1px solid #34353a;
}
QHeaderView::section {
    background: #26272c; border: none; padding: 6px; color: #b9bcc4;
}
QTabWidget::pane { border: 1px solid #34353a; }
QTabBar::tab { background: #26272c; padding: 7px 16px; }
QTabBar::tab:selected { background: #34353c; }
QProgressBar {
    background: #26272b; border: 1px solid #3a3b40; border-radius: 4px; text-align: center;
}
QProgressBar::chunk { background: #4f8cff; }
QLabel#artistLabel { font-size: 17px; font-weight: 600; }
QLabel#summaryLabel { color: #9aa0a6; }
"""


class JobThread(QThread):
    """Runs a blocking pipeline call off the GUI thread."""

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)
    outcome = Signal(object)

    def __init__(self, work: Callable[[JobThread], object]) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        try:
            result = self._work(self)
        except Exception as exc:  # surfaced in the UI, never crashes the app
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(result)


class SetupDialog(QDialog):
    """First-run download of the portable runtime (yt-dlp + ffmpeg)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Artist Collector — first-time setup")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumWidth(500)
        self._ok: bool | None = None
        self._error = ""

        label = QLabel(
            "Setting up once (about 110 MB total): downloading yt-dlp and ffmpeg.\n"
            "They are stored in your local app data folder and reused on every launch."
        )
        label.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.detail = QLabel("Preparing…")
        self.detail.setObjectName("summaryLabel")

        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.bar)
        layout.addWidget(self.detail)

        self._thread = JobThread(
            lambda worker: ensure_runtime(
                progress=lambda name, done, total: worker.progress.emit(done, total, name)
            )
        )
        self._thread.progress.connect(self._on_progress)
        self._thread.succeeded.connect(self._on_succeeded)
        self._thread.failed.connect(self._on_failed)
        self._thread.finished.connect(self._on_finished)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_progress(self, done: int, total: int, name: str) -> None:
        megabytes = done // (1 << 20)
        if total > 0:
            self.detail.setText(
                f"Downloading {name}… {megabytes} MB of {total // (1 << 20)} MB"
            )
            self.bar.setRange(0, total)
            self.bar.setValue(min(done, total))
        else:
            self.detail.setText(f"Downloading {name}… {megabytes} MB")

    def _on_succeeded(self, _result: object) -> None:
        self._ok = True

    def _on_failed(self, message: str) -> None:
        self._ok = False
        self._error = message

    def _on_finished(self) -> None:
        if self._ok:
            self.accept()
            return
        QMessageBox.critical(
            self,
            "Setup failed",
            "Could not install the runtime:\n\n" + (self._error or "Unknown error"),
        )
        self.reject()


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(480)
        self._cfg = cfg.model_copy(deep=True)

        form = QFormLayout()

        output_row = QHBoxLayout()
        self.output_edit = QLineEdit(str(cfg.output_root))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(browse)
        output_widget = QWidget()
        output_widget.setLayout(output_row)
        form.addRow("Output folder", output_widget)

        self.depth_spin = QSpinBox()
        self.depth_spin.setRange(1, 25)
        self.depth_spin.setValue(cfg.search_depth)
        form.addRow("YouTube candidates per song", self.depth_spin)

        self.score_spin = QDoubleSpinBox()
        self.score_spin.setRange(0.0, 1.0)
        self.score_spin.setSingleStep(0.05)
        self.score_spin.setDecimals(2)
        self.score_spin.setValue(cfg.min_score)
        form.addRow("Minimum match score", self.score_spin)

        self.concurrency_spin = QSpinBox()
        self.concurrency_spin.setRange(1, 4)
        self.concurrency_spin.setValue(cfg.concurrency)
        form.addRow("Parallel downloads", self.concurrency_spin)

        self.browser_combo = QComboBox()
        self.browser_combo.addItem("", "")
        detected = installed_browsers()
        ordered = detected + [
            name
            for name in ("edge", "chrome", "firefox", "brave", "chromium", "opera", "vivaldi")
            if name not in detected
        ]
        for name in ordered:
            label = name.title() + (" (detected)" if name in detected else "")
            self.browser_combo.addItem(label, name)
        index = self.browser_combo.findData(cfg.cookies_from_browser)
        if index >= 0:
            self.browser_combo.setCurrentIndex(index)
        form.addRow("YouTube cookies from browser", self.browser_combo)

        cookies_row = QHBoxLayout()
        self.cookies_edit = QLineEdit(cfg.cookies_file)
        self.cookies_edit.setPlaceholderText("Optional: path to cookies.txt")
        cookies_browse = QPushButton("Browse…")
        cookies_browse.clicked.connect(self._browse_cookies)
        cookies_row.addWidget(self.cookies_edit, 1)
        cookies_row.addWidget(cookies_browse)
        cookies_widget = QWidget()
        cookies_widget.setLayout(cookies_row)
        form.addRow("Cookies file", cookies_widget)

        keep_box = QGroupBox("Also download (normally excluded)")
        keep_layout = QVBoxLayout()
        self.keep_boxes: dict[ExclusionReason, QCheckBox] = {}
        for reason, title in KEEP_TITLES.items():
            box = QCheckBox(title)
            box.setChecked(reason in cfg.keep)
            keep_layout.addWidget(box)
            self.keep_boxes[reason] = box
        keep_box.setLayout(keep_layout)
        form.addRow(keep_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose output folder", self.output_edit.text()
        )
        if chosen:
            self.output_edit.setText(chosen)

    def _browse_cookies(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self, "Choose cookies.txt", self.cookies_edit.text(), "Cookies (*.txt);;All files (*)"
        )
        if chosen:
            self.cookies_edit.setText(chosen)

    def result_config(self) -> Config:
        cfg = self._cfg.model_copy(deep=True)
        text = self.output_edit.text().strip()
        if text:
            cfg.output_root = Path(text)
        cfg.search_depth = self.depth_spin.value()
        cfg.min_score = self.score_spin.value()
        cfg.concurrency = self.concurrency_spin.value()
        cfg.cookies_from_browser = self.browser_combo.currentData() or ""
        cfg.cookies_file = self.cookies_edit.text().strip()
        cfg.keep = {
            reason for reason, box in self.keep_boxes.items() if box.isChecked()
        }
        return cfg


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Artist Collector")
        self.resize(1140, 740)
        self.setMinimumSize(900, 560)

        self.cfg = Config.load()
        self.state = StateDB(state_path())
        self.pipeline = Pipeline(self.cfg, self.state)

        self.artist: Artist | None = None
        self.result: CanonicalResult | None = None
        self.song_by_id: dict[str, CanonicalSong] = {}
        self.row_by_id: dict[str, int] = {}
        self._thread: JobThread | None = None
        self._busy = False
        self._populating = False

        self._build_ui()
        self._set_busy(False)
        self._update_summary()
        warning = js_runtime_warning()
        if warning:
            self.status_label.setText(warning)
        if _runtime_missing():
            self.status_label.setText("First-time setup required — downloading runtime…")
            QTimer.singleShot(0, self._run_setup)

    def _run_setup(self) -> None:
        if runtime_ready():
            return
        dialog = SetupDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status_label.setText("Runtime installed. Ready.")
        else:
            self.status_label.setText("Runtime setup failed — downloads are unavailable.")

    # -- UI construction ---------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        search_row = QHBoxLayout()
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText('Artist name, e.g. "Pink Floyd"')
        self.query_edit.returnPressed.connect(self._search)
        self.search_btn = QPushButton("Search")
        self.search_btn.clicked.connect(self._search)
        self.settings_btn = QPushButton("Settings")
        self.settings_btn.clicked.connect(self._open_settings)
        self.folder_btn = QPushButton("Open folder")
        self.folder_btn.clicked.connect(self._open_folder)
        search_row.addWidget(self.query_edit, 1)
        search_row.addWidget(self.search_btn)
        search_row.addWidget(self.settings_btn)
        search_row.addWidget(self.folder_btn)
        layout.addLayout(search_row)

        self.artist_label = QLabel("")
        self.artist_label.setObjectName("artistLabel")
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("summaryLabel")
        layout.addWidget(self.artist_label)
        layout.addWidget(self.summary_label)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_songs_tab(), "Songs")
        self.tabs.addTab(self._build_excluded_tab(), "Excluded")
        layout.addWidget(self.tabs, 1)

        actions = QHBoxLayout()
        self.select_all_btn = QPushButton("Select all")
        self.select_all_btn.clicked.connect(lambda: self._set_all_checked(True))
        self.select_none_btn = QPushButton("Select none")
        self.select_none_btn.clicked.connect(lambda: self._set_all_checked(False))
        self.selected_label = QLabel("0 selected")
        self.selected_label.setObjectName("summaryLabel")
        self.download_selected_btn = QPushButton("Download selected")
        self.download_selected_btn.clicked.connect(self._download_selected)
        self.download_all_btn = QPushButton("Download all")
        self.download_all_btn.clicked.connect(self._download_all)
        self.retry_btn = QPushButton("Retry failed")
        self.retry_btn.clicked.connect(self._retry_failed)
        actions.addWidget(self.select_all_btn)
        actions.addWidget(self.select_none_btn)
        actions.addWidget(self.selected_label, 1)
        actions.addWidget(self.retry_btn)
        actions.addWidget(self.download_selected_btn)
        actions.addWidget(self.download_all_btn)
        layout.addLayout(actions)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.status_label = QLabel("Search an artist to begin.")
        self.status_label.setObjectName("summaryLabel")
        layout.addWidget(self.progress)
        layout.addWidget(self.status_label)

    def _build_songs_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 6, 0, 0)

        self.songs_table = QTableWidget(0, 7)
        self.songs_table.setHorizontalHeaderLabels(
            ["", "#", "Song", "Album", "Year", "Length", "Status"]
        )
        self.songs_table.verticalHeader().setVisible(False)
        self.songs_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.songs_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.songs_table.setAlternatingRowColors(True)
        self.songs_table.itemChanged.connect(self._on_item_changed)
        header = self.songs_table.horizontalHeader()
        for column, width in ((0, 34), (1, 44)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.songs_table.setColumnWidth(column, width)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for column, width in ((4, 64), (5, 72), (6, 230)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.songs_table.setColumnWidth(column, width)
        layout.addWidget(self.songs_table)
        return widget

    def _build_excluded_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 6, 0, 0)
        self.excluded_table = QTableWidget(0, 4)
        self.excluded_table.setHorizontalHeaderLabels(["Title", "Album", "Reason", "Detail"])
        self.excluded_table.verticalHeader().setVisible(False)
        self.excluded_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.excluded_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.excluded_table.setAlternatingRowColors(True)
        header = self.excluded_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.excluded_table.setColumnWidth(2, 110)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.excluded_table)
        return widget

    # -- state helpers -----------------------------------------------------

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        for widget in (self.query_edit, self.search_btn, self.settings_btn):
            widget.setEnabled(not busy)
        has_result = self.result is not None
        for button in (self.download_selected_btn, self.download_all_btn, self.retry_btn):
            button.setEnabled(not busy and has_result)
        if busy:
            self.progress.setRange(0, 0)
            self.progress.setValue(0)
        if message:
            self.status_label.setText(message)

    def _update_summary(self) -> None:
        if self.result is None:
            self.summary_label.setText("Canonical discography: no artist loaded yet.")
            return
        self.summary_label.setText(
            f"{len(self.result.songs)} songs · {len(self.result.excluded)} tracks excluded"
        )

    def _update_selection_count(self) -> None:
        checked = 0
        for row in range(self.songs_table.rowCount()):
            item = self.songs_table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                checked += 1
        self.selected_label.setText(f"{checked} selected")

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._populating and item.column() == 0:
            self._update_selection_count()

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self._populating = True
        for row in range(self.songs_table.rowCount()):
            item = self.songs_table.item(row, 0)
            if item is not None:
                item.setCheckState(state)
        self._populating = False
        self._update_selection_count()

    # -- searching ---------------------------------------------------------

    def _search(self) -> None:
        if self._busy:
            return
        query = self.query_edit.text().strip()
        if not query:
            return
        self.tabs.setCurrentIndex(0)
        self._set_busy(True, f'Resolving "{query}"…')
        thread = JobThread(lambda worker: self._fetch_job(worker, query))
        self._thread = thread
        thread.progress.connect(self._on_fetch_progress)
        thread.succeeded.connect(self._on_fetched)
        thread.failed.connect(self._on_error)
        thread.finished.connect(self._cleanup_thread)
        thread.start()

    def _fetch_job(self, worker: JobThread, query: str) -> object:
        artist = self.pipeline.resolve(query, chooser=None, auto=True)
        result = self.pipeline.canonical(
            artist,
            progress=lambda done, total, title: worker.progress.emit(done, total, title),
        )
        return artist, result

    def _on_fetch_progress(self, done: int, total: int, title: str) -> None:
        self.status_label.setText(f"Fetching discography {done}/{total} — {title}")

    def _on_fetched(self, payload: object) -> None:
        artist, result = payload  # type: ignore[misc]
        self.artist = artist
        self.result = result
        self.song_by_id = {song.id: song for song in result.songs}
        self._populate_songs(result)
        self._populate_excluded(result)
        self.artist_label.setText(artist.label())
        self._update_summary()
        self._set_busy(False, "Ready.")
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        if not result.songs:
            QMessageBox.information(
                self,
                "No songs found",
                "No canonical songs were found. Check the Excluded tab and the artist name.",
            )

    def _populate_songs(self, result: CanonicalResult) -> None:
        table = self.songs_table
        self._populating = True
        table.setRowCount(0)
        self.row_by_id.clear()
        for index, song in enumerate(result.songs, start=1):
            row = table.rowCount()
            table.insertRow(row)
            self.row_by_id[song.id] = row

            check = QTableWidgetItem("")
            check.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            check.setCheckState(Qt.CheckState.Checked)
            check.setData(Qt.ItemDataRole.UserRole, song.id)
            table.setItem(row, 0, check)

            number = QTableWidgetItem(str(index))
            number.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, 1, number)

            title = QTableWidgetItem(song.title)
            title.setToolTip(song.title)
            table.setItem(row, 2, title)

            album = QTableWidgetItem(song.album or "—")
            album.setToolTip(song.album)
            table.setItem(row, 3, album)

            year = QTableWidgetItem(str(song.year or "—"))
            year.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, 4, year)

            length = QTableWidgetItem(_fmt_duration(song.duration_s))
            length.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            table.setItem(row, 5, length)

            status = QTableWidgetItem("Queued")
            status.setForeground(QBrush(QColor("#9aa0a6")))
            table.setItem(row, 6, status)
        self._populating = False
        self.tabs.setTabText(0, f"Songs ({len(result.songs)})")
        self._update_selection_count()

    def _populate_excluded(self, result: CanonicalResult) -> None:
        table = self.excluded_table
        table.setRowCount(0)
        for excluded in result.excluded:
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(excluded.title))
            table.setItem(row, 1, QTableWidgetItem(excluded.album or "—"))
            table.setItem(row, 2, QTableWidgetItem(excluded.reason.value))
            table.setItem(row, 3, QTableWidgetItem(excluded.detail or "—"))
        self.tabs.setTabText(1, f"Excluded ({len(result.excluded)})")

    # -- downloading -------------------------------------------------------

    def _checked_songs(self) -> list[CanonicalSong]:
        songs: list[CanonicalSong] = []
        for row in range(self.songs_table.rowCount()):
            item = self.songs_table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                song_id = str(item.data(Qt.ItemDataRole.UserRole))
                song = self.song_by_id.get(song_id)
                if song is not None:
                    songs.append(song)
        return songs

    def _download_selected(self) -> None:
        songs = self._checked_songs()
        if not songs:
            QMessageBox.information(self, "Nothing selected", "Tick at least one song.")
            return
        self._download(songs)

    def _download_all(self) -> None:
        if self.result is not None:
            self._download(list(self.result.songs))

    def _retry_failed(self) -> None:
        if self.artist is None:
            return
        failed = self.state.failed_songs(self.artist.mbid)
        if not failed:
            QMessageBox.information(self, "Nothing to retry", "No failed downloads recorded.")
            return
        self._download(failed)

    def _download(self, songs: list[CanonicalSong]) -> None:
        if self._busy or self.artist is None or self.result is None or not songs:
            return
        if find_ffmpeg() is None:
            QMessageBox.warning(
                self,
                "ffmpeg is missing",
                "Artist Collector needs ffmpeg to convert downloads to MP3.\n\n"
                "Install it with:\n    winget install Gyan.FFmpeg\n\n"
                "or set ARTIST_COLLECTOR_FFMPEG to ffmpeg.exe, then reopen Artist"
                " Collector.",
            )
            return

        targets = plan_targets(self.cfg.output_root, self.artist.name, self.result.songs)
        self._set_busy(True, f"Downloading {len(songs)} songs…")
        self.progress.setRange(0, len(songs))
        self.progress.setValue(0)

        thread = JobThread(
            lambda worker: self.pipeline.download_songs(
                self.artist,  # type: ignore[arg-type]
                songs,
                targets,
                on_result=lambda outcome: worker.outcome.emit(outcome),
            )
        )
        self._thread = thread
        thread.outcome.connect(self._on_outcome)
        thread.succeeded.connect(self._on_downloads_done)
        thread.failed.connect(self._on_error)
        thread.finished.connect(self._cleanup_thread)
        thread.start()

    def _on_outcome(self, outcome: DownloadOutcome) -> None:
        row = self.row_by_id.get(outcome.song.id)
        if row is not None:
            item = self.songs_table.item(row, 6)
            if item is not None:
                if outcome.skipped:
                    text, color = "Already present", "#9aa0a6"
                elif outcome.ok:
                    text, color = "Downloaded", "#7ad18b"
                else:
                    text, color = "Failed", "#e06c75"
                item.setText(text)
                item.setForeground(QBrush(QColor(color)))
                item.setToolTip(outcome.error or text)
        self.progress.setValue(min(self.progress.maximum(), self.progress.value() + 1))

    def _on_downloads_done(self, outcomes: object) -> None:
        items: list[DownloadOutcome] = outcomes  # type: ignore[assignment]
        done = [item for item in items if item.ok and not item.skipped]
        skipped = [item for item in items if item.skipped]
        failed = [item for item in items if not item.ok]
        self._set_busy(
            False,
            f"Done — {len(done)} downloaded, {len(skipped)} already present,"
            f" {len(failed)} failed.",
        )

        if self.artist is not None:
            lines = [
                f"Downloaded: {len(done)}",
                f"Already present: {len(skipped)}",
                f"Failed: {len(failed)}",
                "",
            ]
            lines += [f"FAILED {item.song.title}: {item.error}" for item in failed]
            lines += [f"OK {item.song.title} -> {item.path}" for item in done]
            try:
                write_report(
                    artist_folder(self.cfg.output_root, self.artist.name),
                    self.artist.name,
                    lines,
                )
            except OSError:
                pass

        if failed:
            bot_failures = [item for item in failed if "BOT_CHECK" in (item.error or "")]
            if bot_failures and not (
                self.cfg.cookies_from_browser or self.cfg.cookies_file
            ):
                browsers = installed_browsers()
                if browsers:
                    browser = browsers[0]
                    answer = QMessageBox.question(
                        self,
                        "YouTube asked for verification",
                        "YouTube wants to verify the client.\n\n"
                        f"Retry the failed songs using cookies from {browser.title()}?"
                        "\n(Only YouTube cookies are read.)",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.Yes,
                    )
                    if answer == QMessageBox.StandardButton.Yes:
                        self.cfg.cookies_from_browser = browser
                        try:
                            self.cfg.save()
                        except OSError:
                            pass
                        self.pipeline = Pipeline(self.cfg, self.state)
                        self._download([item.song for item in bot_failures])
                        return

            listing = "\n".join(
                f"• {item.song.title} — {item.error}" for item in failed[:10]
            )
            if len(failed) > 10:
                listing += f"\n…and {len(failed) - 10} more (see the report file)."
            QMessageBox.warning(self, "Some downloads failed", listing)

    # -- misc --------------------------------------------------------------

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.cfg, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.cfg = dialog.result_config()
            try:
                self.cfg.save()
            except OSError:
                pass
            self.pipeline = Pipeline(self.cfg, self.state)
            self.status_label.setText(f"Output: {self.cfg.output_root}")

    def _open_folder(self) -> None:
        folder = (
            artist_folder(self.cfg.output_root, self.artist.name)
            if self.artist is not None
            else self.cfg.output_root
        )
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _on_error(self, message: str) -> None:
        self._set_busy(False, "Something went wrong.")
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        QMessageBox.critical(self, "Artist Collector", message)

    def _cleanup_thread(self) -> None:
        thread = self._thread
        self._thread = None
        if thread is not None:
            thread.deleteLater()

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._busy:
            QMessageBox.information(
                self, "Still working", "Wait for the current job to finish before closing."
            )
            event.ignore()
            return
        self.state.close()
        event.accept()


def _fmt_duration(seconds: int | None) -> str:
    if not seconds:
        return "—"
    return f"{seconds // 60}:{seconds % 60:02d}"


def _runtime_missing() -> bool:
    """True when a frozen build has neither a bundled nor a downloaded runtime."""
    if not getattr(sys, "frozen", False):
        return False
    try:
        Downloader()._ytdlp_command()
    except Exception:
        return True
    return find_ffmpeg() is None


def launch() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Artist Collector")
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLESHEET)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    launch()
