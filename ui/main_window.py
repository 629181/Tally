from __future__ import annotations

import csv
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import (
    QDate,
    QEasingCurve,
    QObject,
    QParallelAnimationGroup,
    QPauseAnimation,
    QPropertyAnimation,
    QRectF,
    QSequentialAnimationGroup,
    QThread,
    Qt,
    QUrl,
    QSize,
    QStringListModel,
    QTimer,
    pyqtSignal,
)
from PyQt5.QtGui import QColor, QDesktopServices, QPainter
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.odbc_service import TallyODBCService
from app.reminder_service import ReminderService
from app.runtime_config import RuntimeConfig, load_runtime_config
from app.storage import DatabaseManager
from app.storage_factory import create_storage_manager
from ui.auth_dialog import UserAuthDialog
from ui.company_dialog import CompanyDialog
from ui.followup_dialog import FollowUpDialog

__version__ = "0.1.31"


class NotificationBell(QToolButton):
    """Circular notification button with a red badge overlay for unread count."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._count = 0
        self.setFixedSize(46, 46)
        self.setObjectName("notificationBell")
        self.setToolTip("Notifications")
        self.setText("\U0001f514")
        self.setStyleSheet(
            """
            QToolButton#notificationBell {
                background-color: #f1f5f9;
                border: 1.5px solid #e2e8f0;
                border-radius: 23px;
                color: #1e3a8a;
                font-size: 20px;
                padding: 0px;
            }
            QToolButton#notificationBell:hover {
                background-color: #dbeafe;
                border-color: #93c5fd;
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


class RefreshButton(QToolButton):
    """Circular refresh icon button styled to match the NotificationBell."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(46, 46)
        self.setObjectName("refreshBtn")
        self.setToolTip("Refresh \u2013 reload data from the local database")
        self.setText("\u27f3")
        self.setStyleSheet(
            """
            QToolButton#refreshBtn {
                background-color: #f1f5f9;
                border: 1.5px solid #e2e8f0;
                border-radius: 23px;
                color: #0369a1;
                font-size: 22px;
                padding: 0px;
            }
            QToolButton#refreshBtn:hover {
                background-color: #e0f2fe;
                border-color: #7dd3fc;
            }
            QToolButton#refreshBtn:pressed {
                background-color: #bae6fd;
            }
            QToolButton#refreshBtn::menu-indicator {
                image: none;
                width: 0px;
                height: 0px;
            }
            """
        )


class NotificationCenterDialog(QDialog):
    refresh_requested = pyqtSignal()
    mark_all_read_requested = pyqtSignal()
    clear_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Notifications")
        self.resize(760, 420)
        layout = QVBoxLayout(self)

        header = QHBoxLayout()
        title = QLabel("Notification Center")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #0f172a;")
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setProperty("role", "secondary")
        refresh_btn.clicked.connect(self.refresh_requested.emit)
        mark_read_btn = QPushButton("Mark All Read")
        mark_read_btn.setProperty("role", "secondary")
        mark_read_btn.clicked.connect(self.mark_all_read_requested.emit)
        clear_btn = QPushButton("Clear")
        clear_btn.setProperty("role", "danger")
        clear_btn.clicked.connect(self.clear_requested.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(mark_read_btn)
        header.addWidget(clear_btn)
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["At", "Type", "Status", "Message"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        layout.addWidget(self.table)

    def set_items(self, rows: list[dict[str, str]]) -> None:
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            values = [
                str(row.get("at", "")),
                str(row.get("type", "")),
                str(row.get("status", "")),
                str(row.get("message", "")),
            ]
            for col_idx, value in enumerate(values):
                self.table.setItem(row_idx, col_idx, QTableWidgetItem(value))
        self.table.resizeRowsToContents()


class SyncWorker(QObject):
    progress = pyqtSignal(str, str, str)
    finished = pyqtSignal(int, object, bool, object)
    failed = pyqtSignal(str)

    def __init__(self, odbc: TallyODBCService, db: DatabaseManager, targets: list[dict], initial: bool = False):
        super().__init__()
        self.odbc = odbc
        self.db = db
        self.targets = [self._freeze_target(item) for item in targets]
        self.initial = initial

    @staticmethod
    def _freeze_target(company: dict) -> dict:
        settings = dict(company.get("settings", {}) or {})
        return {
            "name": str(company.get("name", "") or "").strip(),
            "connection_string": str(company.get("connection_string", "") or "").strip(),
            "custom_query": str(company.get("custom_query", "") or "").strip(),
            "settings": settings,
        }

    def run(self) -> None:
        total = 0
        warnings: list[str] = []
        sync_targets: dict[str, dict[str, str]] = {}
        try:
            target_count = len(self.targets)
            for index, company in enumerate(self.targets, start=1):
                company_name = company["name"]
                target_label = self.odbc.describe_connection_target(company.get("connection_string", ""))
                target_url = self.odbc.get_connection_base_url(company.get("connection_string", ""))
                self.progress.emit(f"Syncing {company_name} ({index}/{target_count}) via {target_url}", company_name, target_url)
                rows, warning = self.odbc.fetch_outstandings(
                    company_name,
                    company.get("connection_string", ""),
                    company.get("custom_query", ""),
                    company.get("settings", {}).get("demo_mode", False),
                    "All Outstandings",
                )
                total += self.db.sync_party_data(company_name, rows)
                receipt_rows, receipt_warning = self.odbc.fetch_receipt_vouchers(
                    company_name,
                    company.get("connection_string", ""),
                )
                if receipt_rows is not None and hasattr(self.db, "sync_receipt_vouchers"):
                    self.db.sync_receipt_vouchers(company_name, receipt_rows)
                if rows or receipt_rows is not None:
                    synced_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    self.db.save_company(
                        {
                            **company,
                            "last_sync_target": target_label,
                            "last_sync_base_url": target_url,
                            "last_sync_at": synced_at,
                        }
                    )
                    sync_targets[company_name] = {
                        "target": target_label,
                        "base_url": target_url,
                        "synced_at": synced_at,
                    }
                if warning:
                    warnings.append(f"{company_name}: {warning}")
                if receipt_warning:
                    warnings.append(f"{company_name}: {receipt_warning}")
                if rows and all(not str(row.get("invoice_number", "")).strip() and not str(row.get("invoice_date", "")).strip() for row in rows):
                    warnings.append(
                        f"{company_name}: Tally returned blank invoice number/date values. In Tally enable 'Provide Reference No. and Date' and 'Use Voucher No. as Bill Reference for Bill Allocation', then save the invoice and sync again."
                    )
            self.finished.emit(total, warnings, self.initial, sync_targets)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self, config: RuntimeConfig | None = None):
        super().__init__()
        self.setWindowTitle(f"OS Follow-Up v{__version__}")
        self.setMinimumSize(980, 620)

        base_dir = Path(__file__).resolve().parents[1]
        self.config = config or load_runtime_config(base_dir, app_name="OS Follow-Up")
        self.db = create_storage_manager(self.config)
        self.db.initialize()
        self.odbc = TallyODBCService()
        self.reminders = ReminderService()
        self.current_user = self.db.get_current_user()
        self.followup_windows: list[FollowUpDialog] = []
        self.loading_timer = QTimer(self)
        self.loading_timer.timeout.connect(self._animate_loading_status)
        self._loading_base_text = ""
        self._loading_step = 0
        self._sync_thread: QThread | None = None
        self._sync_worker: SyncWorker | None = None
        self._update_notifications: list[str] = []
        self._notification_rows: list[dict[str, str]] = []
        self._sync_btn_default_text = "Sync Tally Data"
        self._active_sync_company = ""
        self._active_sync_target_url = ""
        self.notification_dialog: NotificationCenterDialog | None = None
        self.notifications_timer = QTimer(self)
        self.notifications_timer.setInterval(45000)
        self.notifications_timer.timeout.connect(self._refresh_notifications)
        self._header_intro_group: QParallelAnimationGroup | None = None
        self._header_intro_effects: list[QGraphicsOpacityEffect] = []

        self._build_ui()
        self._configure_for_standard_definition()
        QTimer.singleShot(0, self._start_header_intro_animation)
        try:
            self.load_companies()
        except Exception as exc:
            self.statusBar().showMessage(f"Company list load delayed: {exc}")

        self._safe_initial_refresh()
        self.notifications_timer.start()

    def _safe_initial_refresh(self) -> None:
        try:
            self.refresh_tables()
            self._refresh_notifications()
        except Exception as exc:
            self.statusBar().showMessage(f"Initial cloud sync is still loading: {exc}")
            # Keep the app open; user can continue and data will load on next refresh cycle.

    def _configure_for_standard_definition(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            target_width = min(1280, max(1024, available.width() - 40))
            target_height = min(720, max(620, available.height() - 60))
            self.resize(target_width, target_height)

            if available.width() <= 820 or available.height() <= 520:
                self._apply_ultra_compact_layout()
            elif available.width() <= 1366 or available.height() <= 768:
                self._apply_compact_main_layout()
        else:
            self.resize(1280, 720)

    def _apply_ultra_compact_layout(self) -> None:
        self._root_layout.setContentsMargins(2, 2, 2, 2)
        self._root_layout.setSpacing(2)
        self._arrange_top_controls(ultra_compact=True)

        self.title_block.setMaximumHeight(38)
        self.top_controls_panel.setMinimumWidth(300)
        self.title_layout.setContentsMargins(4, 2, 4, 2)
        self.title_layout.setSpacing(0)
        self.powered_by_label.setStyleSheet("font-size: 8px; font-weight: 500; color: #64748b; line-height: 1.1;")
        self.company_title_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #0f172a; line-height: 1.1;")
        self.app_title_label.setStyleSheet("font-size: 10px; font-weight: 500; color: #1e40af; line-height: 1.1;")
        self.controls_caption.setStyleSheet("font-size: 8px; font-weight: 700; color: #64748b; letter-spacing: 0.4px; line-height: 1.1;")

        self.company_label.setText("Co")
        self.company_combo.setMaximumWidth(90)
        self.company_combo.setMinimumHeight(18)

        self.add_company_btn.setText("Add")
        self.delete_company_btn.setText("Del")
        self.test_btn.setText("Test")
        self.sync_btn.setText("Sync")
        self._sync_btn_default_text = "Sync"
        self.followup_btn.setText("Follow")
        self.export_btn.setText("CSV")

        ultra_buttons = [
            (self.add_company_btn, 38),
            (self.delete_company_btn, 36),
            (self.test_btn, 36),
            (self.sync_btn, 36),
            (self.followup_btn, 44),
            (self.export_btn, 36),
        ]
        for button, width in ultra_buttons:
            button.setMaximumWidth(width)
            button.setMinimumHeight(18)
            button.setStyleSheet("font-size: 9px; font-weight: 400; padding: 1px 3px; line-height: 1.1;")

        self.top_bar.setSpacing(2)
        self.top_controls_grid.setHorizontalSpacing(4)
        self.top_controls_grid.setVerticalSpacing(4)
        self.auth_panel.setMinimumWidth(130)
        self.auth_panel.setMaximumWidth(170)
        self.followup_by_label.setStyleSheet("font-size: 9px; font-weight: 500; color: #1f2937; line-height: 1.1;")
        self.user_info_label.setStyleSheet("font-size: 9px; font-weight: 400; color: #111827; line-height: 1.1;")
        self.total_collection_line.setStyleSheet("font-size: 8px; font-weight: 400; color: #0f172a; line-height: 1.1;")
        self.collection_goal_line.setStyleSheet("font-size: 8px; font-weight: 400; color: #0f172a; line-height: 1.1;")
        self.collection_delta_line.setStyleSheet("font-size: 8px; font-weight: 500; color: #15803d; line-height: 1.1;")

        self.login_btn.setText("In")
        self.logout_btn.setText("Out")
        self.login_btn.setFixedSize(36, 16)
        self.logout_btn.setFixedSize(36, 16)
        self.notification_btn.setFixedSize(22, 22)

        self.search_edit.setMinimumHeight(18)
        self.search_edit.setPlaceholderText("Search")
        self.outstanding_type_combo.setMinimumHeight(18)
        self.sort_combo.setMinimumHeight(18)
        self.filter_bar.setSpacing(2)
        self.today_check.setText("Today")
        self.due_check.setText("Due+")
        for check in (self.today_check, self.due_check):
            check.setStyleSheet("font-size: 9px; padding: 0 1px; line-height: 1.1;")

        self.summary_layout.setHorizontalSpacing(2)
        self.summary_layout.setVerticalSpacing(2)
        for value_label in (self.parties_label, self.pending_label, self.overdue_label, self.today_label):
            value_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #0f172a; line-height: 1.1;")

        self.tabs.tabBar().setDocumentMode(True)
        self.tabs.tabBar().setStyleSheet("QTabBar::tab { padding: 2px 3px; font-size: 9px; }")
        for table in (self.outstanding_table, self.today_table, self.collection_table, self.tasks_table):
            table.verticalHeader().setDefaultSectionSize(16)

    def _apply_compact_main_layout(self) -> None:
        self._root_layout.setContentsMargins(10, 10, 10, 8)
        self._root_layout.setSpacing(8)
        self._arrange_top_controls(ultra_compact=False)
        self.top_controls_panel.setMinimumWidth(460)
        self.controls_caption.setStyleSheet("font-size: 11px; font-weight: 800; color: #475569; letter-spacing: 0.8px;")

        self.add_company_btn.setText("Add/Edit Co.")
        self.delete_company_btn.setText("Delete Co.")
        self.test_btn.setText("Test Port")
        self.sync_btn.setText("Sync Data")
        self._sync_btn_default_text = "Sync Data"
        self.followup_btn.setText("Open Follow-up")

        compact_buttons = [
            (self.add_company_btn, 120),
            (self.delete_company_btn, 100),
            (self.test_btn, 95),
            (self.sync_btn, 100),
            (self.followup_btn, 125),
            (self.export_btn, 95),
        ]
        for button, width in compact_buttons:
            button.setMaximumWidth(width)
            button.setMinimumHeight(30)

        self.company_combo.setMinimumWidth(180)
        self.company_combo.setMinimumHeight(30)
        self.search_edit.setMinimumHeight(30)
        self.outstanding_type_combo.setMinimumHeight(30)
        self.sort_combo.setMinimumHeight(30)

        self.followup_by_label.setStyleSheet("font-size: 14px; font-weight: 700; color: #1f2937;")
        self.user_info_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #111827;")
        self.total_collection_line.setStyleSheet("font-size: 12px; font-weight: 700; color: #0f172a;")
        self.collection_goal_line.setStyleSheet("font-size: 12px; font-weight: 700; color: #0f172a;")
        self.collection_delta_line.setStyleSheet("font-size: 12px; font-weight: 800; color: #15803d;")

        self.login_btn.setFixedSize(78, 28)
        self.logout_btn.setFixedSize(78, 28)
        self.auth_panel.setMinimumWidth(220)
        self.auth_panel.setMaximumWidth(260)

        for check in (self.today_check, self.due_check):
            check.setStyleSheet("font-size: 12px; padding: 0 2px;")

        for value_label in (self.parties_label, self.pending_label, self.overdue_label, self.today_label):
            value_label.setStyleSheet("font-size: 18px; font-weight: 800; color: #0f172a;")

        self.tabs.tabBar().setExpanding(False)
        self.tabs.setDocumentMode(True)

        for table in (self.outstanding_table, self.today_table, self.collection_table, self.tasks_table):
            table.verticalHeader().setDefaultSectionSize(24)

    def _build_ui(self) -> None:
        self.setObjectName("mainWindow")
        central_scroll = QScrollArea()
        central_scroll.setWidgetResizable(True)
        central_scroll.setFrameShape(QFrame.NoFrame)
        self.setCentralWidget(central_scroll)

        central = QWidget()
        central_scroll.setWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        shell = QHBoxLayout()
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(4)
        root.addLayout(shell, 1)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("leftSidebar")
        self.sidebar.setMinimumWidth(220)
        self.sidebar.setMaximumWidth(250)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(6, 6, 6, 6)
        sidebar_layout.setSpacing(4)

        self.sidebar_brand = QLabel("OS Follow-Up")
        self.sidebar_brand.setObjectName("sidebarBrand")
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(0, 0, 0, 0)
        brand_row.setSpacing(8)
        self.sidebar_brand_icon = QLabel()
        app_icon = self.windowIcon()
        if not app_icon.isNull():
            self.sidebar_brand_icon.setPixmap(app_icon.pixmap(42, 42))
        self.sidebar_brand_icon.setObjectName("sidebarBrandIcon")
        brand_row.addWidget(self.sidebar_brand_icon, 0, Qt.AlignVCenter)
        brand_row.addWidget(self.sidebar_brand, 1, Qt.AlignVCenter)
        sidebar_layout.addLayout(brand_row)

        self.sidebar_powered_by = QLabel("powered by")
        self.sidebar_powered_by.setObjectName("sidebarPoweredBy")
        self.sidebar_powered_name = QLabel("Nextgen")
        self.sidebar_powered_name.setObjectName("sidebarPoweredName")
        self.sidebar_powered_company = QLabel("Engineering Services & LLp.")
        self.sidebar_powered_company.setObjectName("sidebarPoweredCompany")
        sidebar_layout.addWidget(self.sidebar_powered_by)
        sidebar_layout.addWidget(self.sidebar_powered_name)
        sidebar_layout.addWidget(self.sidebar_powered_company)

        self.nav_followups_btn = QPushButton("Outstanding Follow-ups")
        self.nav_today_btn = QPushButton("Today Follow-ups")
        self.nav_collection_btn = QPushButton("Payment Collection")
        self.nav_tasks_btn = QPushButton("Tasks")
        self.nav_export_btn = QPushButton("Export Data")

        self.nav_followups_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DirHomeIcon))
        self.nav_today_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DialogYesButton))
        self.nav_collection_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DriveHDIcon))
        self.nav_tasks_btn.setIcon(self.style().standardIcon(QApplication.style().SP_FileDialogContentsView))
        self.nav_export_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DialogSaveButton))

        self._sidebar_tab_map = {
            self.nav_followups_btn: 0,
            self.nav_today_btn: 1,
            self.nav_collection_btn: 2,
            self.nav_tasks_btn: 3,
        }

        for nav_btn in (
            self.nav_followups_btn,
            self.nav_today_btn,
            self.nav_collection_btn,
            self.nav_tasks_btn,
            self.nav_export_btn,
        ):
            nav_btn.setProperty("sideNav", "true")
            nav_btn.setProperty("sideNavActive", "false")
            nav_btn.setCursor(Qt.PointingHandCursor)
            nav_btn.setIconSize(QSize(20, 20))
            sidebar_layout.addWidget(nav_btn)

        self.nav_followups_btn.clicked.connect(lambda: self._switch_main_tab(0))
        self.nav_today_btn.clicked.connect(lambda: self._switch_main_tab(1))
        self.nav_collection_btn.clicked.connect(lambda: self._switch_main_tab(2))
        self.nav_tasks_btn.clicked.connect(lambda: self._switch_main_tab(3))
        self.nav_export_btn.clicked.connect(self.export_csv)

        sidebar_layout.addStretch(1)

        self.sidebar_help = QFrame()
        self.sidebar_help.setObjectName("sidebarHelpCard")
        help_layout = QVBoxLayout(self.sidebar_help)
        help_layout.setContentsMargins(10, 10, 10, 10)
        help_layout.setSpacing(4)
        help_layout.addWidget(QLabel("Need Help?"))
        help_layout.addWidget(QLabel("Contact support for assistance."))
        self.help_btn = QPushButton("Contact Support")
        self.help_btn.setProperty("role", "secondary")
        self.help_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DialogHelpButton))
        self.help_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://www.nextgeneng.co.in/")))
        help_layout.addWidget(self.help_btn)
        sidebar_layout.addWidget(self.sidebar_help)

        shell.addWidget(self.sidebar, 0)

        self.content_panel = QWidget()
        self._root_layout = QVBoxLayout(self.content_panel)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setSpacing(10)
        shell.addWidget(self.content_panel, 1)

        # ── Legacy stubs kept so compact/ultra-compact methods don't crash ──────
        self.title_block = QFrame()
        self.title_block.setObjectName("titleBlock")
        self.title_layout = QVBoxLayout(self.title_block)
        self.title_layout.setContentsMargins(0, 0, 0, 0)
        self.top_controls_panel = QFrame()
        self.top_controls_panel.setObjectName("headerControlsPanel")
        self.controls_caption = QLabel("WORKSPACE CONTROLS")
        self.controls_caption.setObjectName("controlsCaption")
        self.action_toolbar = QWidget()
        self.action_toolbar.setObjectName("actionToolbar")
        self.top_controls_grid = QGridLayout(self.action_toolbar)
        self.top_controls_grid.setContentsMargins(0, 0, 0, 0)
        self.company_strip = QFrame()
        self.company_strip.setObjectName("companyStrip")
        self.top_bar = QHBoxLayout()  # kept for ultra-compact compat

        # ── All functional widgets ───────────────────────────────────────────────
        self.company_combo = QComboBox()
        self.company_combo.setObjectName("headerCompanyCombo")
        self.company_label = QLabel("Company")
        self.company_label.setObjectName("companyFieldLabel")

        self.add_company_btn = QPushButton("+ Add / Edit Company")
        self.delete_company_btn = QPushButton("Delete Company")
        self.test_btn = QPushButton("Test Tally Port")
        self.sync_btn = QPushButton("Sync Tally Data")
        self.refresh_btn = RefreshButton()
        self.followup_btn = QPushButton("Open Follow-up")
        self.export_btn = QPushButton("Export CSV")

        self.outstanding_type_combo = QComboBox()
        self.outstanding_type_combo.addItems(["Receivables", "Payables"])
        self.sort_combo = QComboBox()
        self.sort_combo.addItems([
            "Amount - Highest First",
            "Date - Newest First",
            "Date - Oldest First",
            "Alphabetically",
        ])
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search by party, invoice, contact, mobile, address, email")
        self.search_model = QStringListModel(self)
        self.search_completer = QCompleter(self.search_model, self)
        self.search_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.search_completer.setFilterMode(Qt.MatchContains)
        self.search_completer.setCompletionMode(QCompleter.PopupCompletion)
        self.search_edit.setCompleter(self.search_completer)
        self.today_check = QCheckBox("Today only")
        self.due_check = QCheckBox("Due or overdue")
        self.collection_month_label = QLabel("Month")
        self.collection_month_combo = QComboBox()
        self.collection_month_combo.setObjectName("collectionMonthCombo")
        self._populate_collection_month_filter()
        self.collection_month_label.hide()
        self.collection_month_combo.hide()

        self.add_company_btn.setProperty("role", "primary")
        self.delete_company_btn.setProperty("role", "danger")
        self.test_btn.setProperty("role", "secondary")
        self.sync_btn.setProperty("role", "sync")
        self.followup_btn.setProperty("role", "followup")
        self.export_btn.setProperty("role", "success")

        self.add_company_btn.setText("+  Add / Edit Company")
        self.delete_company_btn.setIcon(self.style().standardIcon(QApplication.style().SP_TrashIcon))
        self.test_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DialogApplyButton))
        self.sync_btn.setIcon(self.style().standardIcon(QApplication.style().SP_BrowserReload))
        self.followup_btn.setIcon(self.style().standardIcon(QApplication.style().SP_MediaPlay))
        self.export_btn.setIcon(self.style().standardIcon(QApplication.style().SP_DialogSaveButton))

        for _btn in (
            self.add_company_btn, self.delete_company_btn, self.test_btn,
            self.sync_btn, self.followup_btn, self.export_btn,
        ):
            _btn.setFixedHeight(36)
            _btn.setProperty("toolbarAction", "true")
            _btn.setIconSize(QSize(18, 18))

        self.notification_btn = NotificationBell()
        self.notification_btn.clicked.connect(self._open_notifications_dialog)

        # ── User display widget (top-right avatar + name + role) ─────────────────
        self.user_display_widget = QFrame()
        self.user_display_widget.setObjectName("userDisplayWidget")
        _udl = QHBoxLayout(self.user_display_widget)
        _udl.setContentsMargins(8, 4, 8, 4)
        _udl.setSpacing(8)
        self.user_avatar_label = QLabel("?")
        self.user_avatar_label.setObjectName("userAvatarLabel")
        self.user_avatar_label.setFixedSize(40, 40)
        self.user_avatar_label.setAlignment(Qt.AlignCenter)
        _name_role_w = QWidget()
        _name_role_v = QVBoxLayout(_name_role_w)
        _name_role_v.setContentsMargins(0, 0, 0, 0)
        _name_role_v.setSpacing(0)
        self.user_name_label = QLabel("Guest")
        self.user_name_label.setObjectName("userNameLabel")
        self.user_role_label = QLabel("")
        self.user_role_label.setObjectName("userRoleLabel")
        self.user_role_label.hide()
        _name_role_v.addWidget(self.user_name_label)
        _name_role_v.addWidget(self.user_role_label)
        _udl.addWidget(self.user_avatar_label)
        _udl.addWidget(_name_role_w)

        # ── ROW 1: top header ── company | spacer | search | bell | user ─────────
        top_header = QHBoxLayout()
        top_header.setContentsMargins(0, 0, 0, 0)
        top_header.setSpacing(8)
        top_header.addWidget(self.company_combo, 2)
        top_header.addStretch(1)
        top_header.addWidget(self.search_edit, 3)
        top_header.addWidget(self.refresh_btn)
        top_header.addWidget(self.notification_btn)
        top_header.addWidget(self.user_display_widget)
        self._root_layout.addLayout(top_header)

        # ── ROW 2: action buttons ────────────────────────────────────────────────
        action_bar = QHBoxLayout()
        self.action_bar = action_bar
        action_bar.setContentsMargins(0, 0, 0, 0)
        action_bar.setSpacing(5)
        action_bar.addWidget(self.add_company_btn)
        action_bar.addWidget(self.delete_company_btn)
        action_bar.addWidget(self.test_btn)
        action_bar.addWidget(self.sync_btn)
        action_bar.addWidget(self.followup_btn)
        action_bar.addWidget(self.export_btn)
        action_bar.addStretch(1)
        self._root_layout.addLayout(action_bar)

        self.sync_target_label = QLabel("Current sync target: waiting for manual sync")
        self.sync_target_label.setObjectName("syncTargetLine")
        self.sync_target_label.setWordWrap(True)
        self._root_layout.addWidget(self.sync_target_label)

        # ── ROW 3: filter bar ────────────────────────────────────────────────────
        filter_bar = QHBoxLayout()
        self.filter_bar = filter_bar
        filter_bar.setContentsMargins(0, 0, 0, 0)
        filter_bar.setSpacing(5)
        self.filter_type_label = QLabel("Type")
        self.filter_sort_label = QLabel("Sort")
        filter_bar.addWidget(self.filter_type_label)
        filter_bar.addWidget(self.outstanding_type_combo)
        filter_bar.addWidget(self.filter_sort_label)
        filter_bar.addWidget(self.sort_combo)
        filter_bar.addWidget(self.today_check)
        filter_bar.addWidget(self.due_check)
        filter_bar.addWidget(self.collection_month_label)
        filter_bar.addWidget(self.collection_month_combo)
        filter_bar.addStretch(1)
        self.filters_btn = QPushButton("\u25bc  Filters")
        self.filters_btn.setProperty("role", "secondary")
        self.filters_btn.setIcon(self.style().standardIcon(QApplication.style().SP_FileDialogDetailedView))
        self.filters_btn.setIconSize(QSize(16, 16))
        self.filters_btn.hide()
        self._root_layout.addLayout(filter_bar)

        # ── ROW 4: welcome text (left) + auth card (right) ───────────────────────
        welcome_auth_row = QHBoxLayout()
        welcome_auth_row.setContentsMargins(0, 0, 0, 0)
        welcome_auth_row.setSpacing(10)

        welcome_frame = QFrame()
        welcome_frame.setObjectName("welcomeFrame")
        welcome_vbox = QVBoxLayout(welcome_frame)
        welcome_vbox.setContentsMargins(0, 0, 0, 0)
        welcome_vbox.setSpacing(2)
        self.powered_by_label = QLabel("Welcome back,")
        self.powered_by_label.setObjectName("poweredByLabel")
        self.company_title_label = QLabel("User \U0001f44b")
        self.company_title_label.setObjectName("companyTitle")
        welcome_name_row = QHBoxLayout()
        welcome_name_row.setContentsMargins(0, 0, 0, 0)
        welcome_name_row.setSpacing(6)
        welcome_name_row.addWidget(self.powered_by_label)
        welcome_name_row.addWidget(self.company_title_label)
        welcome_name_row.addStretch(1)
        welcome_vbox.addLayout(welcome_name_row)
        self.app_title_label = QLabel("Here\u2019s what\u2019s happening with your follow-ups today.")
        self.app_title_label.setObjectName("appTitle")
        welcome_vbox.addWidget(self.app_title_label)
        welcome_auth_row.addWidget(welcome_frame, 1)

        # Auth card (right)
        self.auth_panel = QFrame()
        self.auth_panel.setObjectName("userMetricsPanel")
        self.auth_panel.setMinimumWidth(220)
        self.auth_panel.setMaximumWidth(300)
        self.auth_panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        auth_box = QVBoxLayout(self.auth_panel)
        auth_box.setContentsMargins(14, 10, 14, 10)
        auth_box.setSpacing(3)
        self.followup_by_label = QLabel("Follow Up By:")
        self.followup_by_label.setWordWrap(True)
        self.followup_by_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.followup_by_label.setStyleSheet("font-size: 13px; font-weight: 700; color: #374151;")
        self.user_info_label = QLabel()
        self.user_info_label.setWordWrap(True)
        self.user_info_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.user_info_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #111827;")
        self.total_collection_line = QLabel("Total Collection: Rs. 0.00")
        self.collection_goal_line = QLabel("Goal: Rs. 0.00")
        self.collection_delta_line = QLabel("Delta: +Rs. 0.00")
        self.total_collection_line.setWordWrap(True)
        self.collection_goal_line.setWordWrap(True)
        self.collection_delta_line.setWordWrap(True)
        self.total_collection_line.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.collection_goal_line.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.collection_delta_line.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.total_collection_line.setStyleSheet("font-size: 12px; font-weight: 600; color: #0f172a;")
        self.collection_goal_line.setStyleSheet("font-size: 12px; font-weight: 600; color: #0f172a;")
        self.collection_delta_line.setStyleSheet("font-size: 13px; font-weight: 700; color: #15803d;")
        auth_buttons_row = QHBoxLayout()
        self.login_btn = QPushButton("Login")
        self.logout_btn = QPushButton("Logout")
        self.login_btn.setProperty("role", "sync")
        self.logout_btn.setProperty("role", "danger")
        self.login_btn.setFixedSize(72, 28)
        self.logout_btn.setFixedSize(72, 28)
        auth_buttons_row.addStretch(1)
        auth_buttons_row.addWidget(self.login_btn)
        auth_buttons_row.addWidget(self.logout_btn)
        auth_box.addWidget(self.followup_by_label, 0, Qt.AlignRight)
        auth_box.addWidget(self.user_info_label)
        auth_box.addWidget(self.total_collection_line)
        auth_box.addWidget(self.collection_goal_line)
        auth_box.addWidget(self.collection_delta_line)
        auth_box.addLayout(auth_buttons_row)
        welcome_auth_row.addWidget(self.auth_panel, 0, Qt.AlignRight | Qt.AlignTop)
        self._root_layout.addLayout(welcome_auth_row)

        summary = QGridLayout()
        self.summary_layout = summary
        summary.setContentsMargins(0, 0, 0, 0)
        summary.setHorizontalSpacing(8)
        summary.setVerticalSpacing(8)
        parties_card, self.parties_label, self.parties_meta_label = self._summary_card("Parties", "0")
        pending_card, self.pending_label, self.pending_meta_label = self._summary_card("Pending Amount", "Rs. 0.00")
        overdue_card, self.overdue_label, self.overdue_meta_label = self._summary_card("Overdue Amount", "Rs. 0.00")
        today_card, self.today_label, self.today_meta_label = self._summary_card("Today Follow-ups", "0")
        summary.addWidget(parties_card, 0, 0)
        summary.addWidget(pending_card, 0, 1)
        summary.addWidget(overdue_card, 0, 2)
        summary.addWidget(today_card, 0, 3)
        self._root_layout.addLayout(summary)

        self.section_title = QLabel("Outstanding Follow-ups")
        self.section_title.setObjectName("sectionTitle")
        self._root_layout.addWidget(self.section_title)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.outstanding_table = self._make_table()
        self.today_table = self._make_table()
        self.history_table = self._make_table(extra_status=True)
        self.collection_table = self._make_collection_table()
        self.tabs.addTab(self.outstanding_table, "Outstanding Follow-ups")
        self.tabs.addTab(self.today_table, "Today Follow-up")
        self.tabs.addTab(self.collection_table, "Payment Collection")
        self.tasks_tab = self._build_tasks_tab()
        self.tabs.addTab(self.tasks_tab, "Tasks")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBar().hide()

        tabs_container = QWidget()
        tabs_layout = QGridLayout(tabs_container)
        tabs_layout.setContentsMargins(0, 0, 0, 0)
        tabs_layout.addWidget(self.tabs, 0, 0)

        self.sync_overlay = QFrame()
        self.sync_overlay.setObjectName("syncOverlay")
        self.sync_overlay.setMinimumSize(360, 160)
        overlay_layout = QVBoxLayout(self.sync_overlay)
        overlay_layout.setContentsMargins(22, 18, 22, 18)
        overlay_layout.setSpacing(6)

        self.sync_overlay_badge = QLabel("TALLY SYNC")
        self.sync_overlay_badge.setObjectName("syncOverlayBadge")
        self.sync_overlay_badge.setAlignment(Qt.AlignCenter)
        self.sync_overlay_title = QLabel("Syncing Tally data")
        self.sync_overlay_title.setObjectName("syncOverlayTitle")
        self.sync_overlay_title.setAlignment(Qt.AlignCenter)
        self.sync_overlay_subtitle = QLabel("Please wait while the latest follow-up data is loaded.")
        self.sync_overlay_subtitle.setObjectName("syncOverlaySubtitle")
        self.sync_overlay_subtitle.setAlignment(Qt.AlignCenter)
        self.sync_overlay_subtitle.setWordWrap(True)

        overlay_layout.addWidget(self.sync_overlay_badge)
        overlay_layout.addWidget(self.sync_overlay_title)
        overlay_layout.addWidget(self.sync_overlay_subtitle)
        self.sync_overlay.hide()

        tabs_layout.addWidget(self.sync_overlay, 0, 0, Qt.AlignCenter)
        self._root_layout.addWidget(tabs_container, 1)

        self.add_company_btn.clicked.connect(self.open_company_dialog)
        self.delete_company_btn.clicked.connect(self.delete_selected_company)
        self.test_btn.clicked.connect(self.test_selected_company)
        self.sync_btn.clicked.connect(self.sync_selected_company)
        self.refresh_btn.clicked.connect(self.refresh_tables)
        self.followup_btn.clicked.connect(self.open_selected_followup)
        self.export_btn.clicked.connect(self.export_csv)
        self.login_btn.clicked.connect(self.open_login_dialog)
        self.logout_btn.clicked.connect(self.logout_user)
        self.search_edit.textChanged.connect(self.refresh_tables)
        self.search_edit.textEdited.connect(self._show_search_suggestions)
        self.today_check.toggled.connect(self.refresh_tables)
        self.due_check.toggled.connect(self.refresh_tables)
        self.company_combo.currentIndexChanged.connect(self.refresh_tables)
        self.company_combo.currentIndexChanged.connect(self._update_sync_target_banner)
        self.outstanding_type_combo.currentIndexChanged.connect(self.refresh_tables)
        self.sort_combo.currentIndexChanged.connect(self.refresh_tables)
        self.collection_month_combo.currentIndexChanged.connect(self._on_collection_month_changed)
        self.outstanding_table.cellDoubleClicked.connect(lambda *_: self.open_selected_followup())
        self.today_table.cellDoubleClicked.connect(lambda *_: self.open_selected_followup(from_today=True))

        self._sync_sidebar_tab_selection(0)
        self._sync_filter_controls(0)

        self.loading_label = QLabel("")
        self.loading_label.setStyleSheet("color: #2563eb; font-weight: 700; padding-right: 8px;")
        self.statusBar().addPermanentWidget(self.loading_label)

        self._update_user_panel()
        self._update_sync_target_banner()
        self.statusBar().showMessage("Ready")

    def _arrange_top_controls(self, ultra_compact: bool) -> None:
        self._clear_layout(self.top_controls_grid)

        positions = [
            (self.add_company_btn, 0, 0),
            (self.delete_company_btn, 0, 1),
            (self.test_btn, 0, 2),
            (self.sync_btn, 1, 0),
            (self.followup_btn, 1, 1),
            (self.export_btn, 1, 2),
        ]

        for idx in range(3):
            self.top_controls_grid.setColumnStretch(idx, 0)

        for button, row, column in positions:
            self.top_controls_grid.addWidget(button, row, column, Qt.AlignCenter)

        if ultra_compact:
            self.top_controls_grid.setHorizontalSpacing(4)
            self.top_controls_grid.setVerticalSpacing(4)
        else:
            self.top_controls_grid.setHorizontalSpacing(10)
            self.top_controls_grid.setVerticalSpacing(8)

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            child_layout = item.layout()
            if child_layout is not None:
                self._clear_layout(child_layout)

    def _start_header_intro_animation(self) -> None:
        widgets = [self.title_block, self.top_controls_panel, self.auth_panel]
        self._header_intro_effects = []
        group = QParallelAnimationGroup(self)

        for index, widget in enumerate(widgets):
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(0.0)
            widget.setGraphicsEffect(effect)
            self._header_intro_effects.append(effect)

            sequence = QSequentialAnimationGroup(group)
            sequence.addAnimation(QPauseAnimation(80 * index))

            animation = QPropertyAnimation(effect, b"opacity", sequence)
            animation.setDuration(260)
            animation.setStartValue(0.0)
            animation.setEndValue(1.0)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            sequence.addAnimation(animation)
            group.addAnimation(sequence)

        group.finished.connect(self._clear_header_intro_effects)
        self._header_intro_group = group
        group.start()

    def _clear_header_intro_effects(self) -> None:
        for widget in (self.title_block, self.top_controls_panel, self.auth_panel):
            widget.setGraphicsEffect(None)
        self._header_intro_effects = []

    def _build_tasks_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(8)

        form = QGridLayout()
        self.task_id_label = QLabel("New")
        self.task_title = QLineEdit()
        self.task_title.setPlaceholderText("Task title")
        self.task_desc = QTextEdit()
        self.task_desc.setPlaceholderText("Task description")
        self.task_desc.setFixedHeight(64)
        self.task_comment = QTextEdit()
        self.task_comment.setPlaceholderText("Status note/comment to send back")
        self.task_comment.setFixedHeight(56)
        self.task_assignee = QComboBox()
        self.task_company = QComboBox()
        self.task_party = QLineEdit()
        self.task_party.setPlaceholderText("Party name(s)")
        self.task_due_date = QDateEdit(QDate.currentDate())
        self.task_due_date.setCalendarPopup(True)
        self.task_due_date.setDisplayFormat("dd-MM-yyyy")
        self.task_priority = QComboBox()
        self.task_priority.addItems(["Low", "Medium", "High", "Critical"])
        self.task_status = QComboBox()
        self.task_status.addItems(["Open", "In Progress", "Blocked", "Done", "Cancelled"])

        save_btn = QPushButton("Save Task")
        clear_btn = QPushButton("Clear")
        delete_btn = QPushButton("Delete")
        save_btn.clicked.connect(self.save_task)
        clear_btn.clicked.connect(self.clear_task_form)
        delete_btn.clicked.connect(self.delete_task)

        form.addWidget(QLabel("Task Id"), 0, 0)
        form.addWidget(self.task_id_label, 0, 1)
        form.addWidget(QLabel("Title"), 0, 2)
        form.addWidget(self.task_title, 0, 3)
        form.addWidget(QLabel("Assign To"), 1, 0)
        form.addWidget(self.task_assignee, 1, 1)
        form.addWidget(QLabel("Company"), 1, 2)
        form.addWidget(self.task_company, 1, 3)
        form.addWidget(QLabel("Party"), 2, 0)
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

        actions = QHBoxLayout()
        actions.addWidget(save_btn)
        actions.addWidget(clear_btn)
        actions.addWidget(delete_btn)
        actions.addStretch(1)
        form.addLayout(actions, 6, 0, 1, 4)
        layout.addLayout(form)

        filter_row = QHBoxLayout()
        self.task_status_filter = QComboBox()
        self.task_priority_filter = QComboBox()
        self.task_search = QLineEdit()
        self.task_status_filter.addItems(["All", "Open", "In Progress", "Blocked", "Done", "Cancelled"])
        self.task_priority_filter.addItems(["All", "Low", "Medium", "High", "Critical"])
        self.task_search.setPlaceholderText("Search title, description, company, party")
        self.task_status_filter.currentIndexChanged.connect(self.refresh_tasks)
        self.task_priority_filter.currentIndexChanged.connect(self.refresh_tasks)
        self.task_search.textChanged.connect(self.refresh_tasks)
        filter_row.addWidget(self.task_status_filter)
        filter_row.addWidget(self.task_priority_filter)
        filter_row.addWidget(self.task_search, 1)
        layout.addLayout(filter_row)

        self.tasks_table = QTableWidget(0, 11)
        self.tasks_table.setHorizontalHeaderLabels(
            [
                "Title",
            "Description",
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
        self.tasks_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.tasks_table.setMinimumHeight(320)
        self.tasks_table.cellDoubleClicked.connect(self.load_selected_task)
        layout.addWidget(self.tasks_table)
        scroll.setWidget(page)
        return scroll

    def _task_actor_username(self) -> str:
        if not self.current_user:
            return ""
        return str(self.current_user.get("username", "") or "").strip()

    def _task_actor_name(self) -> str:
        if not self.current_user:
            return ""
        return str(self.current_user.get("name", "") or "").strip()

    def _task_can_edit(self, row: dict) -> bool:
        if not self.current_user:
            return False
        role = str(self.current_user.get("role", "user") or "user").strip().lower()
        if role == "admin":
            return True
        actor_username = self._task_actor_username().casefold()
        actor_name = self._task_actor_name().casefold()
        created_by = str(row.get("created_by", "") or "").strip().casefold()
        assigned_user = str(row.get("assigned_user", "") or "").strip().casefold()
        return actor_username in {created_by, assigned_user} or actor_name in {assigned_user}

    def _refresh_task_users(self) -> None:
        users = [row for row in self.db.get_admin_users() if int(row.get("is_active", 1) or 0)]
        current = self.task_assignee.currentText().strip()
        self.task_assignee.blockSignals(True)
        self.task_assignee.clear()
        for row in users:
            name = str(row.get("name", "") or "").strip()
            if name:
                self.task_assignee.addItem(name)
        if self.task_assignee.count() == 0 and self._task_actor_name():
            self.task_assignee.addItem(self._task_actor_name())
        idx = self.task_assignee.findText(current)
        if idx >= 0:
            self.task_assignee.setCurrentIndex(idx)
        elif self._task_actor_name():
            actor_idx = self.task_assignee.findText(self._task_actor_name())
            self.task_assignee.setCurrentIndex(actor_idx if actor_idx >= 0 else 0)
        self.task_assignee.blockSignals(False)

        company_current = self.task_company.currentText().strip()
        self.task_company.blockSignals(True)
        self.task_company.clear()
        self.task_company.addItem("")
        for company in self._visible_companies():
            name = str(company.get("name", "") or "").strip()
            if name:
                self.task_company.addItem(name)
        company_idx = self.task_company.findText(company_current)
        self.task_company.setCurrentIndex(company_idx if company_idx >= 0 else 0)
        self.task_company.blockSignals(False)

    def _set_loading_state(self, active: bool, message: str = "") -> None:
        controls = [
            self.company_combo,
            self.add_company_btn,
            self.delete_company_btn,
            self.test_btn,
            self.sync_btn,
            self.refresh_btn,
            self.followup_btn,
            self.export_btn,
            self.outstanding_type_combo,
            self.sort_combo,
            self.search_edit,
            self.today_check,
            self.due_check,
        ]
        for widget in controls:
            widget.setEnabled(not active)

        if active:
            self._loading_base_text = message or "Loading"
            self._loading_step = 0
            self.sync_btn.setText("Syncing...")
            self.sync_overlay_title.setText(self._loading_base_text)
            self.sync_overlay_subtitle.setText("Please wait while the latest follow-up data is loaded.")
            self.sync_overlay.show()
            self.sync_overlay.raise_()
            self.loading_label.setText(f"{self._loading_base_text}   ")
            self.loading_timer.start(180)
            self.statusBar().showMessage(self._loading_base_text)
            QApplication.processEvents()
        else:
            self.loading_timer.stop()
            self.loading_label.setText("")
            self.sync_btn.setText(self._sync_btn_default_text)
            self.sync_overlay.hide()

    def _animate_loading_status(self) -> None:
        frames = ["●○○", "○●○", "○○●", "○●○"]
        frame = frames[self._loading_step % len(frames)]
        self.loading_label.setText(f"{frame} {self._loading_base_text}")
        self.sync_overlay_title.setText(f"{self._loading_base_text}  {frame}")
        self._loading_step += 1

    def _summary_card(self, title: str, value: str) -> tuple[QFrame, QLabel, QLabel]:
        accent_map = {
            "Parties": ("blue", "\U0001f465", "Total Parties"),
            "Pending Amount": ("amber", "\U0001f4bc", "Total Pending"),
            "Overdue Amount": ("red", "\U0001f6cd", "Total Overdue"),
            "Today Follow-ups": ("green", "\U0001f4c5", "Due Today"),
        }
        accent, icon_text, meta = accent_map.get(title, ("blue", "\U0001f4ca", ""))
        frame = QFrame()
        frame.setObjectName("summaryCard")
        frame.setProperty("accent", accent)
        frame.setFrameShape(QFrame.StyledPanel)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(8)

        icon_label = QLabel(icon_text)
        icon_label.setProperty("cardRole", "icon")
        icon_label.setAlignment(Qt.AlignCenter)
        icon_label.setFixedSize(38, 38)
        icon_label.setProperty("accent", accent)
        layout.addWidget(icon_label, 0, Qt.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        title_label = QLabel(title)
        title_label.setProperty("cardRole", "title")
        text_col.addWidget(title_label)
        label = QLabel(value)
        label.setProperty("cardRole", "value")
        text_col.addWidget(label)
        meta_label = QLabel(meta)
        meta_label.setProperty("cardRole", "meta")
        meta_label.setStyleSheet("font-size: 11px; color: #6b7280;")
        text_col.addWidget(meta_label)
        layout.addLayout(text_col, 1)
        return frame, label, meta_label

    def _make_collection_table(self) -> QTableWidget:
        columns = [
            "Sl No",
            "Receipt Date",
            "Party Name",
            "Voucher Type",
            "Voucher No",
            "Amount Collected",
            "Narration",
        ]
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setWordWrap(False)
        header = table.horizontalHeader()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(30)
        return table

    def _make_table(self, extra_status: bool = False) -> QTableWidget:
        columns = [
            "Sr No",
            "Party Name",
            "Invoice No",
            "Invoice Date",
            "Followup By",
            "Contact Person",
            "Mobile No",
            "Other Contacts",
            "Today Receipt",
            "Pending Amount",
            "Over Due Amount",
            "Due Date",
            "Credit Period",
            "Overdue Days",
            "Previous Follow up Remarks",
            "Followup Remarks",
            "Next Follow Up",
            "Time",
            "Status",
        ]
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setWordWrap(True)
        table.setTextElideMode(Qt.ElideNone)
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setSectionResizeMode(12, QHeaderView.Interactive)
        header.setSectionResizeMode(13, QHeaderView.Interactive)
        table.verticalHeader().setVisible(False)
        for col in (4, 5, 6, 7):
            table.setColumnHidden(col, True)
        return table

    def _format_date_display(self, value: str) -> str:
        text = str(value or "").strip()
        if not text:
            return ""

        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(text, fmt).strftime("%d-%m-%Y")
            except ValueError:
                continue
        return text

    @staticmethod
    def _parse_date_value(value: str | None) -> date | None:
        text = str(value or "").strip()
        if not text:
            return None

        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    @classmethod
    def _effective_overdue_days(cls, item: dict) -> int:
        overdue_days = int(item.get("overdue_days", 0) or 0)
        due_date_value = cls._parse_date_value(item.get("due_date", ""))
        if due_date_value:
            overdue_days = max(overdue_days, max((date.today() - due_date_value).days, 0))
        return overdue_days

    @classmethod
    def _is_row_overdue(cls, item: dict) -> bool:
        return cls._effective_overdue_days(item) > 0

    @classmethod
    def _display_overdue_amount(cls, item: dict) -> str:
        overdue_days = cls._effective_overdue_days(item)
        if overdue_days <= 1:
            return ""
        amount = float(item.get("pending_amount", 0) or 0)
        if amount <= 0:
            return ""
        return f"{amount:,.2f}"

    @classmethod
    def _display_overdue_days(cls, item: dict) -> str:
        days = cls._effective_overdue_days(item)
        if days <= 0:
            return ""
        return str(days)

    @staticmethod
    def _display_list_text(value: str | None) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        items = [item.strip() for item in re.split(r"[\r\n,;|]+", text) if item.strip()]
        unique_items: list[str] = []
        for item in items:
            if item not in unique_items:
                unique_items.append(item)
        return "\n".join(unique_items) if unique_items else text

    @classmethod
    def _display_primary_text(cls, value: str | None) -> str:
        text = cls._display_list_text(value)
        return text.splitlines()[0].strip() if text.strip() else ""

    @staticmethod
    def _resolve_followup_by_value(item: dict, current_user: dict | None = None) -> str:
        saved_name = str(item.get("followup_by", "") or "").strip()
        if saved_name:
            return saved_name
        return str((current_user or {}).get("name", "") or "").strip()

    @classmethod
    def _display_previous_remarks(cls, item: dict) -> str:
        previous_remarks = str(item.get("payment_remarks", "") or "").strip()
        current_followup_remarks = str(item.get("followup_remarks", "") or "").strip()
        next_followup_date = cls._parse_date_value(item.get("next_followup_date", ""))

        # Treat past-due remarks as rolled, but keep same-day remarks visible in Follow-up Remarks.
        if current_followup_remarks and next_followup_date and next_followup_date < date.today():
            return current_followup_remarks
        return previous_remarks

    @classmethod
    def _display_current_followup_remarks(cls, item: dict) -> str:
        current_followup_remarks = str(item.get("followup_remarks", "") or "").strip()
        next_followup_date = cls._parse_date_value(item.get("next_followup_date", ""))

        if current_followup_remarks and next_followup_date and next_followup_date < date.today():
            return ""
        return current_followup_remarks

    @staticmethod
    def _prepare_grouped_rows(rows: list[dict]) -> list[dict]:
        grouped: dict[tuple[str, str], list[dict]] = {}
        group_order: list[tuple[str, str]] = []

        for item in rows:
            row = dict(item)
            key = (
                str(row.get("company_name", "") or "").strip().casefold(),
                str(row.get("party_name", "") or "").strip().casefold(),
            )
            if key not in grouped:
                grouped[key] = []
                group_order.append(key)
            grouped[key].append(row)

        prepared: list[dict] = []
        serial_no = 0
        for key in group_order:
            serial_no += 1
            group = grouped[key]
            group_size = len(group)
            for index, row in enumerate(group):
                row["_display_sr_no"] = serial_no if index == 0 else ""
                row["_display_party_name"] = row.get("party_name", "") if index == 0 else ""
                row["_display_company_name"] = row.get("company_name", "") if index == 0 else ""
                row["_display_contact_person"] = row.get("contact_person", "") if index == 0 else ""
                row["_display_mobile_no"] = row.get("mobile_no", "") if index == 0 else ""
                row["_display_other_contacts"] = row.get("other_contacts", "") if index == 0 else ""
                row["_group_size"] = group_size if index == 0 else 0
                prepared.append(row)
        return prepared

    @staticmethod
    def _build_search_suggestions(company_names: list[str], rows: list[dict]) -> list[str]:
        suggestions: list[str] = []
        for name in company_names:
            cleaned = str(name or "").strip()
            if cleaned and cleaned not in suggestions:
                suggestions.append(cleaned)
        for row in rows:
            cleaned = str(row.get("party_name", "") or "").strip()
            if cleaned and cleaned not in suggestions:
                suggestions.append(cleaned)
        return sorted(suggestions, key=str.casefold)

    def _update_search_suggestions(self) -> None:
        company_names = [company.get("name", "") for company in self._visible_companies()]
        try:
            rows = self.db.get_dashboard_rows(company_name="All Companies", outstanding_type="All Outstandings")
        except Exception:
            rows = []
        self.search_model.setStringList(self._build_search_suggestions(company_names, rows))

    def _show_search_suggestions(self, _text: str) -> None:
        if self.search_edit.text().strip():
            self.search_completer.complete()

    def _visible_companies(self) -> list[dict]:
        try:
            companies = self.db.get_companies()
        except Exception:
            return []
        real_companies = [company for company in companies if company.get("name") != "Demo Company"]
        return real_companies or companies

    def load_companies(self) -> None:
        self.company_combo.blockSignals(True)
        current = self.company_combo.currentText()
        self.company_combo.clear()
        self.company_combo.addItem("All Companies")
        for company in self._visible_companies():
            self.company_combo.addItem(company["name"])
        if current:
            idx = self.company_combo.findText(current)
            self.company_combo.setCurrentIndex(max(0, idx))
        elif self.company_combo.count() > 1:
            self.company_combo.setCurrentIndex(1)
        self.company_combo.blockSignals(False)
        self._update_search_suggestions()
        self._update_sync_target_banner()
        if hasattr(self, "task_company"):
            self._refresh_task_users()

    @staticmethod
    def _format_company_sync_target(company: dict | None) -> str:
        if not company:
            return "Current sync target: select a company to view its last locked endpoint."
        company_name = str(company.get("name", "") or "").strip() or "Selected company"
        base_url = str(company.get("last_sync_base_url", "") or "").strip()
        target_label = str(company.get("last_sync_target", "") or "").strip()
        synced_at = str(company.get("last_sync_at", "") or "").strip()
        if base_url:
            message = f"Current sync target for {company_name}: {base_url}"
            if synced_at:
                message += f" | Last successful sync: {synced_at}"
            return message
        if target_label:
            message = f"Current sync target for {company_name}: {target_label}"
            if synced_at:
                message += f" | Last successful sync: {synced_at}"
            return message
        return f"Current sync target for {company_name}: not synced yet from this device."

    def _update_sync_target_banner(self) -> None:
        if getattr(self, "_active_sync_target_url", ""):
            company_name = self._active_sync_company or "selected company"
            self.sync_target_label.setText(
                f"Locked sync target for {company_name}: {self._active_sync_target_url}"
            )
            return

        current = self.current_company()
        if current == "All Companies":
            self.sync_target_label.setText("Current sync target: select a company to view its last locked endpoint.")
            return

        company = self.db.get_company(current) or {}
        self.sync_target_label.setText(self._format_company_sync_target(company))

    def current_company(self) -> str:
        return self.company_combo.currentText() or "All Companies"

    def current_outstanding_type(self) -> str:
        return self.outstanding_type_combo.currentText() or "Receivables"

    def current_sort_option(self) -> str:
        return self.sort_combo.currentText() or "Amount - Highest First"

    def delete_selected_company(self) -> None:
        selected = self.current_company()
        if selected == "All Companies":
            QMessageBox.information(self, "Choose company", "Please select a specific company to delete.")
            return

        answer = QMessageBox.question(
            self,
            "Delete company",
            f"Delete {selected} and all its synced follow-up data?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self.db.delete_company(selected)
        self.load_companies()
        self.refresh_tables()
        self.statusBar().showMessage(f"Deleted company: {selected}")

    def test_selected_company(self) -> None:
        selected = self.current_company()
        if selected == "All Companies":
            QMessageBox.information(self, "Choose company", "Please select a specific company to test.")
            return

        company = self.db.get_company(selected) or {}
        ok, message = self.odbc.test_connection(
            company.get("connection_string", ""),
            company.get("custom_query", "") or None,
        )
        if ok:
            QMessageBox.information(self, "Tally connection test", message)
        else:
            QMessageBox.warning(self, "Tally connection test", message)

    def sync_selected_company(self, initial: bool = False) -> None:
        if self._sync_thread and self._sync_thread.isRunning():
            return

        selected = self.current_company()
        companies = self._visible_companies()
        if selected == "All Companies":
            targets = companies
        else:
            targets = [item for item in companies if item["name"] == selected]

        self._set_loading_state(True, "Syncing Tally data")
        self._sync_thread = QThread(self)
        self._sync_worker = SyncWorker(self.odbc, self.db, targets, initial=initial)
        self._sync_worker.moveToThread(self._sync_thread)
        self._sync_thread.started.connect(self._sync_worker.run)
        self._sync_worker.progress.connect(self._handle_sync_progress)
        self._sync_worker.finished.connect(self._handle_sync_finished)
        self._sync_worker.failed.connect(self._handle_sync_failed)
        self._sync_worker.finished.connect(self._sync_thread.quit)
        self._sync_worker.failed.connect(self._sync_thread.quit)
        self._sync_thread.finished.connect(self._clear_sync_worker)
        self._sync_thread.finished.connect(self._sync_thread.deleteLater)
        self._sync_thread.start()

    def _handle_sync_progress(self, message: str, company_name: str, target_url: str) -> None:
        self._active_sync_company = company_name
        self._active_sync_target_url = target_url
        self._loading_base_text = message or "Syncing Tally data"
        self.sync_overlay_subtitle.setText(f"Fetching live outstanding entries from {target_url}.")
        self._update_sync_target_banner()
        self.statusBar().showMessage(self._loading_base_text)

    def _handle_sync_finished(self, total: int, warnings: list[str], initial: bool, sync_targets: dict[str, dict[str, str]]) -> None:
        self._active_sync_company = ""
        self._active_sync_target_url = ""
        self.load_companies()
        if total or not initial:
            self.refresh_tables()
        if warnings and not initial:
            QMessageBox.information(self, "Sync information", "\n\n".join(warnings))
        self._set_loading_state(False)
        self._update_sync_target_banner()
        self.statusBar().showMessage(f"Sync complete. {total} rows refreshed.")

    def _handle_sync_failed(self, message: str) -> None:
        self._active_sync_company = ""
        self._active_sync_target_url = ""
        self._set_loading_state(False)
        self._update_sync_target_banner()
        self.statusBar().showMessage("Sync failed.")
        QMessageBox.warning(self, "Sync failed", message or "An unexpected error occurred while syncing Tally data.")

    def _clear_sync_worker(self) -> None:
        if self._sync_worker is not None:
            self._sync_worker.deleteLater()
        self._sync_worker = None
        self._sync_thread = None

    def _stop_sync_thread(self) -> None:
        thread = self._sync_thread
        if thread is None:
            return
        if thread.isRunning():
            thread.requestInterruption()
            thread.quit()
            if not thread.wait(3000):
                thread.terminate()
                thread.wait(1000)
        self._sync_worker = None
        self._sync_thread = None

    def closeEvent(self, event) -> None:
        self.notifications_timer.stop()
        self.loading_timer.stop()
        self._stop_sync_thread()
        super().closeEvent(event)

    @staticmethod
    def _sort_date_value(item: dict) -> datetime:
        for key in ("invoice_date", "due_date", "next_followup_date"):
            raw = str(item.get(key, "") or "").strip()
            if not raw:
                continue
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
                try:
                    return datetime.strptime(raw, fmt)
                except ValueError:
                    continue
        return datetime.min

    @staticmethod
    def _sort_rows(rows: list[dict], sort_option: str) -> list[dict]:
        items = list(rows)
        option = str(sort_option or "").strip()

        if option == "Date - Newest First":
            return sorted(items, key=MainWindow._sort_date_value, reverse=True)
        if option == "Date - Oldest First":
            return sorted(items, key=MainWindow._sort_date_value)
        if option == "Alphabetically":
            return sorted(items, key=lambda item: str(item.get("party_name", "") or "").casefold())
        return sorted(items, key=lambda item: float(item.get("pending_amount", 0) or 0), reverse=True)

    @staticmethod
    def _calculate_party_totals(rows: list[dict], target_row: dict) -> dict[str, float]:
        target_company = str(target_row.get("company_name", "") or "").strip().casefold()
        target_party = str(target_row.get("party_name", "") or "").strip().casefold()
        target_type = str(target_row.get("outstanding_type", "") or "").strip().casefold()

        pending_total = 0.0
        overdue_total = 0.0
        for item in rows:
            if str(item.get("company_name", "") or "").strip().casefold() != target_company:
                continue
            if str(item.get("party_name", "") or "").strip().casefold() != target_party:
                continue
            if target_type and str(item.get("outstanding_type", "") or "").strip().casefold() not in {"", target_type}:
                continue
            pending_total += float(item.get("pending_amount", 0) or 0)
            overdue_total += float(item.get("overdue_amount", 0) or 0)

        if pending_total <= 0 and overdue_total <= 0:
            pending_total = float(target_row.get("pending_amount", 0) or 0)
            overdue_total = float(target_row.get("overdue_amount", 0) or 0)

        return {
            "pending_amount": pending_total,
            "overdue_amount": overdue_total,
        }

    def refresh_tables(self) -> None:
        try:
            company = self.current_company()
            outstanding_type = self.current_outstanding_type()
            sort_option = self.current_sort_option()
            search_text = self.search_edit.text().strip()
            today_only = self.today_check.isChecked()
            due_only = self.due_check.isChecked()

            assigned_parties: list[str] | None = None
            assigned_party_scopes: list[tuple[str, str]] | None = None
            user_id = 0
            if self.current_user:
                user_id = int(self.current_user.get("id", 0) or 0)
                if user_id:
                    self.db.set_user_dashboard_state(
                        user_id,
                        company_name=company,
                        outstanding_type=outstanding_type,
                        today_only=today_only,
                        due_only=due_only,
                        search_text=search_text,
                    )
                    _parties = self.db.get_user_assigned_parties(user_id)
                    if _parties:
                        assigned_parties = _parties
                    _scopes = self.db.get_user_assigned_party_scopes(user_id)
                    if _scopes:
                        assigned_party_scopes = _scopes

            rows = self.db.get_dashboard_rows(
                company_name=company,
                today_only=today_only,
                due_only=due_only,
                search_text=search_text,
                outstanding_type=outstanding_type,
                assigned_parties=assigned_parties,
                assigned_party_scopes=assigned_party_scopes,
            )
            today_rows = self.db.get_dashboard_rows(
                company_name=company,
                today_only=True,
                search_text=search_text,
                outstanding_type=outstanding_type,
                assigned_parties=assigned_parties,
                assigned_party_scopes=assigned_party_scopes,
            )
            rows = self._sort_rows(rows, sort_option)
            today_rows = self._sort_rows(today_rows, sort_option)
            summary = self.db.get_summary(
                company,
                outstanding_type=outstanding_type,
                today_only=today_only,
                due_only=due_only,
                search_text=search_text,
                assigned_parties=assigned_parties,
                assigned_party_scopes=assigned_party_scopes,
            )
            total_company_summary = self.db.get_summary(
                company,
                outstanding_type=outstanding_type,
            )
            self.parties_label.setText(str(summary.get("parties", 0)))
            self.pending_label.setText(f"Rs. {float(summary.get('pending', 0)) :,.2f}")
            self.overdue_label.setText(f"Rs. {float(summary.get('overdue', 0)) :,.2f}")
            self.today_label.setText(str(summary.get("today_followups", 0)))
            self.parties_meta_label.setText(
                f"Assigned {int(summary.get('parties', 0) or 0)} / Total {int(total_company_summary.get('parties', 0) or 0)}"
            )
            self.pending_meta_label.setText(
                f"Assigned Rs. {float(summary.get('pending', 0) or 0):,.2f} / Total Rs. {float(total_company_summary.get('pending', 0) or 0):,.2f}"
            )
            self.overdue_meta_label.setText(
                f"Assigned Rs. {float(summary.get('overdue', 0) or 0):,.2f} / Total Rs. {float(total_company_summary.get('overdue', 0) or 0):,.2f}"
            )
            self.today_meta_label.setText(
                f"Assigned {int(summary.get('today_followups', 0) or 0)} / Total {int(total_company_summary.get('today_followups', 0) or 0)}"
            )

            self._update_search_suggestions()
            self._fill_table(self.outstanding_table, rows)
            self._fill_table(self.today_table, today_rows)
            if self.tabs.currentIndex() == 2:
                self.refresh_collection_table()
            self.refresh_tasks()
            self._refresh_notifications()
        except Exception as exc:
            self.statusBar().showMessage(f"Dashboard refresh delayed: {exc}")

    def notify_update_event(self, message: str) -> None:
        text = str(message or "").strip()
        if not text:
            return
        timestamp = datetime.now().strftime("%d-%m-%Y %I:%M %p")
        self._update_notifications.insert(0, f"Update: {text} ({timestamp})")
        self._update_notifications = self._update_notifications[:15]
        self._refresh_notifications()

    def _refresh_notifications(self) -> None:
        notifications: list[dict[str, str]] = []
        now_text = datetime.now().strftime("%d-%m-%Y %I:%M %p")
        unread_count = 0
        if self.current_user and hasattr(self, "tasks_table"):
            try:
                self.refresh_tasks()
            except Exception as exc:
                self.statusBar().showMessage(f"Task refresh delayed: {exc}")
        if self.current_user:
            try:
                assigned = self.db.get_user_assignments(
                    name=str(self.current_user.get("name", "") or "").strip(),
                    username=str(self.current_user.get("username", "") or "").strip(),
                    limit=20,
                )
            except Exception as exc:
                assigned = []
                self.statusBar().showMessage(f"Assignments refresh delayed: {exc}")
            for task in assigned:
                title = str(task.get("title", "") or "").strip() or "Untitled task"
                company = str(task.get("company_name", "") or "").strip()
                party = str(task.get("party_name", "") or "").strip()
                creator = str(task.get("created_by", "") or "").strip() or "admin"
                due = str(task.get("due_date", "") or "").strip()
                details = f"Assignment: {title}"
                if company:
                    details += f" | {company}"
                if party:
                    details += f" | {party}"
                details += f" | by {creator}"
                if due:
                    details += f" | due {due}"
                notifications.append(
                    {
                        "at": now_text,
                        "type": "Assignment",
                        "status": str(task.get("status", "") or ""),
                        "message": details,
                    }
                )

            try:
                updates = self.db.get_task_notifications(
                    name=str(self.current_user.get("name", "") or "").strip(),
                    username=str(self.current_user.get("username", "") or "").strip(),
                    limit=25,
                )
            except Exception as exc:
                updates = []
                self.statusBar().showMessage(f"Notifications refresh delayed: {exc}")
            for item in updates:
                stamp = str(item.get("created_at", "") or "").strip()
                at_text = stamp if stamp else now_text
                if int(item.get("is_read", 0) or 0) == 0:
                    unread_count += 1
                task_id = int(item.get("task_id", 0) or 0)
                try:
                    task_row = self.db.get_task(task_id) if task_id else {}
                except Exception:
                    task_row = {}
                notifications.append(
                    {
                        "at": at_text,
                        "type": "Task Update",
                        "status": str((task_row or {}).get("status", "") or ""),
                        "message": str(item.get("message", "") or ""),
                    }
                )

        for message in self._update_notifications:
            notifications.append({"at": now_text, "type": "System", "status": "", "message": message})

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
        if not self.current_user:
            return
        updated = self.db.mark_task_notifications_read(
            name=str(self.current_user.get("name", "") or "").strip(),
            username=str(self.current_user.get("username", "") or "").strip(),
        )
        self._refresh_notifications()
        self.statusBar().showMessage(f"Marked {updated} notifications as read")

    def _clear_notifications(self) -> None:
        if not self.current_user:
            return
        deleted = self.db.clear_task_notifications(
            name=str(self.current_user.get("name", "") or "").strip(),
            username=str(self.current_user.get("username", "") or "").strip(),
        )
        self._refresh_notifications()
        self.statusBar().showMessage(f"Cleared {deleted} notifications")

    def save_task(self) -> None:
        if not self.current_user:
            QMessageBox.information(self, "Login required", "Please login before creating or updating tasks.")
            return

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
            if payload["id"]:
                row = self.db.get_task(payload["id"]) or {}
                if row and not self._task_can_edit(row):
                    QMessageBox.warning(self, "Permission denied", "You can only edit your assigned or created tasks.")
                    return
            self.db.save_task(payload, actor_username=self._task_actor_username())
            self.clear_task_form()
            self.refresh_tasks()
            self._refresh_notifications()
            self.statusBar().showMessage("Task saved")
        except ValueError as exc:
            QMessageBox.warning(self, "Save task", str(exc))

    def clear_task_form(self) -> None:
        self.task_id_label.setText("New")
        self.task_title.clear()
        self.task_desc.clear()
        self.task_comment.clear()
        self.task_party.clear()
        self.task_due_date.setDate(QDate.currentDate())
        self.task_priority.setCurrentText("Medium")
        self.task_status.setCurrentText("Open")
        self._refresh_task_users()

    def refresh_tasks(self) -> None:
        if not hasattr(self, "tasks_table"):
            return
        if not self.current_user:
            self.tasks_table.setRowCount(0)
            return

        try:
            rows = self.db.get_user_tasks(
                name=self._task_actor_name(),
                username=self._task_actor_username(),
                status=self.task_status_filter.currentText().strip(),
                priority=self.task_priority_filter.currentText().strip(),
                search_text=self.task_search.text().strip(),
            )
        except Exception as exc:
            self.tasks_table.setRowCount(0)
            self.statusBar().showMessage(f"Tasks refresh failed: {exc}")
            return
        table = self.tasks_table
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [
                row.get("title", ""),
                row.get("description", ""),
                row.get("assigned_user", ""),
                row.get("company_name", ""),
                row.get("party_name", ""),
                row.get("due_date", ""),
                row.get("priority", ""),
                row.get("status", ""),
                row.get("task_comment", ""),
                row.get("created_by", ""),
                str(row.get("updated_at", "") or ""),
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
        row = self.db.get_task(int(task_id_text)) or {}
        if row and not self._task_can_edit(row):
            QMessageBox.warning(self, "Permission denied", "You can only delete your assigned or created tasks.")
            return
        if QMessageBox.question(
            self,
            "Delete task",
            f"Delete task {task_id_text}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.db.delete_task(int(task_id_text), actor_username=self._task_actor_username())
        self.clear_task_form()
        self.refresh_tasks()
        self._refresh_notifications()

    def _fill_table(self, table: QTableWidget, rows: list[dict]) -> None:
        display_rows = self._prepare_grouped_rows(rows)
        table.clearSpans()
        table.clearContents()
        table.setRowCount(len(display_rows))
        for row_idx, item in enumerate(display_rows):
            values = [
                item.get("_display_sr_no", row_idx + 1),
                item.get("_display_party_name", item.get("party_name", "")),
                item.get("invoice_number", ""),
                self._format_date_display(item.get("invoice_date", "")),
                self._resolve_followup_by_value(item, self.current_user),
                self._display_primary_text(item.get("_display_contact_person", item.get("contact_person", ""))),
                self._display_primary_text(item.get("_display_mobile_no", item.get("mobile_no", ""))),
                item.get("_display_other_contacts", item.get("other_contacts", "")),
                f"{float(item.get('today_receipt', 0) or 0):,.2f}",
                f"{float(item.get('pending_amount', 0) or 0):,.2f}",
                self._display_overdue_amount(item),
                self._format_date_display(item.get("due_date", "")),
                item.get("credit_period", ""),
                self._display_overdue_days(item),
                self._display_previous_remarks(item),
                self._display_current_followup_remarks(item),
                self._format_date_display(item.get("next_followup_date", "")),
                item.get("next_followup_time", ""),
                item.get("status", "Pending"),
            ]
            for col_idx, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)
                if col_idx == 0:
                    cell.setData(Qt.UserRole, item)
                table.setItem(row_idx, col_idx, cell)

            # Span the Other Contacts cell (col 7) across all invoice rows of this party
            group_size = item.get("_group_size", 0)
            if group_size > 1:
                table.setSpan(row_idx, 7, group_size, 1)

            overdue = float(item.get("pending_amount", 0) or 0)
            if overdue > 0 and self._is_row_overdue(item):
                for col in (10, 13):  # Over Due Amount, Overdue Days (shifted +1)
                    cell = table.item(row_idx, col)
                    if cell:
                        cell.setBackground(QColor("#fde68a"))
                        cell.setForeground(QColor("#1f2937"))

        table.resizeColumnsToContents()
        table.setColumnWidth(1, max(table.columnWidth(1), 260))
        table.setColumnWidth(2, max(table.columnWidth(2), 150))
        table.setColumnWidth(6, max(table.columnWidth(6), 120))
        table.setColumnWidth(7, max(table.columnWidth(7), 200))  # Other Contacts
        table.setColumnWidth(11, max(table.columnWidth(11), 120))
        table.setColumnWidth(12, max(table.columnWidth(12), 120))
        table.setColumnWidth(13, max(table.columnWidth(13), 110))
        table.setColumnWidth(14, max(table.columnWidth(14), 260))
        table.setColumnWidth(15, max(table.columnWidth(15), 260))
        table.setColumnWidth(18, max(table.columnWidth(18), 140))
        table.resizeRowsToContents()

    def _on_tab_changed(self, index: int) -> None:
        self._sync_sidebar_tab_selection(index)
        self._sync_filter_controls(index)
        if index == 2:
            self.refresh_collection_table()
        if index == 3:
            self.refresh_tasks()

    def _switch_main_tab(self, index: int) -> None:
        if self.tabs.currentIndex() != index:
            self.tabs.setCurrentIndex(index)
        self._sync_sidebar_tab_selection(index)

    def _sync_sidebar_tab_selection(self, index: int) -> None:
        label_map = {
            0: "Outstanding Follow-ups",
            1: "Today Follow-ups",
            2: "Payment Collection",
            3: "Tasks",
        }
        self.section_title.setText(label_map.get(index, "Outstanding Follow-ups"))
        for button, tab_idx in self._sidebar_tab_map.items():
            is_active = tab_idx == index and button in {
                self.nav_followups_btn,
                self.nav_today_btn,
                self.nav_collection_btn,
                self.nav_tasks_btn,
            }
            button.setProperty("sideNavActive", "true" if is_active else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def _sync_filter_controls(self, index: int) -> None:
        is_collection = index == 2
        collection_widgets = [
            self.collection_month_label,
            self.collection_month_combo,
        ]
        followup_widgets = [
            self.filter_type_label,
            self.outstanding_type_combo,
            self.filter_sort_label,
            self.sort_combo,
            self.today_check,
            self.due_check,
        ]
        for widget in collection_widgets:
            widget.setVisible(is_collection)
        for widget in followup_widgets:
            widget.setVisible(not is_collection)

    def _on_collection_month_changed(self) -> None:
        if self.tabs.currentIndex() == 2:
            self.refresh_collection_table()

    def _populate_collection_month_filter(self) -> None:
        self.collection_month_combo.clear()
        self.collection_month_combo.addItem("All Months", "ALL")
        for month in range(1, 13):
            self.collection_month_combo.addItem(date(2000, month, 1).strftime("%b"), f"{month:02d}")

    def _collection_assignment_scopes(self) -> list[tuple[str, str]] | None:
        if self.current_user and str(self.current_user.get("role", "user") or "user").strip().lower() != "admin":
            user_id = int(self.current_user.get("id", 0) or 0)
            if user_id > 0:
                try:
                    scopes = self.db.get_user_assigned_party_scopes(user_id)
                except Exception:
                    scopes = []
                if scopes:
                    return scopes
        return None

    def _collection_years_for_filters(self, company: str, assigned_party_scopes: list[tuple[str, str]] | None) -> list[int]:
        try:
            years = self.db.get_payment_collection_years(
                company_name=company,
                assigned_party_scopes=assigned_party_scopes,
            )
            clean_years = [int(year) for year in years if int(year) > 0]
            if clean_years:
                return sorted(set(clean_years), reverse=True)
        except Exception:
            pass

        today = date.today()
        # Fallback for older/slow APIs: probe current and previous year month buckets only.
        return [today.year, today.year - 1]

    def refresh_collection_table(self) -> None:
        company = self.current_company()
        assigned_party_scopes = self._collection_assignment_scopes()
        selected_month = str(self.collection_month_combo.currentData() or "ALL")

        rows: list[dict] = []
        try:
            if selected_month == "ALL":
                today = date.today()
                fy_start_year = today.year if today.month >= 4 else today.year - 1
                from_date = date(fy_start_year, 4, 1).isoformat()
                to_date = today.isoformat()
                rows = self.db.get_payment_collections(
                    company_name=company,
                    assigned_party_scopes=assigned_party_scopes,
                    from_date=from_date,
                    to_date=to_date,
                )
            else:
                month_number = int(selected_month)
                years = self._collection_years_for_filters(company, assigned_party_scopes)
                merged: list[dict] = []
                seen: set[str] = set()
                for year in years:
                    month_start = date(int(year), month_number, 1)
                    if month_number == 12:
                        next_month = date(int(year) + 1, 1, 1)
                    else:
                        next_month = date(int(year), month_number + 1, 1)
                    month_end = next_month - timedelta(days=1)
                    slice_rows = self.db.get_payment_collections(
                        company_name=company,
                        assigned_party_scopes=assigned_party_scopes,
                        from_date=month_start.isoformat(),
                        to_date=month_end.isoformat(),
                    )
                    for item in slice_rows:
                        key = "|".join([
                            str(item.get("company_name", "") or "").strip().casefold(),
                            str(item.get("party_name", "") or "").strip().casefold(),
                            str(item.get("voucher_type", "") or "").strip().casefold(),
                            str(item.get("voucher_number", item.get("invoice_number", "")) or "").strip().casefold(),
                            str(item.get("voucher_date", item.get("invoice_date", "")) or "").strip(),
                        ])
                        if key in seen:
                            continue
                        seen.add(key)
                        merged.append(item)
                rows = merged
        except Exception as exc:
            self.statusBar().showMessage(f"Payment collection fetch failed: {exc}")
            rows = []

        table = self.collection_table
        table.clearContents()
        table.setRowCount(len(rows))
        for row_idx, item in enumerate(rows):
            amount = float(item.get("amount", item.get("today_receipt", 0)) or 0)

            values = [
                str(row_idx + 1),
                self._format_date_display(item.get("voucher_date", item.get("invoice_date", ""))),
                item.get("party_name", ""),
                item.get("voucher_type", ""),
                item.get("voucher_number", item.get("invoice_number", "")),
                f"Rs. {amount:,.2f}",
                item.get("narration", item.get("remarks", "")),
            ]
            for col_idx, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                table.setItem(row_idx, col_idx, cell)

        table.resizeColumnsToContents()
        table.setColumnWidth(0, 60)
        table.setColumnWidth(1, max(table.columnWidth(1), 95))
        table.setColumnWidth(2, max(table.columnWidth(2), 320))
        table.setColumnWidth(3, max(table.columnWidth(3), 120))
        table.setColumnWidth(4, max(table.columnWidth(4), 140))
        table.setColumnWidth(5, max(table.columnWidth(5), 140))
        table.setColumnWidth(6, max(table.columnWidth(6), 320))

    def _update_user_panel(self) -> None:
        if self.current_user:
            latest_user = self.db.get_current_user()
            if latest_user:
                self.current_user = latest_user
            name = str(self.current_user.get("name", "") or "").strip()
            username = str(self.current_user.get("username", "") or "").strip()
            role = str(self.current_user.get("role", "User") or "User").strip()
            uid_raw = self.current_user.get("id", 0)
            try:
                uid = int(uid_raw or 0)
            except (TypeError, ValueError):
                uid = 0
            details = f"{name} | {username}" if username else name
            # Welcome row labels
            self.powered_by_label.setText("Welcome back,")
            self.company_title_label.setText(f"{name or 'User'} \U0001f44b")
            self.app_title_label.setText("Here\u2019s what\u2019s happening with your follow-ups today.")
            # Top-header avatar & name
            self.user_avatar_label.setText((name[0].upper() if name else "?"))
            self.user_avatar_label.setStyleSheet(
                "background: #2563eb; color: white; border-radius: 17px; font-weight: 700; font-size: 16px;"
            )
            self.user_name_label.setText(details)
            self.user_role_label.setText(role)
            self.user_role_label.hide()
            # Auth panel metrics — prefer the user_id-aware path, but keep startup compatible with older backends.
            try:
                metrics = self.db.get_user_collection_metrics(name, user_id=uid)
            except TypeError as exc:
                if "unexpected keyword argument 'user_id'" not in str(exc):
                    raise
                metrics = self.db.get_user_collection_metrics(name)
            except Exception:
                metrics = {"total_collection": 0.0, "today_collection": 0.0}

            def _to_float(value, default: float = 0.0) -> float:
                if value is None:
                    return default
                if isinstance(value, (int, float)):
                    return float(value)
                raw = str(value).strip().replace(",", "")
                if not raw:
                    return default
                try:
                    return float(raw)
                except ValueError:
                    return default

            total_collection = _to_float(metrics.get("total_collection", 0), 0.0)
            today_collection = _to_float(metrics.get("today_collection", 0), 0.0)
            # Read collection_goal directly from the ID-keyed current_user record to avoid name-collision bugs.
            collection_goal = _to_float(self.current_user.get("collection_goal", 0), 0.0)
            delta = total_collection - collection_goal
            delta_prefix = "+" if delta >= 0 else "-"
            delta_abs = abs(delta)
            delta_color = "#15803d" if delta >= 0 else "#b91c1c"
            self.user_info_label.setText(details)
            self.total_collection_line.setText(
                f"Total Collection: Rs. {total_collection:,.2f}"
            )
            self.collection_goal_line.setText(f"Goal: Rs. {collection_goal:,.2f}")
            self.collection_delta_line.setText(f"Delta: {delta_prefix}Rs. {delta_abs:,.2f}")
            self.collection_delta_line.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {delta_color};")
            self.login_btn.hide()
            self.logout_btn.show()
        else:
            self.powered_by_label.setText("Welcome back,")
            self.company_title_label.setText("Guest \U0001f44b")
            self.app_title_label.setText("Here\u2019s what\u2019s happening with your follow-ups today.")
            self.user_avatar_label.setText("?")
            self.user_avatar_label.setStyleSheet(
                "background: #94a3b8; color: white; border-radius: 17px; font-weight: 700; font-size: 16px;"
            )
            self.user_name_label.setText("Guest")
            self.user_role_label.setText("")
            self.user_role_label.hide()
            self.user_info_label.setText("Not logged in")
            self.total_collection_line.setText("Total Collection: Rs. 0.00")
            self.collection_goal_line.setText("Goal: Rs. 0.00")
            self.collection_delta_line.setText("Delta: +Rs. 0.00")
            self.collection_delta_line.setStyleSheet("font-size: 13px; font-weight: 700; color: #15803d;")
            self.login_btn.show()
            self.logout_btn.hide()

    def open_login_dialog(self) -> None:
        dialog = UserAuthDialog(self)
        if not dialog.exec_():
            return
        user = self.db.authenticate_user(**dialog.get_payload())
        if not user:
            QMessageBox.warning(self, "Login failed", "Invalid username/password or the user is inactive.")
            return
        self.current_user = user
        self._update_user_panel()
        self._refresh_task_users()
        self.refresh_tables()
        self._refresh_notifications()
        self.statusBar().showMessage(f"Logged in as {self.current_user.get('name', '')}.")

    def logout_user(self) -> None:
        self.db.logout_current_user()
        self.current_user = None
        self._update_user_panel()
        self._refresh_task_users()
        self.clear_task_form()
        self.refresh_tables()
        self._refresh_notifications()
        self.statusBar().showMessage("Logged out.")

    def open_company_dialog(self) -> None:
        current = self.current_company()
        company = self.db.get_company(current) if current != "All Companies" else None
        dialog = CompanyDialog(company, self)
        if dialog.exec_():
            self.db.save_company(dialog.get_payload())
            self.load_companies()
            self.statusBar().showMessage("Company settings saved.")

    def _selected_row_data(self, from_today: bool = False) -> dict | None:
        table = self.today_table if from_today or self.tabs.currentIndex() == 1 else self.outstanding_table
        row = table.currentRow()
        if row < 0:
            return None
        item = table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def open_selected_followup(self, from_today: bool = False) -> None:
        if not self.current_user:
            QMessageBox.information(self, "Login required", "Please login first so follow-ups are assigned correctly.")
            return

        row = self._selected_row_data(from_today=from_today)
        if not row:
            QMessageBox.information(self, "Select a party", "Please select a customer row first.")
            return
        resolved_company_name = str(row.get("company_name", "") or "").strip()
        if not resolved_company_name:
            current_company_name = str(self.current_company() or "").strip()
            if current_company_name and current_company_name != "All Companies":
                resolved_company_name = current_company_name

        company = self.db.get_company(resolved_company_name) or {}
        history = self.db.get_followup_history(
            resolved_company_name,
            row.get("party_name", ""),
            row.get("sync_key", ""),
            row.get("invoice_number", ""),
            row.get("invoice_date", ""),
        )
        party_rows = self.db.get_dashboard_rows(
            company_name=resolved_company_name,
            outstanding_type=row.get("outstanding_type", ""),
        )
        same_party_rows = [
            item for item in party_rows
            if (
                str(item.get("party_name", "") or "").strip().casefold()
                == str(row.get("party_name", "") or "").strip().casefold()
                and str(item.get("company_name", "") or "").strip().casefold() == resolved_company_name.casefold()
            )
        ]
        totals = self._calculate_party_totals(same_party_rows or party_rows, row)
        dialog_row = dict(row)
        dialog_row["company_name"] = resolved_company_name

        company_profile: dict[str, str] = {}
        odbc_service = getattr(self, "odbc", None)
        if odbc_service is not None:
            try:
                company_profile, _profile_message = odbc_service.fetch_company_profile(
                    resolved_company_name,
                    company.get("connection_string", ""),
                )
            except Exception:
                company_profile = {}
        if company_profile:
            dialog_row["company_mailing_name"] = company_profile.get("mailing_name", "")
            dialog_row["company_address"] = company_profile.get("address", "")
            dialog_row["company_email"] = company_profile.get("email", "")
            dialog_row["company_contact_no"] = company_profile.get("contact_no", "")

        dialog_row["party_total_pending"] = totals["pending_amount"]
        dialog_row["party_total_overdue"] = totals["overdue_amount"]
        dialog_row["followup_by"] = self._resolve_followup_by_value(dialog_row, self.current_user)
        dialog_row["followup_employee_name"] = str(self.current_user.get("name", "") or "").strip()
        dialog_row["followup_employee_phone"] = str(self.current_user.get("phone_number", "") or "").strip()
        user_mail_accounts: list[dict] = []
        if hasattr(self.db, "get_user_mailing_accounts"):
            try:
                user_mail_accounts = self.db.get_user_mailing_accounts(int(self.current_user.get("id", 0) or 0))
            except Exception:
                user_mail_accounts = []
        dialog = FollowUpDialog(
            dialog_row,
            history,
            self.reminders,
            company.get("settings", {}),
            mail_accounts=user_mail_accounts,
            current_user=self.current_user,
            party_rows=same_party_rows,
            db=self.db,
            parent=None,
        )
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog.accepted.connect(lambda d=dialog, company_name=resolved_company_name: self._save_followup_from_dialog(d, company_name))
        dialog.destroyed.connect(lambda *_args, d=dialog: self._release_followup_window(d))
        self.followup_windows.append(dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _save_followup_from_dialog(self, dialog: FollowUpDialog, company_name: str) -> None:
        payload = dialog.get_payload()
        payload["followup_by"] = self._resolve_followup_by_value(payload, self.current_user)
        try:
            self.db.save_followup(company_name, payload)
        except ValueError as exc:
            QMessageBox.warning(self, "Follow-up Validation", str(exc))
            return
        except sqlite3.IntegrityError as exc:
            QMessageBox.warning(self, "Follow-up Validation", str(exc))
            return
        self._update_user_panel()
        self.refresh_tables()
        self.refresh_collection_table()
        self.statusBar().showMessage("Follow-up saved successfully.")

    def _release_followup_window(self, dialog: FollowUpDialog) -> None:
        self.followup_windows = [window for window in self.followup_windows if window is not dialog]

    def export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "payment_followups.csv", "CSV Files (*.csv)")
        if not path:
            return
        rows = self.db.get_dashboard_rows(
            company_name=self.current_company(),
            today_only=self.today_check.isChecked(),
            due_only=self.due_check.isChecked(),
            search_text=self.search_edit.text().strip(),
            outstanding_type=self.current_outstanding_type(),
        )
        headers = [
            "party_name",
            "invoice_number",
            "invoice_date",
            "followup_by",
            "contact_person",
            "mobile_no",
            "address",
            "email",
            "today_receipt",
            "pending_amount",
            "overdue_amount",
            "due_date",
            "credit_period",
            "overdue_days",
            "payment_remarks",
            "followup_remarks",
            "next_followup_date",
            "next_followup_time",
            "company_name",
            "status",
        ]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: row.get(key, "") for key in headers})
        QMessageBox.information(self, "Export", "CSV exported successfully.")
