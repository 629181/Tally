from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from PyQt5.QtCore import QDate, QPoint, QPointF, QRectF, QStringListModel, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
    QMenu,
)

from app.odbc_service import TallyODBCService
from app.remote_storage import RemoteDatabaseManager
from app.storage import DatabaseManager

__version__ = "0.1.31"


class NotificationBell(QToolButton):
    """Circular notification button with a red badge overlay for unread count."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._count = 0
        self.setFixedSize(40, 40)
        self.setObjectName("notificationBell")
        self.setToolTip("Notifications")
        self.setText("\U0001f514")
        self.setStyleSheet(
            """
            QToolButton#notificationBell {
                background-color: #e0e7ff;
                border: 1.5px solid #c7d2fe;
                border-radius: 20px;
                color: #1e3a8a;
                font-size: 17px;
                padding: 0px;
            }
            QToolButton#notificationBell:hover {
                background-color: #c7d2fe;
                border-color: #a5b4fc;
            }
            QToolButton#notificationBell::menu-indicator {
                image: none;
                width: 0px;
                height: 0px;
            }
            """
        )

    def set_count(self, count: int) -> None:
        self._count = max(0, count)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._count <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        label = str(self._count) if self._count <= 99 else "99+"
        badge_w = max(18, len(label) * 7 + 6)
        badge_h = 18
        # Keep badge fully inside button to avoid clipping at window edges.
        rect = QRectF(self.width() - badge_w - 2, 2, badge_w, badge_h)
        painter.setBrush(QColor("#ef4444"))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(rect, badge_h / 2, badge_h / 2)
        painter.setPen(QColor("#ffffff"))
        font = painter.font()
        font.setPixelSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignCenter, label)
        painter.end()


class NotificationCenterDialog(QDialog):
    refresh_requested = pyqtSignal()
    mark_all_read_requested = pyqtSignal()
    clear_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Notifications")
        self.resize(780, 430)

        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        title = QLabel("Notification Center")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0f172a;")
        refresh_btn = QPushButton("Refresh")
        mark_read_btn = QPushButton("Mark All Read")
        clear_btn = QPushButton("Clear")
        refresh_btn.clicked.connect(self.refresh_requested.emit)
        mark_read_btn.clicked.connect(self.mark_all_read_requested.emit)
        clear_btn.clicked.connect(self.clear_requested.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(mark_read_btn)
        header.addWidget(clear_btn)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["At", "Type", "Message"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        layout.addWidget(self.table)

    def set_items(self, rows: list[dict[str, str]]) -> None:
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for col_index, key in enumerate(("at", "type", "message")):
                self.table.setItem(row_index, col_index, QTableWidgetItem(str(row.get(key, ""))))
        self.table.resizeRowsToContents()


class UserCreateDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create User")
        self.resize(420, 260)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit()
        self.username_edit = QLineEdit()
        self.phone_edit = QLineEdit()
        self.phone_edit.setPlaceholderText("e.g. +91 9830469233")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.role_combo = QComboBox()
        self.role_combo.addItems(["user", "admin"])
        self.active_combo = QComboBox()
        self.active_combo.addItems(["Active", "Inactive"])
        self.goal_edit = QLineEdit()
        self.goal_edit.setPlaceholderText("0.00")

        form.addRow("Name", self.name_edit)
        form.addRow("Username", self.username_edit)
        form.addRow("Phone Number", self.phone_edit)
        form.addRow("Password", self.password_edit)
        form.addRow("Role", self.role_combo)
        form.addRow("Status", self.active_combo)
        form.addRow("Collection Goal", self.goal_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self) -> None:
        if not self.name_edit.text().strip() or not self.username_edit.text().strip() or not self.phone_edit.text().strip() or not self.password_edit.text().strip():
            QMessageBox.warning(self, "Missing fields", "Name, username, phone number, and password are required.")
            return
        if self.goal_edit.text().strip():
            try:
                if float(self.goal_edit.text().strip()) < 0:
                    raise ValueError()
            except ValueError:
                QMessageBox.warning(self, "Invalid goal", "Collection goal must be a valid non-negative number.")
                return
        self.accept()

    def get_payload(self) -> dict:
        return {
            "name": self.name_edit.text().strip(),
            "username": self.username_edit.text().strip(),
            "phone_number": self.phone_edit.text().strip(),
            "password": self.password_edit.text().strip(),
            "role": self.role_combo.currentText().strip(),
            "is_active": 1 if self.active_combo.currentText() == "Active" else 0,
            "collection_goal": float(self.goal_edit.text().strip() or 0),
        }


class TrendLineChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.labels: list[str] = []
        self.series_primary: list[float] = []
        self.series_secondary: list[float] = []
        self.setMinimumHeight(260)

    def set_series(self, labels: list[str], primary: list[float], secondary: list[float]) -> None:
        self.labels = labels
        self.series_primary = primary
        self.series_secondary = secondary
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))

        plot = self.rect().adjusted(36, 12, -12, -36)
        painter.setPen(QPen(QColor("#e2e8f0"), 1))
        for i in range(6):
            y = plot.top() + i * (plot.height() / 5)
            painter.drawLine(plot.left(), int(y), plot.right(), int(y))

        values = [value for value in self.series_primary + self.series_secondary if value is not None]
        max_value = max(values) if values else 0
        if max_value <= 0:
            painter.setPen(QPen(QColor("#64748b"), 1))
            painter.drawText(plot, Qt.AlignCenter, "No trend data")
            return

        self._draw_series(painter, plot, self.series_primary, QColor("#6366f1"), QColor(99, 102, 241, 45), max_value)
        self._draw_series(painter, plot, self.series_secondary, QColor("#22c55e"), QColor(34, 197, 94, 35), max_value)

        painter.setPen(QPen(QColor("#64748b"), 1))
        if self.labels:
            span = max(1, len(self.labels) - 1)
            for i, label in enumerate(self.labels):
                x = plot.left() + int(i * (plot.width() / span))
                painter.drawText(x - 18, plot.bottom() + 20, 40, 14, Qt.AlignCenter, label)

    def _draw_series(
        self,
        painter: QPainter,
        plot: QRectF,
        values: list[float],
        stroke_color: QColor,
        fill_color: QColor,
        max_value: float,
    ) -> None:
        if not values:
            return

        span = max(1, len(values) - 1)
        points: list[QPointF] = []
        for i, value in enumerate(values):
            x = plot.left() + i * (plot.width() / span)
            ratio = max(0.0, min(1.0, float(value) / max_value)) if max_value else 0.0
            y = plot.bottom() - ratio * plot.height()
            points.append(QPointF(x, y))

        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)

        area = QPainterPath(line)
        area.lineTo(points[-1].x(), plot.bottom())
        area.lineTo(points[0].x(), plot.bottom())
        area.closeSubpath()

        painter.setPen(Qt.NoPen)
        painter.setBrush(fill_color)
        painter.drawPath(area)

        painter.setPen(QPen(stroke_color, 2.2))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(line)


class DonutChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: list[tuple[str, float, str]] = []
        self.setMinimumSize(260, 260)

    def set_data(self, data: list[tuple[str, float, str]]) -> None:
        self.data = data
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))

        size = min(self.width(), self.height()) - 24
        if size <= 0:
            return

        rect = QRectF((self.width() - size) / 2, (self.height() - size) / 2, size, size)

        total = sum(max(0.0, float(item[1])) for item in self.data)
        if total <= 0:
            pen = QPen(QColor("#cbd5e1"), 20)
            painter.setPen(pen)
            painter.drawArc(rect, 0, 360 * 16)
            painter.setPen(QPen(QColor("#64748b"), 1))
            painter.drawText(self.rect(), Qt.AlignCenter, "No status data")
            return

        start_angle = 90 * 16
        for _label, value, color in self.data:
            span_angle = int((float(value) / total) * 360 * 16)
            pen = QPen(QColor(color), 20)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawArc(rect, -start_angle, -span_angle)
            start_angle += span_angle

        painter.setPen(QPen(QColor("#0f172a"), 1))
        painter.drawText(self.rect().adjusted(0, 0, 0, -6), Qt.AlignCenter, "Followups")


class AssignUserPartiesDialog(QDialog):
    """Two-pane dialog: left = company list, right = party checkboxes for that company."""

    def __init__(
        self,
        user_name: str,
        db,
        odbc,
        current_assignments: list[tuple[str, str]],
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Assign Parties — {user_name}")
        self.setModal(True)
        self.resize(760, 540)
        self._db = db
        self._odbc = odbc
        # Track selected entries by company+party key so same-named parties stay independent across companies.
        self._selected: dict[str, tuple[str, str]] = {}
        # Legacy saved data contains only party names (no company). Seed these only once.
        self._initial_selected_names_remaining: set[str] = set()
        for company_name, party_name in current_assignments:
            clean_company = str(company_name or "").strip()
            clean_party = str(party_name or "").strip()
            if not clean_party:
                continue
            if clean_company:
                key = self._selection_key(clean_company, clean_party)
                self._selected[key] = (clean_company, clean_party)
            else:
                self._initial_selected_names_remaining.add(clean_party.casefold())
        # parties per company cache: company_name -> list[str]
        self._company_parties: dict[str, list[str]] = {}
        self._current_company: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        info = QLabel(f"Select the parties that <b>{user_name}</b> is allowed to follow up.")
        info.setWordWrap(True)
        root.addWidget(info)

        splitter = QSplitter(Qt.Horizontal)

        # ── Left pane: company list ──────────────────────────────────────────
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(4)
        left_layout.addWidget(QLabel("<b>Companies</b>"))
        self.company_list = QListWidget()
        self.company_list.setAlternatingRowColors(True)
        self.company_list.setMinimumWidth(180)
        left_layout.addWidget(self.company_list, 1)
        splitter.addWidget(left_widget)

        # ── Right pane: party checkboxes ─────────────────────────────────────
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.setSpacing(4)

        party_header_row = QHBoxLayout()
        party_header_row.addWidget(QLabel("<b>Parties</b>"))
        party_header_row.addStretch(1)
        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.setFixedWidth(90)
        self.select_all_btn.clicked.connect(self._select_all)
        self.clear_all_btn = QPushButton("Clear All")
        self.clear_all_btn.setFixedWidth(90)
        self.clear_all_btn.clicked.connect(self._clear_all)
        party_header_row.addWidget(self.select_all_btn)
        party_header_row.addWidget(self.clear_all_btn)
        right_layout.addLayout(party_header_row)

        self.party_search = QLineEdit()
        self.party_search.setPlaceholderText("Search parties...")
        self.party_search.textChanged.connect(self._filter_party_list)
        right_layout.addWidget(self.party_search)

        self.count_label = QLabel("Select a company to view parties")
        right_layout.addWidget(self.count_label)

        self.party_list = QListWidget()
        self.party_list.setAlternatingRowColors(True)
        right_layout.addWidget(self.party_list, 1)
        splitter.addWidget(right_widget)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        root.addWidget(splitter, 1)

        self.total_label = QLabel("0 parties assigned across all companies")
        self.total_label.setStyleSheet("font-weight: 600; color: #1e40af;")
        root.addWidget(self.total_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        # Wire company selection
        self.company_list.currentItemChanged.connect(self._on_company_selected)

        self._load_companies()
        self._update_total_label()

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _load_companies(self) -> None:
        companies = self._db.get_companies()
        for company in companies:
            name = str(company.get("name", "") or "").strip()
            if name:
                self.company_list.addItem(name)
        if self.company_list.count():
            self.company_list.setCurrentRow(0)

    @staticmethod
    def _selection_key(company_name: str, party_name: str) -> str:
        return f"{company_name.strip().casefold()}::{party_name.strip().casefold()}"

    def _on_company_selected(self, current, _previous) -> None:
        if not current:
            return
        # Save checked state for the previously viewed company
        self._flush_checked_state()

        company_name = current.text().strip()
        self._current_company = company_name
        self.party_search.clear()
        self._load_party_list(company_name)

    def _load_party_list(self, company_name: str) -> None:
        if company_name not in self._company_parties:
            self.count_label.setText("Loading parties from TallyPrime...")
            QApplication.processEvents()
            self._company_parties[company_name] = self._fetch_parties_for_company(company_name)

        parties = self._company_parties[company_name]
        self._seed_initial_selection(company_name, parties)
        self._populate_party_list(parties)

    def _seed_initial_selection(self, company_name: str, parties: list[str]) -> None:
        """Map legacy name-only selections into company-scoped keys one time."""
        if not self._initial_selected_names_remaining:
            return

        consumed: set[str] = set()
        for party in parties:
            key_name = party.strip().casefold()
            if key_name not in self._initial_selected_names_remaining:
                continue
            selection_key = self._selection_key(company_name, party)
            self._selected[selection_key] = (company_name, party)
            consumed.add(key_name)

        if consumed:
            self._initial_selected_names_remaining.difference_update(consumed)

    def _fetch_parties_for_company(self, company_name: str) -> list[str]:
        company = self._db.get_company(company_name) or {}
        connection_string = str(company.get("connection_string", "") or "").strip() or None
        custom_query = str(company.get("custom_query", "") or "").strip() or None

        rows, _msg = self._odbc.fetch_outstandings(
            company_name,
            connection_string=connection_string,
            custom_query=custom_query,
            demo_fallback=False,
        )
        if not rows:
            rows = self._db.get_dashboard_rows(company_name=company_name, outstanding_type="All Outstandings")

        seen: set[str] = set()
        result: list[str] = []
        for r in rows:
            name = str(r.get("party_name", "") or "").strip()
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                result.append(name)
        result.sort(key=str.casefold)
        return result

    def _populate_party_list(self, parties: list[str]) -> None:
        self.party_list.clear()
        query = self.party_search.text().strip().casefold()
        company_name = self._current_company
        for party in parties:
            if query and query not in party.casefold():
                continue
            item = QListWidgetItem(party)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            key = self._selection_key(company_name, party)
            is_checked = key in self._selected
            item.setCheckState(Qt.Checked if is_checked else Qt.Unchecked)
            self.party_list.addItem(item)
        self._update_count_label()

    def _filter_party_list(self, _text: str) -> None:
        if self._current_company:
            self._flush_checked_state()
            self._populate_party_list(self._company_parties.get(self._current_company, []))

    def _flush_checked_state(self) -> None:
        """Persist currently visible checkbox states into self._selected."""
        company_name = self._current_company
        for i in range(self.party_list.count()):
            item = self.party_list.item(i)
            if not item:
                continue
            name = item.text().strip()
            key = self._selection_key(company_name, name)
            if item.checkState() == Qt.Checked:
                self._selected[key] = (company_name, name)
            else:
                self._selected.pop(key, None)
        self._update_total_label()

    def _select_all(self) -> None:
        for i in range(self.party_list.count()):
            item = self.party_list.item(i)
            if item:
                item.setCheckState(Qt.Checked)
        self._flush_checked_state()

    def _clear_all(self) -> None:
        for i in range(self.party_list.count()):
            item = self.party_list.item(i)
            if item:
                item.setCheckState(Qt.Unchecked)
        self._flush_checked_state()

    def _update_count_label(self) -> None:
        total_in_company = self.party_list.count()
        checked = sum(
            1 for i in range(total_in_company)
            if self.party_list.item(i) and self.party_list.item(i).checkState() == Qt.Checked
        )
        self.count_label.setText(f"{checked} of {total_in_company} shown")
        self._update_total_label()

    def _update_total_label(self) -> None:
        n = len(self._selected)
        self.total_label.setText(
            f"{n} {'party' if n == 1 else 'parties'} assigned across all companies"
        )

    def get_selected_parties(self) -> list[dict[str, str]]:
        # Flush current view before returning
        self._flush_checked_state()
        selected: list[dict[str, str]] = []
        for company, party in sorted(
            self._selected.values(),
            key=lambda item: (str(item[0]).casefold(), str(item[1]).casefold()),
        ):
            selected.append({"company_name": str(company), "party_name": str(party)})
        return selected


class HideBillsDialog(QDialog):
    """Three-pane dialog: left = company list, middle = party list, right = invoice/bill checkboxes.
    Admin checks ONLY the bills they want to HIDE. By default, all bills are visible."""

    def __init__(
        self,
        user_name: str,
        db,
        odbc,
        current_hidden: list[dict[str, Any]],
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Hide Bills — {user_name}")
        self.setModal(True)
        self.resize(1020, 600)
        self._db = db
        self._odbc = odbc
        
        # Track bills to hide by company+party+invoice key
        self._hidden_bills: dict[str, dict[str, str]] = {}
        for restriction in current_hidden:
            company_name = str(restriction.get("company_name", "")).strip()
            party_name = str(restriction.get("party_name", "")).strip()
            invoice_number = str(restriction.get("invoice_number", "")).strip()
            invoice_date = str(restriction.get("invoice_date", "")).strip()
            if all([company_name, party_name, invoice_number, invoice_date]):
                key = self._bill_key(company_name, party_name, invoice_number, invoice_date)
                self._hidden_bills[key] = {
                    "company_name": company_name,
                    "party_name": party_name,
                    "invoice_number": invoice_number,
                    "invoice_date": invoice_date,
                }
        
        self._company_parties: dict[str, list[str]] = {}
        self._party_bills: dict[str, list[dict[str, str]]] = {}
        self._current_company: str = ""
        self._current_party: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        info = QLabel(
            f"<b>{user_name}</b> can see all bills of assigned parties by default.<br>"
            "Check only the bills you want to <b>hide</b> from this user. "
            "Unchecked bills will be visible."
        )
        info.setWordWrap(True)
        root.addWidget(info)

        splitter = QSplitter(Qt.Horizontal)

        # ── Left pane: company list ──────────────────────────────────────────
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(4)
        left_layout.addWidget(QLabel("<b>Companies</b>"))
        self.company_list = QListWidget()
        self.company_list.setAlternatingRowColors(True)
        self.company_list.setMinimumWidth(140)
        left_layout.addWidget(self.company_list, 1)
        splitter.addWidget(left_widget)

        # ── Middle pane: party list ──────────────────────────────────────────
        middle_widget = QWidget()
        middle_layout = QVBoxLayout(middle_widget)
        middle_layout.setContentsMargins(4, 0, 4, 0)
        middle_layout.setSpacing(4)
        middle_layout.addWidget(QLabel("<b>Parties</b>"))
        self.party_list = QListWidget()
        self.party_list.setAlternatingRowColors(True)
        self.party_list.setMinimumWidth(140)
        middle_layout.addWidget(self.party_list, 1)
        splitter.addWidget(middle_widget)

        # ── Right pane: bill/invoice checkboxes ──────────────────────────────
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.setSpacing(4)

        right_layout.addWidget(QLabel("<b>Bills to Hide</b>"))

        self.bill_search = QLineEdit()
        self.bill_search.setPlaceholderText("Search invoices...")
        self.bill_search.textChanged.connect(self._filter_bill_list)
        right_layout.addWidget(self.bill_search)

        self.bill_count_label = QLabel("Select a party to view bills")
        right_layout.addWidget(self.bill_count_label)

        self.bill_list = QListWidget()
        self.bill_list.setAlternatingRowColors(True)
        right_layout.addWidget(self.bill_list, 1)
        splitter.addWidget(right_widget)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 5)
        root.addWidget(splitter, 1)

        self.total_hidden_label = QLabel("0 bills to hide")
        self.total_hidden_label.setStyleSheet("font-weight: 600; color: #ef4444;")
        root.addWidget(self.total_hidden_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        # Wire selections
        self.company_list.currentItemChanged.connect(self._on_company_selected)
        self.party_list.currentItemChanged.connect(self._on_party_selected)

        self._load_companies()
        self._update_total_hidden_label()

    @staticmethod
    def _bill_key(company_name: str, party_name: str, invoice_number: str, invoice_date: str) -> str:
        return (
            f"{company_name.strip().casefold()}::"
            f"{party_name.strip().casefold()}::"
            f"{invoice_number.strip().casefold()}::"
            f"{invoice_date.strip().casefold()}"
        )

    def _load_companies(self) -> None:
        companies = self._db.get_companies()
        for company in companies:
            name = str(company.get("name", "") or "").strip()
            if name:
                self.company_list.addItem(name)
        if self.company_list.count():
            self.company_list.setCurrentRow(0)

    def _on_company_selected(self, current, _previous) -> None:
        if not current:
            return
        company_name = current.text().strip()
        self._current_company = company_name
        self.bill_search.clear() if hasattr(self, 'bill_search') else None
        self._load_party_list(company_name)

    def _load_party_list(self, company_name: str) -> None:
        if company_name not in self._company_parties:
            self._company_parties[company_name] = self._fetch_parties_for_company(company_name)
        
        parties = self._company_parties[company_name]
        self.party_list.clear()
        for party in parties:
            self.party_list.addItem(party)
        
        if self.party_list.count():
            self.party_list.setCurrentRow(0)

    def _fetch_parties_for_company(self, company_name: str) -> list[str]:
        company = self._db.get_company(company_name) or {}
        connection_string = str(company.get("connection_string", "") or "").strip() or None
        custom_query = str(company.get("custom_query", "") or "").strip() or None

        rows, _msg = self._odbc.fetch_outstandings(
            company_name,
            connection_string=connection_string,
            custom_query=custom_query,
            demo_fallback=False,
        )
        if not rows:
            rows = self._db.get_dashboard_rows(company_name=company_name, outstanding_type="All Outstandings")

        seen: set[str] = set()
        result: list[str] = []
        for r in rows:
            name = str(r.get("party_name", "") or "").strip()
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                result.append(name)
        result.sort(key=str.casefold)
        return result

    def _on_party_selected(self, current, _previous) -> None:
        if not current:
            return
        party_name = current.text().strip()
        self._current_party = party_name
        self.bill_search.clear()
        self._load_bill_list(party_name)

    def _load_bill_list(self, party_name: str) -> None:
        company_name = self._current_company
        if not company_name or not party_name:
            self.bill_count_label.setText("Select company and party to view bills")
            self.bill_list.clear()
            return
        
        cache_key = f"{company_name}::{party_name}"
        if cache_key not in self._party_bills:
            self._party_bills[cache_key] = self._fetch_bills_for_party(company_name, party_name)
        
        bills = self._party_bills[cache_key]
        self._populate_bill_list(bills)

    def _fetch_bills_for_party(self, company_name: str, party_name: str) -> list[dict[str, str]]:
        rows = self._db.get_dashboard_rows(company_name=company_name, outstanding_type="All Outstandings")
        bills: list[dict[str, str]] = []
        seen: set[str] = set()
        
        for r in rows:
            if str(r.get("party_name", "")).strip().casefold() != party_name.casefold():
                continue
            
            invoice_number = str(r.get("invoice_number", "")).strip()
            invoice_date = str(r.get("invoice_date", "")).strip()
            
            if not invoice_number or not invoice_date:
                continue
            
            key = f"{invoice_number.casefold()}::{invoice_date.casefold()}"
            if key in seen:
                continue
            seen.add(key)
            
            bills.append({
                "company_name": company_name,
                "party_name": party_name,
                "invoice_number": invoice_number,
                "invoice_date": invoice_date,
                "pending_amount": str(r.get("pending_amount", 0)),
                "overdue_amount": str(r.get("overdue_amount", 0)),
            })
        
        return bills

    def _populate_bill_list(self, bills: list[dict[str, str]]) -> None:
        self.bill_list.clear()
        query = self.bill_search.text().strip().casefold()
        
        for bill in bills:
            if query and query not in bill["invoice_number"].casefold():
                continue
            
            invoice_number = bill["invoice_number"]
            invoice_date = bill["invoice_date"]
            pending = bill.get("pending_amount", "0")
            overdue = bill.get("overdue_amount", "0")
            
            label = f"{invoice_number} ({invoice_date}) - Pending: {pending}, Overdue: {overdue}"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            
            key = self._bill_key(
                self._current_company,
                self._current_party,
                invoice_number,
                invoice_date
            )
            is_hidden = key in self._hidden_bills
            item.setCheckState(Qt.Checked if is_hidden else Qt.Unchecked)
            item.setData(Qt.UserRole, bill)
            
            self.bill_list.addItem(item)
            
            # Wire itemChanged to update total count
            self.bill_list.itemChanged.connect(self._update_total_hidden_label)

    def _filter_bill_list(self) -> None:
        query = self.bill_search.text().strip().casefold()
        for i in range(self.bill_list.count()):
            item = self.bill_list.item(i)
            should_show = not query or query in item.text().casefold()
            self.bill_list.setItemHidden(i, not should_show)

    def _update_total_hidden_label(self) -> None:
        count = 0
        for i in range(self.bill_list.count()):
            item = self.bill_list.item(i)
            if item and item.checkState() == Qt.Checked:
                count += 1
        self.total_hidden_label.setText(f"{count} {'bill' if count == 1 else 'bills'} to hide")

    def get_hidden_bills(self) -> list[dict[str, str]]:
        """Return only the bills that are checked (marked to hide)."""
        hidden: list[dict[str, str]] = []
        for i in range(self.bill_list.count()):
            item = self.bill_list.item(i)
            if item and item.checkState() == Qt.Checked:
                bill = item.data(Qt.UserRole)
                if bill:
                    hidden.append(bill)
        return hidden



class AdminWindow(QMainWindow):

    def __init__(self, db: DatabaseManager, admin_user: dict):
        super().__init__()
        self.db = db
        self.admin_user = dict(admin_user)
        self.odbc = TallyODBCService()
        self._user_party_suggestions: list[str] = []
        self.followup_rows_cache: list[dict] = []
        self.audit_table: QTableWidget | None = None
        self._mailing_accounts_cache: list[dict] = []
        self._update_notifications: list[str] = []
        self._notification_rows: list[dict[str, str]] = []
        self.notification_dialog: NotificationCenterDialog | None = None
        self._user_refresh_timer = QTimer(self)
        self._user_refresh_timer.setSingleShot(True)
        self._user_refresh_timer.timeout.connect(self.refresh_users)

        self.setWindowTitle(f"OS Follow-up Admin Control Center v{__version__}")
        self.resize(1540, 960)

        self._build_ui()
        self._setup_timer()
        self.refresh_all()
        self._refresh_notifications()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._build_sidebar(root)
        self._build_content_area(root)
        self._build_pages()
        self.switch_page("Overview")

        self.statusBar().showMessage("Admin console ready")

    def _build_sidebar(self, root: QHBoxLayout) -> None:
        sidebar = QFrame()
        sidebar.setObjectName("SideBar")
        sidebar.setFixedWidth(245)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 18, 16, 18)
        side_layout.setSpacing(10)

        logo = QLabel("OS Follow-up")
        logo.setObjectName("SidebarLogo")
        logo.setStyleSheet("background: transparent; border: none;")
        logo_sub = QLabel("Admin Workspace")
        logo_sub.setObjectName("SidebarSubTitle")
        logo_sub.setStyleSheet("background: transparent; border: none;")

        side_layout.addWidget(logo)
        side_layout.addWidget(logo_sub)
        side_layout.addSpacing(8)

        self.nav_buttons: dict[str, QPushButton] = {}
        for name in ["Overview", "User Control", "Mailings", "Followups", "Collections", "Tasks"]:
            button = QPushButton(name)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked, page=name: self.switch_page(page))
            self.nav_buttons[name] = button
            side_layout.addWidget(button)

        side_layout.addStretch(1)

        user_meta = QLabel(f"{self.admin_user.get('name', '')}\n@{self.admin_user.get('username', '')}")
        user_meta.setObjectName("SidebarUser")
        side_layout.addWidget(user_meta)

        root.addWidget(sidebar)

    def _build_content_area(self, root: QHBoxLayout) -> None:
        content = QFrame()
        content.setObjectName("ContentPanel")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(20, 18, 20, 12)
        content_layout.setSpacing(12)

        top = QHBoxLayout()
        self.page_title = QLabel("Dashboard Overview")
        self.page_title.setObjectName("PageTitle")

        self.global_search = QLineEdit()
        self.global_search.setPlaceholderText("Search parties, users, tasks...")
        self.global_search.setMinimumWidth(300)

        self.period_filter = QComboBox()
        self.period_filter.addItems(["Last 7 days", "Last 30 days", "This month"])

        self.notification_btn = NotificationBell()
        self.notification_btn.clicked.connect(self._open_notifications_dialog)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_all)

        top.addWidget(self.page_title)
        top.addStretch(1)
        top.addWidget(self.global_search)
        top.addWidget(self.period_filter)
        top.addWidget(self.notification_btn)
        top.addWidget(refresh_btn)
        content_layout.addLayout(top)

        self.page_stack = QStackedWidget()
        content_layout.addWidget(self.page_stack, 1)

        root.addWidget(content, 1)

    def _build_pages(self) -> None:
        self.page_map: dict[str, int] = {}
        self.page_map["Overview"] = self.page_stack.addWidget(self._build_overview_page())
        self.page_map["User Control"] = self.page_stack.addWidget(self._build_users_page())
        self.page_map["Mailings"] = self.page_stack.addWidget(self._build_mailings_page())
        self.page_map["Followups"] = self.page_stack.addWidget(self._build_followups_page())
        self.page_map["Collections"] = self.page_stack.addWidget(self._build_collections_page())
        self.page_map["Tasks"] = self.page_stack.addWidget(self._build_tasks_page())

    def switch_page(self, page: str) -> None:
        if page not in self.page_map:
            return
        self.page_stack.setCurrentIndex(self.page_map[page])
        for name, button in self.nav_buttons.items():
            active = name == page
            button.setChecked(active)
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)
        self.page_title.setText("Dashboard Overview" if page == "Overview" else page)

    def _setup_timer(self) -> None:
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.refresh_overview)
        self.auto_timer.start(45000)

        self.notifications_timer = QTimer(self)
        self.notifications_timer.timeout.connect(self._refresh_notifications)
        self.notifications_timer.start(30000)

    def notify_update_event(self, message: str) -> None:
        text = str(message or "").strip()
        if not text:
            return
        stamp = datetime.now().strftime("%d-%m-%Y %I:%M %p")
        self._update_notifications.insert(0, f"Update: {text} ({stamp})")
        self._update_notifications = self._update_notifications[:20]
        self._refresh_notifications()

    def _refresh_notifications(self) -> None:
        notifications: list[dict[str, str]] = []
        now_text = datetime.now().strftime("%d-%m-%Y %I:%M %p")
        unread_count = 0
        assigned = self.db.get_user_assignments(
            name=str(self.admin_user.get("name", "") or "").strip(),
            username=str(self.admin_user.get("username", "") or "").strip(),
            limit=25,
        )
        for task in assigned:
            title = str(task.get("title", "") or "").strip() or "Untitled task"
            creator = str(task.get("created_by", "") or "").strip() or "system"
            company = str(task.get("company_name", "") or "").strip()
            party = str(task.get("party_name", "") or "").strip()
            due = str(task.get("due_date", "") or "").strip()
            line = f"Assigned: {title} | by {creator}"
            if company:
                line += f" | {company}"
            if party:
                line += f" | {party}"
            if due:
                line += f" | due {due}"
            notifications.append({"at": now_text, "type": "Assignment", "message": line})

        updates = self.db.get_task_notifications(
            name=str(self.admin_user.get("name", "") or "").strip(),
            username=str(self.admin_user.get("username", "") or "").strip(),
            limit=30,
        )
        for item in updates:
            stamp = str(item.get("created_at", "") or "").strip()
            if int(item.get("is_read", 0) or 0) == 0:
                unread_count += 1
            notifications.append(
                {
                    "at": stamp if stamp else now_text,
                    "type": "Task Update",
                    "message": str(item.get("message", "") or ""),
                }
            )

        for message in self._update_notifications:
            notifications.append({"at": now_text, "type": "System", "message": message})

        self._notification_rows = notifications[:40]
        self.notification_btn.set_count(unread_count if unread_count > 0 else len(self._notification_rows))
        if self.notification_dialog is not None and self.notification_dialog.isVisible():
            self.notification_dialog.set_items(self._notification_rows)

    def _open_notifications_dialog(self) -> None:
        if self.notification_dialog is None:
            self.notification_dialog = NotificationCenterDialog(self)
            self.notification_dialog.refresh_requested.connect(self._refresh_notifications)
            self.notification_dialog.mark_all_read_requested.connect(self._mark_all_notifications_read)
            self.notification_dialog.clear_requested.connect(self._clear_notifications)
        self._refresh_notifications()
        self.notification_dialog.set_items(self._notification_rows)
        self.notification_dialog.show()
        self.notification_dialog.raise_()
        self.notification_dialog.activateWindow()

    def _mark_all_notifications_read(self) -> None:
        updated = self.db.mark_task_notifications_read(
            name=str(self.admin_user.get("name", "") or "").strip(),
            username=str(self.admin_user.get("username", "") or "").strip(),
        )
        self._refresh_notifications()
        self.statusBar().showMessage(f"Marked {updated} notifications as read")

    def _clear_notifications(self) -> None:
        deleted = self.db.clear_task_notifications(
            name=str(self.admin_user.get("name", "") or "").strip(),
            username=str(self.admin_user.get("username", "") or "").strip(),
        )
        self._refresh_notifications()
        self.statusBar().showMessage(f"Cleared {deleted} notifications")

    @staticmethod
    def _to_local_time_text(value: str | None) -> str:
        text = str(value or "").strip()
        if not text:
            return ""

        patterns = [
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S.%f",
        ]
        for pattern in patterns:
            try:
                parsed = datetime.strptime(text, pattern)
                local_dt = parsed.replace(tzinfo=timezone.utc).astimezone()
                return local_dt.strftime("%d-%m-%Y %I:%M %p")
            except ValueError:
                continue
        return text

    def _build_overview_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        cards = QGridLayout()
        cards.setHorizontalSpacing(12)
        cards.setVerticalSpacing(12)
        self.metric_cards: dict[str, dict] = {}

        self.metric_cards["collection_month"] = self._create_metric_card("Monthly Collection", "Rs. 0.00", "#3b82f6")
        self.metric_cards["users_active"] = self._create_metric_card("Active Users", "0", "#10b981")
        self.metric_cards["open_followups"] = self._create_metric_card("Open Followups", "0", "#8b5cf6")
        self.metric_cards["due_today"] = self._create_metric_card("Due Today", "0", "#f59e0b")
        self.metric_cards["goal_progress"] = self._create_metric_card("Goal Progress", "0%", "#0ea5e9")

        order = ["collection_month", "users_active", "open_followups", "due_today", "goal_progress"]
        for idx, key in enumerate(order):
            row = idx // 4
            col = idx % 4
            cards.addWidget(self.metric_cards[key]["frame"], row, col)
        layout.addLayout(cards)

        charts = QHBoxLayout()
        charts.setSpacing(12)

        trend_box = QGroupBox("Collection Trend")
        trend_layout = QVBoxLayout(trend_box)
        trend_label = QLabel("Monthly trend and rolling average from collections")
        trend_label.setObjectName("MutedText")
        self.trend_chart = TrendLineChart()
        trend_layout.addWidget(trend_label)
        trend_layout.addWidget(self.trend_chart)
        charts.addWidget(trend_box, 2)

        donut_box = QGroupBox("Followup Status Split")
        donut_layout = QVBoxLayout(donut_box)
        donut_label = QLabel("Distribution by status")
        donut_label.setObjectName("MutedText")
        self.status_donut = DonutChartWidget()
        self.status_legend_container = QWidget()
        self.status_legend_layout = QVBoxLayout(self.status_legend_container)
        self.status_legend_layout.setContentsMargins(0, 0, 0, 0)
        self.status_legend_layout.setSpacing(6)
        donut_layout.addWidget(donut_label)
        donut_layout.addWidget(self.status_donut)
        donut_layout.addWidget(self.status_legend_container)
        charts.addWidget(donut_box, 1)

        layout.addLayout(charts)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        performers_box = QGroupBox("Top Performers")
        performers_layout = QVBoxLayout(performers_box)
        self.performers_table = QTableWidget(0, 3)
        self.performers_table.setHorizontalHeaderLabels(["User", "Role", "Collection"])
        self.performers_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.performers_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.performers_table.verticalHeader().setVisible(False)
        self.performers_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        performers_layout.addWidget(self.performers_table)
        bottom.addWidget(performers_box, 1)

        activity_box = QGroupBox("Recent Activity")
        activity_layout = QVBoxLayout(activity_box)
        self.recent_activity_table = QTableWidget(0, 3)
        self.recent_activity_table.setHorizontalHeaderLabels(["At", "Action", "Actor"])
        self.recent_activity_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.recent_activity_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.recent_activity_table.verticalHeader().setVisible(False)
        self.recent_activity_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        activity_layout.addWidget(self.recent_activity_table)
        bottom.addWidget(activity_box, 1)

        layout.addLayout(bottom)
        return page

    def _create_metric_card(self, title: str, value: str, accent: str) -> dict:
        frame = QFrame()
        frame.setObjectName("MetricCard")
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        frame.setMinimumHeight(108)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(5)

        title_label = QLabel(title)
        title_label.setObjectName("MetricTitle")

        value_label = QLabel(value)
        value_label.setObjectName("MetricValue")

        delta_label = QLabel("0%")
        delta_label.setObjectName("MetricDelta")
        delta_label.setStyleSheet(f"color: {accent};")

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        bar.setStyleSheet(
            "QProgressBar {border: none; border-radius: 3px; background: #e2e8f0;}"
            f"QProgressBar::chunk {{background: {accent}; border-radius: 3px;}}"
        )

        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(delta_label)
        layout.addWidget(bar)

        return {"frame": frame, "value": value_label, "delta": delta_label, "bar": bar}

    def _build_users_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        top = QHBoxLayout()
        self.user_search = QLineEdit()
        self.user_search.setPlaceholderText("Search user by name or username")
        self.user_search.textChanged.connect(self._schedule_user_refresh)

        create_btn = QPushButton("Create User")
        create_btn.clicked.connect(self.create_user)
        activate_btn = QPushButton("Toggle Active")
        activate_btn.clicked.connect(self.toggle_user_active)
        role_btn = QPushButton("Toggle Role")
        role_btn.clicked.connect(self.toggle_user_role)
        reset_btn = QPushButton("Reset Password")
        reset_btn.clicked.connect(self.reset_user_password)
        goal_btn = QPushButton("Set Goal")
        goal_btn.clicked.connect(self.set_user_goal)
        phone_btn = QPushButton("Set Phone")
        phone_btn.clicked.connect(self.set_user_phone)
        parties_btn = QPushButton("Assign Parties")
        parties_btn.clicked.connect(self.assign_user_parties)
        bills_btn = QPushButton("Hide Bills")
        bills_btn.clicked.connect(self.assign_user_bills)
        delete_btn = QPushButton("Delete User")
        delete_btn.clicked.connect(self.delete_user)

        top.addWidget(self.user_search, 1)
        top.addWidget(create_btn)
        top.addWidget(activate_btn)
        top.addWidget(role_btn)
        top.addWidget(reset_btn)
        top.addWidget(goal_btn)
        top.addWidget(phone_btn)
        top.addWidget(parties_btn)
        top.addWidget(bills_btn)
        top.addWidget(delete_btn)
        layout.addLayout(top)

        self.users_table = QTableWidget(0, 11)
        self.users_table.setHorizontalHeaderLabels(
            [
                "Name",
                "Username",
            "Phone",
                "Role",
                "Active",
                "Total Collection",
                "Goal",
                "Delta",
                "Assigned Parties",
                "Created",
                "Last Login",
            ]
        )
        self.users_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.users_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.users_table.verticalHeader().setVisible(False)
        self.users_table.horizontalHeader().setStretchLastSection(True)
        self.users_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.users_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self.users_table)
        return page

    def _is_remote_db(self) -> bool:
        return isinstance(self.db, RemoteDatabaseManager)

    def _schedule_user_refresh(self) -> None:
        self._user_refresh_timer.start(250)

    @staticmethod
    def _count_assigned_parties(raw_value: Any) -> int:
        entries = raw_value if isinstance(raw_value, list) else []
        if not entries and isinstance(raw_value, str):
            try:
                parsed = json.loads(raw_value)
            except Exception:
                parsed = []
            entries = parsed if isinstance(parsed, list) else []
        seen: set[str] = set()
        count = 0
        for item in entries:
            if isinstance(item, dict):
                company_name = str(item.get("company_name", "") or "").strip()
                party_name = str(item.get("party_name", "") or "").strip()
            else:
                company_name = ""
                party_name = str(item or "").strip()
            if not party_name:
                continue
            key = f"{company_name.casefold()}::{party_name.casefold()}"
            if key in seen:
                continue
            seen.add(key)
            count += 1
        return count

    def _get_user_parties_label_from_row(self, row: dict[str, Any]) -> str:
        count = self._count_assigned_parties(row.get("assigned_parties", []))
        return "All" if count <= 0 else f"{count} assigned"

    def _run_admin_action(self, title: str, callback) -> bool:
        try:
            callback()
            return True
        except ValueError as exc:
            QMessageBox.warning(self, title, str(exc))
        except Exception as exc:
            QMessageBox.warning(self, title, str(exc) or "An unexpected error occurred.")
        return False

    def _build_followups_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        filter_row = QHBoxLayout()
        self.followup_company_filter = QComboBox()
        self.followup_user_filter = QComboBox()
        self.followup_status_filter = QComboBox()
        self.followup_type_filter = QComboBox()
        self.followup_timeline_filter = QComboBox()
        self.followup_search = QLineEdit()

        self.followup_company_filter.addItem("All Companies")
        self.followup_user_filter.addItem("All Users")
        self.followup_status_filter.addItems(["All", "Pending", "Done", "Promise to Pay", "No Response", "Escalated"])
        self.followup_type_filter.addItems(["All Outstandings", "Receivables", "Payables"])
        self.followup_timeline_filter.addItems(["All Dates", "Today Followups"])
        self.followup_search.setPlaceholderText("Search party, invoice, mobile, remarks")

        for widget in (
            self.followup_company_filter,
            self.followup_user_filter,
            self.followup_status_filter,
            self.followup_type_filter,
            self.followup_timeline_filter,
        ):
            widget.currentIndexChanged.connect(self.refresh_followups)
        self.followup_search.textChanged.connect(self.refresh_followups)

        export_btn = QPushButton("Export Followups CSV")
        export_btn.clicked.connect(self.export_followups_csv)

        filter_row.addWidget(self.followup_company_filter)
        filter_row.addWidget(self.followup_user_filter)
        filter_row.addWidget(self.followup_status_filter)
        filter_row.addWidget(self.followup_type_filter)
        filter_row.addWidget(self.followup_timeline_filter)
        filter_row.addWidget(self.followup_search, 1)
        filter_row.addWidget(export_btn)
        layout.addLayout(filter_row)

        self.followups_table = QTableWidget(0, 11)
        self.followups_table.setHorizontalHeaderLabels(
            [
                "Party",
                "Assigned To",
                "Overdue Days",
                "Invoice",
                "Pending",
                "Overdue",
                "Due Date",
                "Next Followup",
                "Remarks",
                "Status",
                "Updated",
            ]
        )
        self.followups_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.followups_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.followups_table.verticalHeader().setVisible(False)
        self.followups_table.horizontalHeader().setStretchLastSection(True)
        self.followups_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.followups_table.horizontalHeader().setSectionResizeMode(8, QHeaderView.Stretch)
        self.followups_table.cellClicked.connect(self._open_followup_summary_on_click)
        self.followups_table.cellDoubleClicked.connect(self._open_followup_summary_from_row)
        layout.addWidget(self.followups_table)
        return page

    def _build_mailings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        form_box = QGroupBox("Mail Account Setup")
        form = QGridLayout(form_box)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)

        self.mailing_id_label = QLabel("New")
        self.mailing_name_edit = QLineEdit()
        self.mailing_from_edit = QLineEdit()
        self.mailing_host_edit = QLineEdit()
        self.mailing_port_edit = QLineEdit("587")
        self.mailing_user_edit = QLineEdit()
        self.mailing_password_edit = QLineEdit()
        self.mailing_password_edit.setEchoMode(QLineEdit.Password)
        self.mailing_active_combo = QComboBox()
        self.mailing_active_combo.addItems(["Active", "Inactive"])
        self.mailing_default_cc_edit = QLineEdit()
        self.mailing_default_cc_edit.setPlaceholderText("Comma-separated default CC addresses")
        self.mailing_default_bcc_edit = QLineEdit()
        self.mailing_default_bcc_edit.setPlaceholderText("Comma-separated default BCC addresses")

        form.addWidget(QLabel("Account ID"), 0, 0)
        form.addWidget(self.mailing_id_label, 0, 1)
        form.addWidget(QLabel("Account Name"), 0, 2)
        form.addWidget(self.mailing_name_edit, 0, 3)

        form.addWidget(QLabel("From Email"), 1, 0)
        form.addWidget(self.mailing_from_edit, 1, 1)
        form.addWidget(QLabel("SMTP Host"), 1, 2)
        form.addWidget(self.mailing_host_edit, 1, 3)

        form.addWidget(QLabel("SMTP Port"), 2, 0)
        form.addWidget(self.mailing_port_edit, 2, 1)
        form.addWidget(QLabel("SMTP User"), 2, 2)
        form.addWidget(self.mailing_user_edit, 2, 3)

        form.addWidget(QLabel("SMTP Password"), 3, 0)
        form.addWidget(self.mailing_password_edit, 3, 1)
        form.addWidget(QLabel("Status"), 3, 2)
        form.addWidget(self.mailing_active_combo, 3, 3)

        form.addWidget(QLabel("Default CC"), 4, 0)
        form.addWidget(self.mailing_default_cc_edit, 4, 1, 1, 3)

        form.addWidget(QLabel("Default BCC"), 5, 0)
        form.addWidget(self.mailing_default_bcc_edit, 5, 1, 1, 3)

        save_btn = QPushButton("Save Mail Account")
        save_btn.clicked.connect(self.save_mailing_account)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.clear_mailing_form)
        delete_btn = QPushButton("Delete")
        delete_btn.clicked.connect(self.delete_mailing_account)

        action_row = QHBoxLayout()
        action_row.addWidget(save_btn)
        action_row.addWidget(clear_btn)
        action_row.addWidget(delete_btn)
        action_row.addStretch(1)
        form.addLayout(action_row, 6, 0, 1, 4)

        layout.addWidget(form_box)

        self.mailing_accounts_table = QTableWidget(0, 6)
        self.mailing_accounts_table.setHorizontalHeaderLabels(
            ["Account Name", "From Email", "SMTP Host", "Port", "SMTP User", "Active"]
        )
        self.mailing_accounts_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.mailing_accounts_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.mailing_accounts_table.verticalHeader().setVisible(False)
        self.mailing_accounts_table.horizontalHeader().setStretchLastSection(True)
        self.mailing_accounts_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.mailing_accounts_table.cellDoubleClicked.connect(self.load_selected_mailing_account)
        layout.addWidget(self.mailing_accounts_table)

        assign_box = QGroupBox("Assign Mail Accounts To Users")
        assign_layout = QVBoxLayout(assign_box)

        assign_row = QHBoxLayout()
        self.mailing_user_combo = QComboBox()
        self.mailing_assign_combo = QComboBox()
        assign_btn = QPushButton("Assign")
        assign_btn.clicked.connect(self.assign_mailing_to_user)
        remove_btn = QPushButton("Remove Selected")
        remove_btn.clicked.connect(self.remove_selected_user_mailing)

        assign_row.addWidget(self.mailing_user_combo)
        assign_row.addWidget(self.mailing_assign_combo)
        assign_row.addWidget(assign_btn)
        assign_row.addWidget(remove_btn)
        assign_layout.addLayout(assign_row)

        self.user_mailings_table = QTableWidget(0, 3)
        self.user_mailings_table.setHorizontalHeaderLabels(["Mail Account", "From Email", "SMTP User"])
        self.user_mailings_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.user_mailings_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.user_mailings_table.verticalHeader().setVisible(False)
        self.user_mailings_table.horizontalHeader().setStretchLastSection(True)
        self.user_mailings_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        assign_layout.addWidget(self.user_mailings_table)

        self.mailing_user_combo.currentIndexChanged.connect(self.refresh_user_mailing_assignments)
        layout.addWidget(assign_box)
        return page

    def _build_collections_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        filter_row = QHBoxLayout()
        self.collection_company_filter = QComboBox()
        self.collection_user_filter = QComboBox()
        self.collection_search = QLineEdit()

        self.collection_company_filter.addItem("All Companies")
        self.collection_user_filter.addItem("All Users")
        self.collection_search.setPlaceholderText("Search party, invoice, user")

        self.collection_company_filter.currentIndexChanged.connect(self.refresh_collections)
        self.collection_user_filter.currentIndexChanged.connect(self.refresh_collections)
        self.collection_search.textChanged.connect(self.refresh_collections)

        export_btn = QPushButton("Export Collections CSV")
        export_btn.clicked.connect(self.export_collections_csv)

        self.collection_total_label = QLabel("Total: Rs. 0.00")
        self.collection_total_label.setStyleSheet("font-size: 14px; font-weight: 800; color: #166534;")

        filter_row.addWidget(self.collection_company_filter)
        filter_row.addWidget(self.collection_user_filter)
        filter_row.addWidget(self.collection_search, 1)
        filter_row.addWidget(self.collection_total_label)
        filter_row.addWidget(export_btn)
        layout.addLayout(filter_row)

        self.collections_table = QTableWidget(0, 8)
        self.collections_table.setHorizontalHeaderLabels(
            ["Company", "Party", "Invoice #", "Date", "Amount", "Assigned To", "Remarks", "Status"]
        )
        self.collections_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.collections_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.collections_table.verticalHeader().setVisible(False)
        self.collections_table.horizontalHeader().setStretchLastSection(True)
        self.collections_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.collections_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        layout.addWidget(self.collections_table)
        return page

    def _build_tasks_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        form_box = QGroupBox("Task Control")
        form = QGridLayout(form_box)
        form.setColumnStretch(0, 0)
        form.setColumnStretch(1, 3)
        form.setColumnStretch(2, 0)
        form.setColumnStretch(3, 1)

        self.task_id_label = QLabel("New")
        self.task_title = QLineEdit()
        self.task_desc = QTextEdit()
        self.task_desc.setFixedHeight(80)
        self.task_comment = QTextEdit()
        self.task_comment.setFixedHeight(64)
        self.task_comment.setPlaceholderText("Status note/comment to send back")
        self.task_assignee = QComboBox()
        self.task_assignee.addItem("")
        self.task_company = QComboBox()
        self.task_company.addItem("")
        self.task_party = QLineEdit()
        self.task_party.setPlaceholderText("Party name")
        self.task_due_date = QDateEdit()
        self.task_due_date.setCalendarPopup(True)
        self.task_due_date.setDisplayFormat("dd-MM-yyyy")
        self.task_due_date.setDate(QDate.currentDate())
        self.task_due_date.setMaximumWidth(190)
        self.task_priority = QComboBox()
        self.task_priority.addItems(["Low", "Medium", "High", "Critical"])
        self.task_status = QComboBox()
        self.task_status.addItems(["Open", "In Progress", "Blocked", "Done", "Cancelled"])

        save_btn = QPushButton("Save Task")
        save_btn.clicked.connect(self.save_task)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.clear_task_form)
        delete_btn = QPushButton("Delete Task")
        delete_btn.clicked.connect(self.delete_task)

        form.addWidget(QLabel("Task ID"), 0, 0)
        form.addWidget(self.task_id_label, 0, 1)
        form.addWidget(QLabel("Title"), 0, 2)
        form.addWidget(self.task_title, 0, 3)

        form.addWidget(QLabel("Assigned User"), 1, 0)
        form.addWidget(self.task_assignee, 1, 1)
        form.addWidget(QLabel("Company"), 1, 2)
        form.addWidget(self.task_company, 1, 3)

        form.addWidget(QLabel("Parties"), 2, 0)
        form.addWidget(self.task_party, 2, 1)
        form.addWidget(QLabel("Due Date"), 2, 2)
        form.addWidget(self.task_due_date, 2, 3)

        form.addWidget(QLabel("Priority"), 3, 0)
        form.addWidget(self.task_priority, 3, 1)
        form.addWidget(QLabel("Status"), 3, 2)
        form.addWidget(self.task_status, 3, 3)

        form.addWidget(QLabel("Description"), 4, 0)
        form.addWidget(self.task_desc, 4, 1, 1, 3)
        form.addWidget(QLabel("Status Note"), 5, 0)
        form.addWidget(self.task_comment, 5, 1, 1, 3)

        action_row = QHBoxLayout()
        action_row.addWidget(save_btn)
        action_row.addWidget(clear_btn)
        action_row.addWidget(delete_btn)
        action_row.addStretch(1)
        form.addLayout(action_row, 6, 0, 1, 4)

        layout.addWidget(form_box)

        filter_row = QHBoxLayout()
        self.task_assignee_filter = QComboBox()
        self.task_status_filter = QComboBox()
        self.task_priority_filter = QComboBox()
        self.task_search = QLineEdit()

        self.task_assignee_filter.addItem("All Users")
        self.task_status_filter.addItems(["All", "Open", "In Progress", "Blocked", "Done", "Cancelled"])
        self.task_priority_filter.addItems(["All", "Low", "Medium", "High", "Critical"])
        self.task_search.setPlaceholderText("Search title, description, company, party")

        self.task_assignee_filter.currentIndexChanged.connect(self.refresh_tasks)
        self.task_status_filter.currentIndexChanged.connect(self.refresh_tasks)
        self.task_priority_filter.currentIndexChanged.connect(self.refresh_tasks)
        self.task_search.textChanged.connect(self.refresh_tasks)

        filter_row.addWidget(self.task_assignee_filter)
        filter_row.addWidget(self.task_status_filter)
        filter_row.addWidget(self.task_priority_filter)
        filter_row.addWidget(self.task_search, 1)
        layout.addLayout(filter_row)

        self.tasks_table = QTableWidget(0, 10)
        self.tasks_table.setHorizontalHeaderLabels(
            [
                "Title",
                "Assigned",
                "Company",
                "Party",
                "Due",
                "Priority",
                "Status",
                "Status Note",
                "Created By",
                "Updated",
            ]
        )
        self.tasks_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.tasks_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tasks_table.verticalHeader().setVisible(False)
        self.tasks_table.horizontalHeader().setStretchLastSection(True)
        self.tasks_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tasks_table.cellDoubleClicked.connect(self.load_selected_task)
        layout.addWidget(self.tasks_table)
        return page

    def _build_audit_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        controls = QHBoxLayout()
        refresh_btn = QPushButton("Refresh Logs")
        refresh_btn.clicked.connect(self.refresh_audit)
        controls.addStretch(1)
        controls.addWidget(refresh_btn)
        layout.addLayout(controls)

        self.audit_table = QTableWidget(0, 6)
        self.audit_table.setHorizontalHeaderLabels(["At", "Actor", "Action", "Entity", "Key", "Details"])
        self.audit_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.audit_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.audit_table.verticalHeader().setVisible(False)
        self.audit_table.horizontalHeader().setStretchLastSection(True)
        self.audit_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        layout.addWidget(self.audit_table)
        return page

    def refresh_all(self) -> None:
        self.refresh_overview()
        self.refresh_filters()
        self.refresh_users()
        self.refresh_mailings()
        self.refresh_followups()
        self.refresh_collections()
        self.refresh_tasks()
        self.refresh_audit()
        self._refresh_notifications()
        self.statusBar().showMessage("Admin data refreshed")

    def refresh_filters(self) -> None:
        companies = [row.get("name", "") for row in self.db.get_companies()]
        users = [row.get("name", "") for row in self.db.get_admin_users() if row.get("is_active", 1)]

        def refill(combo: QComboBox, first: str, values: list[str]) -> None:
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(first)
            for value in values:
                if str(value).strip():
                    combo.addItem(str(value).strip())
            idx = combo.findText(current)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
            combo.blockSignals(False)

        refill(self.followup_company_filter, "All Companies", companies)
        refill(self.collection_company_filter, "All Companies", companies)

        self.task_company.blockSignals(True)
        current_company = self.task_company.currentText()
        self.task_company.clear()
        self.task_company.addItem("")
        for company in companies:
            self.task_company.addItem(company)
        idx_company = self.task_company.findText(current_company)
        if idx_company >= 0:
            self.task_company.setCurrentIndex(idx_company)
        elif companies:
            # Keep task creation usable without manual company re-selection.
            self.task_company.setCurrentIndex(1)
        else:
            self.task_company.setCurrentIndex(0)
        self.task_company.blockSignals(False)

        refill(self.followup_user_filter, "All Users", users)
        refill(self.collection_user_filter, "All Users", users)
        refill(self.task_assignee_filter, "All Users", users)

        if hasattr(self, "mailing_user_combo"):
            current_user_id = int(self.mailing_user_combo.currentData() or 0)
            self.mailing_user_combo.blockSignals(True)
            self.mailing_user_combo.clear()
            for row in self.db.get_admin_users():
                if int(row.get("is_active", 1) or 0) != 1:
                    continue
                display = str(row.get("name", "") or row.get("username", "")).strip()
                user_id = int(row.get("id", 0) or 0)
                if display and user_id:
                    self.mailing_user_combo.addItem(display, user_id)
            if self.mailing_user_combo.count() > 0:
                idx_user = self.mailing_user_combo.findData(current_user_id)
                self.mailing_user_combo.setCurrentIndex(idx_user if idx_user >= 0 else 0)
            self.mailing_user_combo.blockSignals(False)
            self.refresh_user_mailing_assignments()

        self.task_assignee.blockSignals(True)
        current_assignee = self.task_assignee.currentText()
        self.task_assignee.clear()
        self.task_assignee.addItem("")
        for user in users:
            self.task_assignee.addItem(user)
        idx_assignee = self.task_assignee.findText(current_assignee)
        self.task_assignee.setCurrentIndex(idx_assignee if idx_assignee >= 0 else 0)
        self.task_assignee.blockSignals(False)

    def refresh_mailings(self) -> None:
        self._mailing_accounts_cache = self.db.get_mailing_accounts(active_only=False)
        table = self.mailing_accounts_table
        table.setRowCount(len(self._mailing_accounts_cache))
        for r, row in enumerate(self._mailing_accounts_cache):
            values = [
                row.get("display_name", ""),
                row.get("from_email", ""),
                row.get("smtp_host", ""),
                str(row.get("smtp_port", 587) or 587),
                row.get("smtp_user", ""),
                "Yes" if int(row.get("is_active", 1) or 0) else "No",
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if c == 0:
                    item.setData(Qt.UserRole, row)
                table.setItem(r, c, item)

        current_account_id = int(self.mailing_assign_combo.currentData() or 0) if hasattr(self, "mailing_assign_combo") else 0
        if hasattr(self, "mailing_assign_combo"):
            self.mailing_assign_combo.blockSignals(True)
            self.mailing_assign_combo.clear()
            for row in self._mailing_accounts_cache:
                if int(row.get("is_active", 1) or 0) != 1:
                    continue
                label = f"{row.get('display_name', '')} <{row.get('from_email', '')}>"
                self.mailing_assign_combo.addItem(label, int(row.get("id", 0) or 0))
            if self.mailing_assign_combo.count() > 0:
                idx = self.mailing_assign_combo.findData(current_account_id)
                self.mailing_assign_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.mailing_assign_combo.blockSignals(False)

        self.refresh_user_mailing_assignments()

    def _selected_mailing_account(self) -> dict | None:
        row = self.mailing_accounts_table.currentRow()
        if row < 0:
            return None
        cell = self.mailing_accounts_table.item(row, 0)
        return cell.data(Qt.UserRole) if cell else None

    def load_selected_mailing_account(self, *_args) -> None:
        row = self._selected_mailing_account()
        if not row:
            return
        self.mailing_id_label.setText(str(int(row.get("id", 0) or 0)))
        self.mailing_name_edit.setText(str(row.get("display_name", "") or ""))
        self.mailing_from_edit.setText(str(row.get("from_email", "") or ""))
        self.mailing_host_edit.setText(str(row.get("smtp_host", "") or ""))
        self.mailing_port_edit.setText(str(row.get("smtp_port", 587) or 587))
        self.mailing_user_edit.setText(str(row.get("smtp_user", "") or ""))
        self.mailing_password_edit.setText(str(row.get("smtp_password", "") or ""))
        self.mailing_active_combo.setCurrentText("Active" if int(row.get("is_active", 1) or 0) else "Inactive")
        self.mailing_default_cc_edit.setText(str(row.get("default_cc", "") or ""))
        self.mailing_default_bcc_edit.setText(str(row.get("default_bcc", "") or ""))

    def clear_mailing_form(self) -> None:
        self.mailing_id_label.setText("New")
        self.mailing_name_edit.clear()
        self.mailing_from_edit.clear()
        self.mailing_host_edit.clear()
        self.mailing_port_edit.setText("587")
        self.mailing_user_edit.clear()
        self.mailing_password_edit.clear()
        self.mailing_active_combo.setCurrentText("Active")
        self.mailing_default_cc_edit.clear()
        self.mailing_default_bcc_edit.clear()

    def save_mailing_account(self) -> None:
        payload = {
            "id": 0 if self.mailing_id_label.text().strip() == "New" else int(self.mailing_id_label.text().strip()),
            "display_name": self.mailing_name_edit.text().strip(),
            "from_email": self.mailing_from_edit.text().strip(),
            "smtp_host": self.mailing_host_edit.text().strip(),
            "smtp_port": int(self.mailing_port_edit.text().strip() or "587"),
            "smtp_user": self.mailing_user_edit.text().strip(),
            "smtp_password": self.mailing_password_edit.text(),
            "is_active": 1 if self.mailing_active_combo.currentText().strip() == "Active" else 0,
            "default_cc": self.mailing_default_cc_edit.text().strip(),
            "default_bcc": self.mailing_default_bcc_edit.text().strip(),
        }
        try:
            self.db.save_mailing_account(payload, actor_username=self.admin_user.get("username", ""))
            self.refresh_mailings()
            self.refresh_audit()
            self.clear_mailing_form()
            self.statusBar().showMessage("Mail account saved")
        except ValueError as exc:
            QMessageBox.warning(self, "Mail account", str(exc))

    def delete_mailing_account(self) -> None:
        row = self._selected_mailing_account()
        if not row:
            QMessageBox.information(self, "Select account", "Select a mail account row first.")
            return
        account_id = int(row.get("id", 0) or 0)
        label = str(row.get("display_name", "") or "").strip()
        if QMessageBox.question(
            self,
            "Delete account",
            f"Delete mail account {label}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.db.delete_mailing_account(account_id, actor_username=self.admin_user.get("username", ""))
        self.refresh_mailings()
        self.refresh_audit()
        self.clear_mailing_form()
        self.statusBar().showMessage("Mail account deleted")

    def assign_mailing_to_user(self) -> None:
        user_id = int(self.mailing_user_combo.currentData() or 0)
        account_id = int(self.mailing_assign_combo.currentData() or 0)
        if user_id <= 0 or account_id <= 0:
            QMessageBox.information(self, "Assign", "Select both user and mail account.")
            return
        self.db.assign_mailing_account_to_user(user_id, account_id, actor_username=self.admin_user.get("username", ""))
        self.refresh_user_mailing_assignments()
        self.refresh_audit()
        self.statusBar().showMessage("Mail account assigned")

    def refresh_user_mailing_assignments(self) -> None:
        if not hasattr(self, "mailing_user_combo"):
            return
        user_id = int(self.mailing_user_combo.currentData() or 0)
        rows = self.db.get_user_mailing_accounts(user_id)
        table = self.user_mailings_table
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                row.get("display_name", ""),
                row.get("from_email", ""),
                row.get("smtp_user", ""),
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if c == 0:
                    item.setData(Qt.UserRole, row)
                table.setItem(r, c, item)

    def remove_selected_user_mailing(self) -> None:
        user_id = int(self.mailing_user_combo.currentData() or 0)
        row_idx = self.user_mailings_table.currentRow()
        if user_id <= 0 or row_idx < 0:
            QMessageBox.information(self, "Remove assignment", "Select an assigned mail account row first.")
            return
        cell = self.user_mailings_table.item(row_idx, 0)
        selected = cell.data(Qt.UserRole) if cell else None
        account_id = int((selected or {}).get("id", 0) or 0)
        if account_id <= 0:
            return
        self.db.unassign_mailing_account_from_user(user_id, account_id, actor_username=self.admin_user.get("username", ""))
        self.refresh_user_mailing_assignments()
        self.refresh_audit()
        self.statusBar().showMessage("Mail account unassigned")

    def refresh_overview(self) -> None:
        info = self.db.get_admin_overview()
        users_total = int(info.get("users_total", 0) or 0)
        users_active = int(info.get("users_active", 0) or 0)
        open_followups = int(info.get("open_followups", 0) or 0)
        due_today = int(info.get("due_today", 0) or 0)
        collection_month = float(info.get("collection_month", 0) or 0)

        self.metric_cards["collection_month"]["value"].setText(f"Rs. {collection_month:,.2f}")
        self.metric_cards["collection_month"]["delta"].setText("Monthly")
        self.metric_cards["collection_month"]["bar"].setValue(max(0, min(100, int((collection_month / 100000) * 100))))

        active_ratio = int((users_active / users_total) * 100) if users_total else 0
        self.metric_cards["users_active"]["value"].setText(str(users_active))
        self.metric_cards["users_active"]["delta"].setText(f"of {users_total} users")
        self.metric_cards["users_active"]["bar"].setValue(max(0, min(100, active_ratio)))

        self.metric_cards["open_followups"]["value"].setText(str(open_followups))
        self.metric_cards["open_followups"]["delta"].setText(f"Companies: {int(info.get('companies_total', 0) or 0)}")
        self.metric_cards["open_followups"]["bar"].setValue(max(0, min(100, open_followups % 101)))

        self.metric_cards["due_today"]["value"].setText(str(due_today))
        self.metric_cards["due_today"]["delta"].setText(f"Tasks Open: {int(info.get('tasks_open', 0) or 0)}")
        self.metric_cards["due_today"]["bar"].setValue(max(0, min(100, due_today % 101)))

        users = self.db.get_admin_users()
        goal_total = sum(float(row.get("collection_goal", 0) or 0) for row in users)
        collection_total = sum(float(row.get("total_collection", 0) or 0) for row in users)
        goal_progress = int((collection_total / goal_total) * 100) if goal_total > 0 else 0
        goal_delta = collection_total - goal_total

        self.metric_cards["goal_progress"]["value"].setText(f"{goal_progress}%")
        self.metric_cards["goal_progress"]["delta"].setText(
            f"Delta: {'+' if goal_delta >= 0 else '-'}Rs. {abs(goal_delta):,.2f}"
        )
        self.metric_cards["goal_progress"]["bar"].setValue(max(0, min(100, goal_progress)))
        self.metric_cards["goal_progress"]["delta"].setStyleSheet(
            f"color: {'#15803d' if goal_delta >= 0 else '#b91c1c'};"
        )

        collections = self.db.get_admin_collections(limit=3000)
        labels, primary, secondary = self._build_collection_trend(collections)
        self.trend_chart.set_series(labels, primary, secondary)

        followups = self.db.get_admin_followups(limit=2000)
        self._set_status_donut(followups)
        self._set_top_performers()
        self._set_recent_activity()

    def _build_collection_trend(self, collections: list[dict]) -> tuple[list[str], list[float], list[float]]:
        month_map: dict[str, float] = defaultdict(float)
        for row in collections:
            stamp = str(row.get("followup_at", "") or "").strip()
            value = float(row.get("today_receipt", 0) or 0)
            if not stamp:
                continue
            key = stamp[:7]
            month_map[key] += value

        now = datetime.now()
        month_keys: list[str] = []
        year = now.year
        month = now.month
        for _ in range(6):
            month_keys.insert(0, f"{year:04d}-{month:02d}")
            month -= 1
            if month == 0:
                month = 12
                year -= 1

        labels = [datetime.strptime(key + "-01", "%Y-%m-%d").strftime("%b") for key in month_keys]
        primary = [float(month_map.get(key, 0.0)) for key in month_keys]

        secondary: list[float] = []
        for idx in range(len(primary)):
            start = max(0, idx - 2)
            chunk = primary[start : idx + 1]
            secondary.append(sum(chunk) / max(1, len(chunk)))

        return labels, primary, secondary

    def _set_status_donut(self, followups: list[dict]) -> None:
        palette = {
            "Pending": "#6366f1",
            "Done": "#22c55e",
            "Promise to Pay": "#f59e0b",
            "No Response": "#ef4444",
            "Escalated": "#0ea5e9",
        }
        counts: dict[str, int] = defaultdict(int)
        for row in followups:
            key = str(row.get("status", "Pending") or "Pending")
            counts[key] += 1

        data: list[tuple[str, float, str]] = []
        for status in ["Pending", "Done", "Promise to Pay", "No Response", "Escalated"]:
            count = counts.get(status, 0)
            if count > 0:
                data.append((status, float(count), palette[status]))

        if not data:
            data = [("Pending", 1.0, "#cbd5e1")]

        self.status_donut.set_data(data)

        while self.status_legend_layout.count():
            child = self.status_legend_layout.takeAt(0)
            widget = child.widget()
            if widget:
                widget.deleteLater()

        total = sum(item[1] for item in data)
        for label, value, color in data:
            line = QLabel(f"{label}: {int(value)} ({(value / total) * 100:.0f}%)")
            line.setStyleSheet(f"color: {color}; font-weight: 600;")
            self.status_legend_layout.addWidget(line)

        self.status_legend_layout.addStretch(1)

    def _set_top_performers(self) -> None:
        rows = sorted(
            self.db.get_admin_users(),
            key=lambda item: float(item.get("total_collection", 0) or 0),
            reverse=True,
        )[:6]
        self.performers_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                row.get("name", ""),
                row.get("role", "user"),
                f"Rs. {float(row.get('total_collection', 0) or 0):,.2f}",
            ]
            for c, value in enumerate(values):
                self.performers_table.setItem(r, c, QTableWidgetItem(str(value)))

    def _set_recent_activity(self) -> None:
        rows = self.db.get_admin_audit_logs(12)
        self.recent_activity_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                self._to_local_time_text(row.get("created_at", "")),
                f"{row.get('action', '')} / {row.get('entity_type', '')}",
                row.get("actor_username", ""),
            ]
            for c, value in enumerate(values):
                self.recent_activity_table.setItem(r, c, QTableWidgetItem(str(value)))

    def refresh_users(self) -> None:
        rows = self.db.get_admin_users(self.user_search.text().strip())
        table = self.users_table
        is_remote = self._is_remote_db()
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            total_collection = float(row.get("total_collection", 0) or 0)
            collection_goal = float(row.get("collection_goal", 0) or 0)
            delta = total_collection - collection_goal
            values = [
                row.get("name", ""),
                row.get("username", ""),
                row.get("phone_number", ""),
                row.get("role", "user"),
                "Yes" if int(row.get("is_active", 1) or 0) else "No",
                f"{total_collection:,.2f}",
                f"{collection_goal:,.2f}",
                f"{delta:+,.2f}",
                self._get_user_parties_label_from_row(row) if is_remote else self._get_user_parties_label(int(row.get("id", 0) or 0)),
                self._to_local_time_text(row.get("created_at", "")),
                self._to_local_time_text(row.get("last_login_at", "")),
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if c == 0:
                    item.setData(Qt.UserRole, row)
                if c == 7:
                    item.setForeground(QColor("#15803d") if delta >= 0 else QColor("#b91c1c"))
                table.setItem(r, c, item)

    def _get_user_parties_label(self, user_id: int) -> str:
        if not user_id:
            return "All"
        parties = self.db.get_user_assigned_parties(user_id)
        if not parties:
            return "All"
        return f"{len(parties)} assigned"

    def _selected_user(self) -> dict | None:
        row = self.users_table.currentRow()
        if row < 0:
            return None
        cell = self.users_table.item(row, 0)
        return cell.data(Qt.UserRole) if cell else None

    def assign_user_parties(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return
        user_id = int(row.get("id", 0) or 0)
        user_name = str(row.get("name", "") or row.get("username", "")).strip()

        if not self.db.get_companies():
            QMessageBox.warning(self, "No companies", "No companies are configured yet. Add a company first.")
            return

        current = self.db.get_user_assigned_party_scopes(user_id)
        dialog = AssignUserPartiesDialog(user_name, self.db, self.odbc, current, self)
        if not dialog.exec_():
            return
        selected = dialog.get_selected_parties()
        def _apply() -> None:
            self.db.set_user_assigned_parties(user_id, selected, actor_username=self.admin_user.get("username", ""))
            self.refresh_users()
            self.refresh_audit()
            party_count = len(selected)
            msg = (
                f"{party_count} {'party' if party_count == 1 else 'parties'} assigned to {user_name}."
                if selected
                else f"Party restrictions cleared for {user_name} (all parties accessible)."
            )
            self.statusBar().showMessage(msg)

        self._run_admin_action("Assign parties", _apply)

    def assign_user_bills(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return
        user_id = int(row.get("id", 0) or 0)
        user_name = str(row.get("name", "") or row.get("username", "")).strip()

        if not self.db.get_companies():
            QMessageBox.warning(self, "No companies", "No companies are configured yet. Add a company first.")
            return

        current_hidden = self.db.get_user_bill_restrictions(user_id)
        dialog = HideBillsDialog(user_name, self.db, self.odbc, current_hidden, self)
        if not dialog.exec_():
            return
        hidden_bills = dialog.get_hidden_bills()
        def _apply() -> None:
            self.db.set_user_bill_restrictions(user_id, hidden_bills, actor_username=self.admin_user.get("username", ""))
            self.refresh_users()
            self.refresh_audit()
            bill_count = len(hidden_bills)
            msg = (
                f"{bill_count} {'bill' if bill_count == 1 else 'bill'} hidden from {user_name}."
                if hidden_bills
                else f"All bills are now visible to {user_name}."
            )
            self.statusBar().showMessage(msg)

        self._run_admin_action("Hide bills", _apply)

    def set_user_goal(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return

        current_goal = float(row.get("collection_goal", 0) or 0)
        text, ok = QInputDialogCompat.get_text(
            self,
            "Set Collection Goal",
            f"Enter collection goal for {row.get('username', '')}",
            initial_text=f"{current_goal:.2f}",
            password=False,
        )
        if not ok:
            return
        try:
            goal_value = max(float(text.strip() or 0), 0.0)
        except ValueError:
            QMessageBox.warning(self, "Invalid goal", "Goal must be a valid number.")
            return

        def _apply() -> None:
            self.db.update_user_governance(
                int(row.get("id")),
                collection_goal=goal_value,
                actor_username=self.admin_user.get("username", ""),
            )
            self.refresh_users()
            self.refresh_audit()
            self.refresh_overview()

        self._run_admin_action("Set collection goal", _apply)

    def set_user_phone(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return

        current_phone = str(row.get("phone_number", "") or "").strip()
        text, ok = QInputDialogCompat.get_text(
            self,
            "Set Phone Number",
            f"Enter phone number for {row.get('username', '')}",
            initial_text=current_phone,
            password=False,
        )
        if not ok:
            return

        new_phone = str(text or "").strip()
        if not new_phone:
            QMessageBox.warning(self, "Invalid phone", "Phone number cannot be empty.")
            return

        def _apply() -> None:
            self.db.update_user_governance(
                int(row.get("id")),
                phone_number=new_phone,
                actor_username=self.admin_user.get("username", ""),
            )
            self.refresh_users()
            self.refresh_audit()
            self.statusBar().showMessage("User phone number updated")

        self._run_admin_action("Set phone number", _apply)

    def create_user(self) -> None:
        dialog = UserCreateDialog(self)
        if not dialog.exec_():
            return
        try:
            self.db.create_user_by_admin(dialog.get_payload(), actor_username=self.admin_user.get("username", ""))
            self.refresh_filters()
            self.refresh_users()
            self.refresh_audit()
            self.refresh_overview()
            self.statusBar().showMessage("User created")
        except Exception as exc:
            QMessageBox.warning(self, "Create user", str(exc) or "An unexpected error occurred.")

    def toggle_user_active(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return
        new_state = 0 if int(row.get("is_active", 1) or 0) else 1
        def _apply() -> None:
            self.db.update_user_governance(
                int(row.get("id")),
                is_active=new_state,
                actor_username=self.admin_user.get("username", ""),
            )
            self.refresh_filters()
            self.refresh_users()
            self.refresh_audit()
            self.refresh_overview()

        self._run_admin_action("Toggle active", _apply)

    def toggle_user_role(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return
        new_role = "admin" if str(row.get("role", "user")) == "user" else "user"
        def _apply() -> None:
            self.db.update_user_governance(
                int(row.get("id")),
                role=new_role,
                actor_username=self.admin_user.get("username", ""),
            )
            self.refresh_users()
            self.refresh_audit()

        self._run_admin_action("Toggle role", _apply)

    def reset_user_password(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return

        text, ok = QInputDialogCompat.get_text(self, "Reset Password", "Enter new password")
        if not ok:
            return
        if not text.strip():
            QMessageBox.warning(self, "Reset password", "Password cannot be empty.")
            return

        def _apply() -> None:
            self.db.reset_user_password(
                int(row.get("id")),
                text.strip(),
                actor_username=self.admin_user.get("username", ""),
            )
            self.refresh_audit()
            QMessageBox.information(self, "Reset password", "Password updated successfully.")

        self._run_admin_action("Reset password", _apply)

    def delete_user(self) -> None:
        row = self._selected_user()
        if not row:
            QMessageBox.information(self, "Select user", "Select a user row first.")
            return

        if QMessageBox.question(
            self,
            "Delete user",
            f"Delete user {row.get('username', '')}? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        try:
            self.db.delete_user_by_admin(int(row.get("id")), actor_username=self.admin_user.get("username", ""))
            self.refresh_filters()
            self.refresh_users()
            self.refresh_audit()
            self.refresh_overview()
        except Exception as exc:
            QMessageBox.warning(self, "Delete user", str(exc) or "An unexpected error occurred.")

    def refresh_followups(self) -> None:
        today_only = self.followup_timeline_filter.currentText().strip() == "Today Followups"
        rows = self.db.get_admin_followups(
            company_name=self.followup_company_filter.currentText().strip(),
            followup_by=self.followup_user_filter.currentText().strip(),
            status=self.followup_status_filter.currentText().strip(),
            outstanding_type=self.followup_type_filter.currentText().strip(),
            today_only=today_only,
            search_text=self.followup_search.text().strip(),
        )
        self.followup_rows_cache = [dict(row) for row in rows]
        table = self.followups_table
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                row.get("party_name", ""),
                row.get("followup_by", ""),
                str(int(row.get("overdue_days", 0) or 0)),
                row.get("invoice_number", ""),
                f"{float(row.get('pending_amount', 0) or 0):,.2f}",
                f"{float(row.get('overdue_amount', 0) or 0):,.2f}",
                row.get("due_date", ""),
                row.get("next_followup_date", ""),
                row.get("remarks", ""),
                row.get("status", ""),
                self._to_local_time_text(row.get("updated_at", "")),
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if c == 0:
                    item.setData(Qt.UserRole, dict(row))
                table.setItem(r, c, item)

    def _open_followup_summary_on_click(self, row_index: int, col_index: int) -> None:
        if col_index != 0:
            return
        self._open_followup_summary_from_row(row_index, col_index)

    def _open_followup_summary_from_row(self, row_index: int, _col_index: int) -> None:
        row_data = self._selected_followup_row(row_index)
        if not row_data:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Followup Details")
        dialog.resize(760, 620)
        layout = QVBoxLayout(dialog)

        summary = QFormLayout()
        summary.setLabelAlignment(Qt.AlignRight)

        def add_row(label: str, value: object) -> None:
            text = str(value or "").strip()
            text = text if text else "-"
            control = QLabel(text)
            control.setWordWrap(True)
            control.setTextInteractionFlags(Qt.TextSelectableByMouse)
            summary.addRow(label, control)

        add_row("Company", row_data.get("company_name", ""))
        add_row("Party", row_data.get("party_name", ""))
        add_row("Assigned To", row_data.get("followup_by", ""))
        add_row("Outstanding Type", row_data.get("outstanding_type", ""))
        add_row("Status", row_data.get("status", ""))
        add_row("Invoice No", row_data.get("invoice_number", ""))
        add_row("Invoice Date", row_data.get("invoice_date", ""))
        add_row("Due Date", row_data.get("due_date", ""))
        add_row("Credit Period", row_data.get("credit_period", ""))
        add_row("Next Followup Date", row_data.get("next_followup_date", ""))
        add_row("Next Followup Time", row_data.get("next_followup_time", ""))
        add_row("Pending Amount", f"{float(row_data.get('pending_amount', 0) or 0):,.2f}")
        add_row("Overdue Amount", f"{float(row_data.get('overdue_amount', 0) or 0):,.2f}")
        add_row("Today's Receipt", f"{float(row_data.get('today_receipt', 0) or 0):,.2f}")
        add_row("Overdue Days", row_data.get("overdue_days", 0))
        add_row("Contact Person", row_data.get("contact_person", ""))
        add_row("Mobile", row_data.get("mobile_no", ""))
        add_row("Email", row_data.get("email", ""))
        add_row("Salesperson", row_data.get("salesperson", ""))
        add_row("Address", row_data.get("address", ""))
        add_row("Updated", self._to_local_time_text(row_data.get("updated_at", "")))
        layout.addLayout(summary)

        history_box = QGroupBox("Remarks")
        history_layout = QFormLayout(history_box)
        prev_remarks = QTextEdit()
        prev_remarks.setReadOnly(True)
        prev_remarks.setPlainText(str(row_data.get("payment_remarks", "") or ""))
        prev_remarks.setFixedHeight(92)
        followup_remarks = QTextEdit()
        followup_remarks.setReadOnly(True)
        followup_remarks.setPlainText(str(row_data.get("followup_remarks", "") or ""))
        followup_remarks.setFixedHeight(92)
        history_layout.addRow("Previous Remarks", prev_remarks)
        history_layout.addRow("Followup Remarks", followup_remarks)
        layout.addWidget(history_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        buttons.button(QDialogButtonBox.Close).clicked.connect(dialog.accept)
        layout.addWidget(buttons)

        dialog.exec_()

    def _selected_followup_row(self, row_index: int) -> dict | None:
        if row_index < 0:
            return None
        cell = self.followups_table.item(row_index, 0)
        if cell:
            payload = cell.data(Qt.UserRole)
            if isinstance(payload, dict):
                return payload
        if row_index < len(self.followup_rows_cache):
            return dict(self.followup_rows_cache[row_index])
        return None

    def export_followups_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export followups", "admin_followups.csv", "CSV Files (*.csv)")
        if not path:
            return
        today_only = self.followup_timeline_filter.currentText().strip() == "Today Followups"
        rows = self.db.get_admin_followups(
            company_name=self.followup_company_filter.currentText().strip(),
            followup_by=self.followup_user_filter.currentText().strip(),
            status=self.followup_status_filter.currentText().strip(),
            outstanding_type=self.followup_type_filter.currentText().strip(),
            today_only=today_only,
            search_text=self.followup_search.text().strip(),
            limit=5000,
        )
        if not rows:
            QMessageBox.information(self, "Export", "No rows to export.")
            return
        headers = [key for key in rows[0].keys() if key != "id"]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            writer.writerows([{k: row.get(k, "") for k in headers} for row in rows])
        QMessageBox.information(self, "Export", "Followups exported successfully.")

    def refresh_collections(self) -> None:
        rows = self._fetch_collections_rows(limit=1000)
        table = self.collections_table
        table.setRowCount(len(rows))

        total = 0.0
        for r, row in enumerate(rows):
            amount = float(row.get("today_receipt", 0) or 0)
            total += amount
            values = [
                row.get("company_name", ""),
                row.get("party_name", ""),
                row.get("invoice_number", ""),
                row.get("invoice_date", ""),
                f"Rs. {amount:,.2f}",
                row.get("followup_by", ""),
                row.get("remarks", ""),
                row.get("status", ""),
            ]
            for c, value in enumerate(values):
                table.setItem(r, c, QTableWidgetItem(str(value)))

        self.collection_total_label.setText(f"Total: Rs. {total:,.2f}")

    def _fetch_collections_rows(self, limit: int = 1000) -> list[dict]:
        company_name = self.collection_company_filter.currentText().strip()
        followup_by = self.collection_user_filter.currentText().strip()
        search_text = self.collection_search.text().strip()

        rows = self.db.get_admin_collections(
            company_name=company_name,
            followup_by=followup_by,
            search_text=search_text,
            limit=limit,
        )
        if rows:
            return rows

        # Fallback path: fetch directly from receipt vouchers and normalize to admin table shape.
        # This keeps the collections tab populated even when admin-only aggregation endpoints are stale.
        fallback = self.db.get_payment_collections(
            company_name=company_name,
            search_text=search_text,
            followup_by=followup_by,
            limit=limit,
        )
        for item in fallback:
            if not item.get("remarks"):
                item["remarks"] = item.get("narration", "")
        return fallback

    def export_collections_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export collections", "admin_collections.csv", "CSV Files (*.csv)")
        if not path:
            return
        rows = self._fetch_collections_rows(limit=10000)
        if not rows:
            QMessageBox.information(self, "Export", "No collections to export.")
            return
        headers = [key for key in rows[0].keys() if key != "id"]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            writer.writerows([{k: row.get(k, "") for k in headers} for row in rows])
        QMessageBox.information(self, "Export", "Collections exported successfully.")

    def save_task(self) -> None:
        payload = {
            "id": 0 if self.task_id_label.text().strip() == "New" else int(self.task_id_label.text().strip()),
            "title": self.task_title.text().strip(),
            "description": self.task_desc.toPlainText().strip(),
            "task_comment": self.task_comment.toPlainText().strip(),
            "assigned_user": self.task_assignee.currentText().strip(),
            "company_name": self.task_company.currentText().strip(),
            "party_name": self.task_party.text().strip(),
            "due_date": self.task_due_date.date().toString("dd-MM-yyyy"),
            "priority": self.task_priority.currentText().strip(),
            "status": self.task_status.currentText().strip(),
        }
        try:
            self.db.save_task(payload, actor_username=self.admin_user.get("username", ""))
            self.clear_task_form()
            self.refresh_tasks()
            self.refresh_audit()
            self.refresh_overview()
            self.statusBar().showMessage("Task saved")
        except ValueError as exc:
            QMessageBox.warning(self, "Save task", str(exc))

    def clear_task_form(self) -> None:
        self.task_id_label.setText("New")
        self.task_title.clear()
        self.task_desc.clear()
        self.task_comment.clear()
        self.task_assignee.setCurrentIndex(0)
        self.task_company.setCurrentIndex(0)
        self.task_party.clear()
        self.task_due_date.setDate(QDate.currentDate())
        self.task_priority.setCurrentText("Medium")
        self.task_status.setCurrentText("Open")

    def refresh_tasks(self) -> None:
        rows = self.db.get_admin_tasks(
            assigned_user=self.task_assignee_filter.currentText().strip(),
            status=self.task_status_filter.currentText().strip(),
            priority=self.task_priority_filter.currentText().strip(),
            search_text=self.task_search.text().strip(),
        )
        table = self.tasks_table
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                row.get("title", ""),
                row.get("assigned_user", ""),
                row.get("company_name", ""),
                row.get("party_name", ""),
                row.get("due_date", ""),
                row.get("priority", ""),
                row.get("status", ""),
                row.get("task_comment", ""),
                row.get("created_by", ""),
                self._to_local_time_text(row.get("updated_at", "")),
            ]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if c == 0:
                    item.setData(Qt.UserRole, row)
                table.setItem(r, c, item)

    def load_selected_task(self, row_index: int, _col_index: int) -> None:
        cell = self.tasks_table.item(row_index, 0)
        row = cell.data(Qt.UserRole) if cell else None
        if not row:
            return
        self.task_id_label.setText(str(row.get("id", "New")))
        self.task_title.setText(str(row.get("title", "")))
        self.task_desc.setPlainText(str(row.get("description", "")))
        self.task_comment.setPlainText(str(row.get("task_comment", "")))
        self.task_assignee.setCurrentText(str(row.get("assigned_user", "")))
        self.task_company.setCurrentText(str(row.get("company_name", "")))
        self.task_party.setText(str(row.get("party_name", "")))
        due_text = str(row.get("due_date", "") or "").strip()
        due_date = QDate.fromString(due_text, "dd-MM-yyyy")
        if not due_date.isValid():
            due_date = QDate.fromString(due_text, "yyyy-MM-dd")
        if not due_date.isValid():
            due_date = QDate.currentDate()
        self.task_due_date.setDate(due_date)
        self.task_priority.setCurrentText(str(row.get("priority", "Medium")))
        self.task_status.setCurrentText(str(row.get("status", "Open")))

    def delete_task(self) -> None:
        task_id_text = self.task_id_label.text().strip()
        if task_id_text == "New":
            QMessageBox.information(self, "Delete task", "Load a task first.")
            return
        if QMessageBox.question(
            self,
            "Delete task",
            f"Delete task {task_id_text}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.db.delete_task(int(task_id_text), actor_username=self.admin_user.get("username", ""))
        self.clear_task_form()
        self.refresh_tasks()
        self.refresh_audit()
        self.refresh_overview()

    def refresh_audit(self) -> None:
        if self.audit_table is None:
            return
        rows = self.db.get_admin_audit_logs(600)
        table = self.audit_table
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            detail_text = ", ".join([f"{k}={v}" for k, v in (row.get("details", {}) or {}).items()])
            values = [
                self._to_local_time_text(row.get("created_at", "")),
                row.get("actor_username", ""),
                row.get("action", ""),
                row.get("entity_type", ""),
                row.get("entity_key", ""),
                detail_text,
            ]
            for c, value in enumerate(values):
                table.setItem(r, c, QTableWidgetItem(str(value)))


class QInputDialogCompat:
    @staticmethod
    def get_text(parent, title: str, label: str, initial_text: str = "", password: bool = True) -> tuple[str, bool]:
        dialog = QDialog(parent)
        dialog.setWindowTitle(title)
        dialog.resize(360, 140)
        layout = QVBoxLayout(dialog)

        form = QFormLayout()
        text_edit = QLineEdit()
        text_edit.setEchoMode(QLineEdit.Password if password else QLineEdit.Normal)
        text_edit.setText(initial_text)
        form.addRow(label, text_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        accepted = dialog.exec_() == QDialog.Accepted
        return text_edit.text(), accepted

