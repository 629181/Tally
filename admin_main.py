import sys
import traceback
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMessageBox

from app.runtime_config import load_runtime_config
from app.splash import StartupSplash
from app.storage_factory import create_storage_manager
from app.update_service import prompt_update_if_available
from ui.admin_auth_dialog import AdminAuthDialog
from ui.admin_window import AdminWindow, __version__ as ADMIN_APP_VERSION


def _show_unhandled_exception(exc_type, exc_value, exc_traceback) -> None:
    traceback.print_exception(exc_type, exc_value, exc_traceback)
    message = str(exc_value or "An unexpected error occurred.")
    try:
        QMessageBox.critical(None, "Admin app error", message)
    except Exception:
        pass


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    config = load_runtime_config(base_dir, app_name="OS Follow-up Admin")
    # Always compare updates against the running executable version, not mutable runtime config.
    config.app_version = str(ADMIN_APP_VERSION).strip() or config.app_version

    for attribute in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        value = getattr(Qt, attribute, None)
        if value is not None:
            QApplication.setAttribute(value, True)

    app = QApplication(sys.argv)
    sys.excepthook = _show_unhandled_exception
    app.setApplicationName(config.app_name)
    icon_path = base_dir / "Icons" / "OS FollowUp Admin.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    splash = StartupSplash(app, base_dir, "OS FollowUp Admin.png")
    splash.show()

    if config.update_check_enabled:
        prompt_update_if_available(
            parent=None,
            app_name=config.app_name,
            current_version=config.app_version,
            manifest_url=config.update_manifest_url,
        )

    app.setStyleSheet(
        """
        QWidget {
            background-color: #f8fafc;
            color: #0f172a;
            font-size: 13px;
        }
        QLabel {
            background: transparent;
            border: none;
        }
        QPushButton {
            background-color: #6366f1;
            border: 1px solid #4f46e5;
            border-radius: 8px;
            color: white;
            padding: 7px 12px;
            font-weight: 600;
        }
        QPushButton:hover {
            background-color: #4f46e5;
        }
        QToolButton {
            background-color: #1e40af;
            border: 1px solid #1d4ed8;
            border-radius: 8px;
            color: white;
            padding: 6px 10px;
            font-weight: 700;
        }
        QToolButton:hover {
            background-color: #1d4ed8;
        }
        QFrame#SideBar {
            background-color: #1d4ed8;
            border-right: 1px solid #1e40af;
        }
        QLabel#SidebarLogo {
            font-size: 24px;
            font-weight: 800;
            color: #ffffff;
            background-color: transparent;
            border: none;
        }
        QLabel#SidebarSubTitle {
            color: #dbeafe;
            font-size: 14px;
            background-color: transparent;
            border: none;
        }
        QLabel#SidebarUser {
            color: #ffffff;
            font-size: 14px;
            font-weight: 600;
            background-color: #2563eb;
            border: 1px solid #3b82f6;
            border-radius: 10px;
            padding: 8px;
        }
        QPushButton#NavButton {
            text-align: left;
            background-color: transparent;
            color: #eff6ff;
            border: 1px solid transparent;
            font-weight: 500;
            font-size: 15px;
            padding: 10px 12px;
        }
        QPushButton#NavButton:hover {
            background-color: #2563eb;
            border: 1px solid #3b82f6;
            color: #ffffff;
        }
        QPushButton#NavButton[active="true"] {
            background-color: #bfdbfe;
            border: 1px solid #93c5fd;
            color: #1e3a8a;
            font-weight: 600;
        }
        QFrame#ContentPanel {
            background-color: #f8fafc;
        }
        QLabel#PageTitle {
            font-size: 24px;
            font-weight: 800;
            color: #0f172a;
        }
        QLabel#MutedText {
            color: #64748b;
            font-size: 12px;
        }
        QLineEdit, QTextEdit, QComboBox, QTableWidget {
            background-color: white;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            padding: 4px 6px;
        }
        QTableWidget {
            gridline-color: #e2e8f0;
            alternate-background-color: #f8fafc;
        }
        QScrollBar:vertical {
            background: transparent;
            width: 10px;
            margin: 2px;
        }
        QScrollBar::handle:vertical {
            background: #cbd5e1;
            border-radius: 4px;
            min-height: 20px;
        }
        QScrollBar::handle:vertical:hover {
            background: #94a3b8;
        }
        QScrollBar:horizontal {
            background: transparent;
            height: 10px;
            margin: 2px;
        }
        QScrollBar::handle:horizontal {
            background: #cbd5e1;
            border-radius: 4px;
            min-width: 20px;
        }
        QScrollBar::handle:horizontal:hover {
            background: #94a3b8;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
            background: none;
            border: none;
            width: 0;
            height: 0;
        }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
            background: transparent;
        }
        QHeaderView::section {
            background-color: #1e293b;
            color: white;
            padding: 7px;
            border: none;
            font-weight: 600;
        }
        QGroupBox {
            border: 1px solid #cbd5e1;
            border-radius: 10px;
            margin-top: 10px;
            padding-top: 10px;
            background-color: white;
            font-weight: 700;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 6px;
            color: #1e293b;
        }
        QFrame#MetricCard {
            background: white;
            border-radius: 12px;
            border: 1px solid #e2e8f0;
        }
        QLabel#MetricTitle {
            color: #64748b;
            font-size: 12px;
            font-weight: 500;
        }
        QLabel#MetricValue {
            font-size: 24px;
            color: #0f172a;
            font-weight: 800;
        }
        QLabel#MetricDelta {
            font-size: 12px;
            font-weight: 600;
        }
        """
    )

    db = create_storage_manager(config)
    db.initialize()

    splash.finish()
    login = AdminAuthDialog()
    if not login.exec_():
        return 0

    creds = login.get_payload()
    admin_user = db.authenticate_admin(creds.get("username", ""), creds.get("password", ""))
    if not admin_user:
        QMessageBox.warning(
            None,
            "Admin login failed",
            "Invalid admin username/password or admin user is inactive.\n"
            "Default first-time credentials: admin / admin@123",
        )
        return 0

    window = AdminWindow(db=db, admin_user=admin_user)
    if icon_path.exists():
        window.setWindowIcon(QIcon(str(icon_path)))
    window.show()

    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
