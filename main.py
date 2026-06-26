import sys
import traceback
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMessageBox

from app.runtime_config import load_runtime_config
from app.splash import StartupSplash
from app.startup_orchestrator import run_startup_orchestration
from app.update_service import prompt_update_if_available
from ui.main_window import MainWindow, __version__ as MAIN_APP_VERSION


def _show_unhandled_exception(exc_type, exc_value, exc_traceback) -> None:
    traceback.print_exception(exc_type, exc_value, exc_traceback)
    message = str(exc_value or "An unexpected error occurred.")
    try:
        QMessageBox.critical(None, "Application error", message)
    except Exception:
        pass


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    config = load_runtime_config(base_dir, app_name="OS Follow-Up")
    # Always compare updates against the running executable version, not mutable runtime config.
    config.app_version = str(MAIN_APP_VERSION).strip() or config.app_version

    for attribute in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        value = getattr(Qt, attribute, None)
        if value is not None:
            QApplication.setAttribute(value, True)

    app = QApplication(sys.argv)
    sys.excepthook = _show_unhandled_exception
    app.setApplicationName(config.app_name)
    icon_path = base_dir / "Icons" / "OS FollowUp.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    splash = StartupSplash(app, base_dir, "OS FollowUp.png")
    splash.show()

    if config.update_check_enabled:
        prompt_update_if_available(
            parent=None,
            app_name=config.app_name,
            current_version=config.app_version,
            manifest_url=config.update_manifest_url,
        )

    startup_notes = run_startup_orchestration(base_dir, config)
    for note in startup_notes:
        print(note, file=sys.stderr)

    app.setStyleSheet(
        """
        QWidget {
            background-color: #f5f7fb;
            color: #1f2937;
            font-size: 13px;
            selection-background-color: #dbeafe;
            selection-color: #0f172a;
        }
        QMainWindow, QDialog {
            background: #f5f7fb;
        }
        QFrame#titleBlock {
            background: transparent;
            border: none;
            border-radius: 0px;
        }
        QFrame#headerControlsPanel {
            background: #ffffff;
            border: 1px solid #e5e7eb;
            border-radius: 12px;
        }
        QWidget#actionToolbar {
            background: transparent;
            border: none;
        }
        QLabel#controlsCaption {
            color: #64748b;
            font-size: 11px;
            font-weight: 800;
            letter-spacing: 1px;
        }
        QFrame#companyStrip {
            background: #ffffff;
            border: 1px solid #e5e7eb;
            border-radius: 10px;
        }
        QLabel#companyFieldLabel {
            color: #334155;
            font-size: 12px;
            font-weight: 700;
            padding-right: 4px;
        }
        QComboBox#headerCompanyCombo {
            background: #ffffff;
            border: 1px solid #d1d5db;
            border-radius: 20px;
            padding: 6px 16px 6px 12px;
            min-height: 22px;
            color: #0f172a;
            font-weight: 600;
            font-size: 13px;
        }
        QComboBox#headerCompanyCombo:focus {
            border: 2px solid #2563eb;
        }
        QComboBox#headerCompanyCombo::drop-down {
            border: none;
            padding-right: 8px;
        }
        QFrame#userMetricsPanel {
            background: #ffffff;
            border: 1px solid #e5e7eb;
            border-radius: 10px;
        }
        QFrame#userDisplayWidget {
            background: #ffffff;
            border: 1px solid #e5e7eb;
            border-radius: 20px;
        }
        QLabel#userAvatarLabel {
            background: #2563eb;
            color: white;
            border-radius: 17px;
            font-weight: 700;
            font-size: 16px;
        }
        QLabel#userNameLabel {
            color: #111827;
            font-size: 13px;
            font-weight: 700;
            background: transparent;
            border: none;
        }
        QLabel#userRoleLabel {
            color: #6b7280;
            font-size: 11px;
            font-weight: 500;
            background: transparent;
            border: none;
        }
        QFrame#welcomeFrame {
            background: transparent;
            border: none;
        }
        QFrame#leftSidebar {
            background: qlineargradient(
                x1: 0, y1: 0, x2: 0, y2: 1,
                stop: 0 #1e3a8a,
                stop: 0.45 #2563eb,
                stop: 1 #93c5fd
            );
            border: 1px solid #3b82f6;
            border-radius: 12px;
        }
        QLabel#sidebarBrand {
            color: #ffffff;
            font-size: 20px;
            font-weight: 800;
            padding-bottom: 2px;
        }
        QLabel#sidebarBrandIcon {
            background: transparent;
            border: none;
            min-width: 32px;
            max-width: 32px;
        }
        QLabel#sidebarPoweredBy {
            color: #bfdbfe;
            font-size: 12px;
            font-weight: 600;
            padding: 0;
        }
        QLabel#sidebarPoweredName {
            color: #ffffff;
            font-size: 14px;
            font-weight: 800;
            padding: 0;
        }
        QLabel#sidebarPoweredCompany {
            color: #dbeafe;
            font-size: 12px;
            font-weight: 600;
            padding: 0 0 6px 0;
        }
        QFrame#sidebarHelpCard {
            background: rgba(255, 255, 255, 0.12);
            border: 1px solid rgba(255, 255, 255, 0.25);
            border-radius: 10px;
        }
        QFrame#sidebarHelpCard QLabel {
            color: #111827;
            background: transparent;
            border: none;
        }
        QPushButton[sideNav="true"] {
            text-align: left;
            background: transparent;
            border: none;
            color: #dbeafe;
            font-size: 15px;
            font-weight: 700;
            padding: 8px 10px;
            border-radius: 8px;
        }
        QPushButton[sideNav="true"]:hover {
            background: rgba(255, 255, 255, 0.16);
            color: #ffffff;
        }
        QPushButton[sideNav="true"][sideNavActive="true"] {
            background: #ffffff;
            color: #1d4ed8;
            border: 1px solid #bfdbfe;
        }
        QPushButton[sideNav="true"][sideNavActive="true"]:hover {
            background: #eff6ff;
            color: #1d4ed8;
        }
        QLabel#poweredByLabel {
            color: #111827;
            font-size: 26px;
            font-weight: 700;
            letter-spacing: 0px;
        }
        QLabel#companyTitle {
            color: #2563eb;
            font-size: 26px;
            font-weight: 800;
            padding: 0;
        }
        QLabel#appTitle {
            color: #6b7280;
            font-size: 15px;
            font-weight: 500;
            padding: 0;
        }
        QLabel#sectionTitle {
            color: #2563eb;
            font-size: 24px;
            font-weight: 800;
            padding: 4px 0;
        }
        QPushButton {
            background-color: #2563eb;
            border: 1px solid #1d4ed8;
            padding: 5px 14px;
            border-radius: 8px;
            color: white;
            font-weight: 700;
        }
        QPushButton:hover {
            background-color: #1d4ed8;
        }
        QPushButton[toolbarAction="true"] {
            border-radius: 12px;
            padding: 6px 12px;
            font-size: 13px;
            font-weight: 700;
            min-width: 120px;
        }
        QPushButton[toolbarAction="true"]:hover {
            border-color: #c7d4e5;
        }
        QPushButton[toolbarAction="true"]:pressed {
            padding-top: 9px;
            padding-bottom: 7px;
        }
        QPushButton[role="primary"] {
            background-color: #2563eb;
            border-color: #2563eb;
        }
        QPushButton[role="primary"]:hover {
            background-color: #1d4ed8;
        }
        QPushButton[role="secondary"] {
            background-color: #ffffff;
            border-color: #d1d5db;
            color: #374151;
        }
        QPushButton[role="secondary"]:hover {
            background-color: #f3f4f6;
        }
        QPushButton[toolbarAction="true"][role="secondary"] {
            background: #ffffff;
            border-color: #d1d5db;
            color: #374151;
        }
        QPushButton[toolbarAction="true"][role="secondary"]:hover {
            background: #f3f4f6;
        }
        QPushButton[role="danger"] {
            background-color: #dc2626;
            border-color: #b91c1c;
        }
        QPushButton[role="danger"]:hover {
            background-color: #b91c1c;
        }
        QPushButton[toolbarAction="true"][role="danger"] {
            background: #ffffff;
            border-color: #fca5a5;
            color: #ef4444;
        }
        QPushButton[toolbarAction="true"][role="danger"]:hover {
            background: #fef2f2;
        }
        QPushButton[role="success"] {
            background-color: #16a34a;
            border-color: #15803d;
        }
        QPushButton[role="success"]:hover {
            background-color: #15803d;
        }
        QPushButton[toolbarAction="true"][role="success"] {
            background: #ffffff;
            border-color: #d1d5db;
            color: #374151;
        }
        QPushButton[toolbarAction="true"][role="success"]:hover {
            background: #f3f4f6;
        }
        QPushButton[role="followup"] {
            background-color: #f97316;
            border-color: #ea580c;
        }
        QPushButton[role="followup"]:hover {
            background-color: #ea580c;
        }
        QPushButton[toolbarAction="true"][role="followup"] {
            background: #ecfdf5;
            border-color: #86efac;
            color: #16a34a;
        }
        QPushButton[toolbarAction="true"][role="followup"]:hover {
            background: #dcfce7;
        }
        QPushButton[role="sync"] {
            background-color: #ffffff;
            border-color: #d1d5db;
            color: #374151;
        }
        QPushButton[role="sync"]:hover {
            background-color: #f3f4f6;
        }
        QPushButton[toolbarAction="true"][role="sync"] {
            background: #ffffff;
            border-color: #d1d5db;
            color: #374151;
        }
        QPushButton[toolbarAction="true"][role="sync"]:hover {
            background: #f3f4f6;
        }
        QToolButton {
            background-color: #1d4ed8;
            border: 1px solid #1e40af;
            padding: 8px 12px;
            border-radius: 8px;
            color: white;
            font-weight: 700;
        }
        QToolButton:hover {
            background-color: #1e40af;
        }
        QLineEdit, QTextEdit, QComboBox, QDateEdit, QTimeEdit, QTableWidget {
            background-color: white;
            border: 1px solid #e5e7eb;
            border-radius: 8px;
            padding: 4px 6px;
            color: #0f172a;
        }
        QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus {
            border: 1px solid #60a5fa;
        }
        QHeaderView::section {
            background-color: #2563eb;
            color: white;
            padding: 6px;
            border: none;
            font-weight: 700;
        }
        QTableWidget {
            gridline-color: #e2e8f0;
            alternate-background-color: #f8fafc;
        }
        QTabWidget::pane {
            border: 1px solid #e5e7eb;
            background: white;
            border-radius: 10px;
            top: -1px;
        }
        QTabBar::tab {
            background: #dbeafe;
            color: #1e3a8a;
            padding: 6px 10px;
            margin-right: 2px;
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
            font-weight: 300;
            min-width: 0px;
        }
        QTabBar::tab:selected {
            background-color: #2563eb;
            color: white;
        }
        QTabBar {
            alignment: left;
        }
        QFrame#summaryCard {
            background-color: white;
            border: 1px solid #e5e7eb;
            border-radius: 10px;
        }
        QFrame#summaryCard QLabel {
            background: transparent;
            border: none;
        }
        QFrame#summaryCard[accent="blue"] { border-top: 4px solid #2563eb; }
        QFrame#summaryCard[accent="amber"] { border-top: 4px solid #f59e0b; }
        QFrame#summaryCard[accent="red"] { border-top: 4px solid #ef4444; }
        QFrame#summaryCard[accent="green"] { border-top: 4px solid #10b981; }
        QLabel[cardRole="title"] {
            color: #64748b;
            font-size: 12px;
            font-weight: 600;
        }
        QLabel[cardRole="value"] {
            color: #0f172a;
            font-size: 36px;
            font-weight: 700;
        }
        QLabel[cardRole="meta"] {
            color: #475569;
            font-size: 11px;
            font-weight: 500;
        }
        QLabel[cardRole="icon"] {
            border-radius: 19px;
            font-size: 18px;
            font-weight: 700;
            color: #0f172a;
            background: #e2e8f0;
        }
        QLabel[cardRole="icon"][accent="blue"] {
            color: #2563eb;
            background: #dbeafe;
        }
        QLabel[cardRole="icon"][accent="amber"] {
            color: #d97706;
            background: #fef3c7;
        }
        QLabel[cardRole="icon"][accent="red"] {
            color: #ef4444;
            background: #fee2e2;
        }
        QLabel[cardRole="icon"][accent="green"] {
            color: #16a34a;
            background: #dcfce7;
        }
        QFrame#syncOverlay {
            background-color: rgba(15, 23, 42, 235);
            border: 2px solid #93c5fd;
            border-radius: 18px;
        }
        QFrame#syncOverlay QLabel {
            background: transparent;
            border: none;
        }
        QLabel#syncOverlayBadge {
            color: #fbbf24;
            font-size: 12px;
            font-weight: 900;
            letter-spacing: 1px;
        }
        QLabel#syncOverlayTitle {
            color: #ffffff;
            font-size: 22px;
            font-weight: 900;
            background: transparent;
        }
        QLabel#syncOverlaySubtitle {
            color: #e0f2fe;
            font-size: 13px;
            font-weight: 600;
            background: transparent;
        }
        QStatusBar {
            background-color: #eff6ff;
            color: #1e3a8a;
        }
        QLabel {
            color: #1f2937;
            background: transparent;
        }
        """
    )
    window = MainWindow(config=config)
    if icon_path.exists():
        window.setWindowIcon(QIcon(str(icon_path)))
    window.show()
    splash.finish(window)

    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
