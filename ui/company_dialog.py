from __future__ import annotations

from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.odbc_service import TallyODBCService


class CompanyDialog(QDialog):
    ADD_COMPANY_PLACEHOLDER = "Add Company"

    def __init__(self, company: dict | None = None, parent=None):
        super().__init__(parent)
        self.company = company or {}
        self.setWindowTitle("Company Settings")
        self.resize(700, 640)
        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        note = QLabel(
            "This app uses Tally's direct localhost port mode for sync and WhatsApp Web for message sending. "
            "Keep Tally open and the port enabled on 9000, then load the company list from the server.\n"
            "Email SMTP settings are now managed only in Admin -> Mailings. Users only pick assigned sender accounts while sending emails.\n"
            "NOTE: Tally's port 9000 only returns companies that are currently OPEN inside Tally. "
            "If some companies are missing, open them in Tally first and then click 'Connect and Load Companies' again.\n"
            "Important: localhost points to the current PC only. If Tally is running on another system, use that machine IP instead of localhost."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        self.driver_label = QLabel()
        self.driver_label.setWordWrap(True)
        layout.addWidget(self.driver_label)

        form = QFormLayout()

        self.name_combo = QComboBox()
        self.name_combo.setEditable(True)
        self.name_combo.setInsertPolicy(QComboBox.NoInsert)
        self.name_combo.setMinimumContentsLength(32)
        if self.name_combo.lineEdit():
            self.name_combo.lineEdit().setPlaceholderText("Connect and choose a company, or type company name manually")

        self.connection_edit = QTextEdit()
        self.connection_edit.setPlaceholderText("http://localhost:9000")
        self.connection_edit.setFixedHeight(60)

        self.query_edit = QTextEdit()
        self.query_edit.setPlaceholderText("Optional custom Tally query")
        self.query_edit.setFixedHeight(80)

        self.demo_check = QCheckBox("Use demo data if the live Tally port is unavailable")
        self.demo_check.setChecked(False)

        self.last_sync_target_edit = QLineEdit()
        self.last_sync_target_edit.setReadOnly(True)
        self.last_sync_target_edit.setPlaceholderText("No successful sync recorded yet")

        self.last_sync_at_label = QLabel("")
        self.last_sync_at_label.setWordWrap(True)

        form.addRow("Company Name", self.name_combo)
        form.addRow("Tally Server URL or Port", self.connection_edit)
        form.addRow("Custom Query", self.query_edit)
        form.addRow("Fallback", self.demo_check)
        form.addRow("Last Synced From", self.last_sync_target_edit)
        form.addRow("Last Sync Time", self.last_sync_at_label)

        holder = QWidget()
        holder.setLayout(form)
        layout.addWidget(holder)

        helper_row = QHBoxLayout()
        self.use_default_btn = QPushButton("Use Direct Port 9000")
        self.fetch_companies_btn = QPushButton("Connect and Load Companies")
        self.test_odbc_btn = QPushButton("Test Tally Port")
        helper_row.addWidget(self.use_default_btn)
        helper_row.addWidget(self.fetch_companies_btn)
        helper_row.addWidget(self.test_odbc_btn)
        helper_row.addStretch(1)
        layout.addLayout(helper_row)

        self.use_default_btn.clicked.connect(self._use_default_port)
        self.fetch_companies_btn.clicked.connect(self._fetch_companies)
        self.test_odbc_btn.clicked.connect(self._test_connection)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_values(self) -> None:
        settings = self.company.get("settings", {})
        selected_name = self.company.get("name", "")
        if selected_name and self.name_combo.findText(selected_name) < 0:
            self.name_combo.addItem(selected_name)
        self.name_combo.setCurrentText(selected_name)
        connection_string = self.company.get("connection_string", "") or TallyODBCService.build_default_connection_string()
        self.connection_edit.setPlainText(connection_string)
        self.query_edit.setPlainText(self.company.get("custom_query", ""))
        drivers = TallyODBCService.get_available_drivers()
        if drivers:
            self.driver_label.setText("Optional ODBC drivers detected: " + ", ".join(drivers))
        else:
            self.driver_label.setText("No Windows ODBC driver is needed for direct port mode.")
        default_demo_mode = False
        self.demo_check.setChecked(bool(settings.get("demo_mode", default_demo_mode)))
        self.last_sync_target_edit.setText(str(self.company.get("last_sync_target", "") or ""))
        self.last_sync_at_label.setText(str(self.company.get("last_sync_at", "") or "Not synced yet"))

        if connection_string.strip():
            self._fetch_companies(silent=True)

    def _populate_company_choices(self, company_names: list[str], preferred_name: str = "") -> None:
        current_text = preferred_name or self.name_combo.currentText().strip()
        self.name_combo.blockSignals(True)
        self.name_combo.clear()
        self.name_combo.addItem(self.ADD_COMPANY_PLACEHOLDER)
        for name in company_names:
            if str(name).strip() == self.ADD_COMPANY_PLACEHOLDER:
                continue
            self.name_combo.addItem(name)
        if current_text:
            if self.name_combo.findText(current_text) < 0:
                self.name_combo.addItem(current_text)
            self.name_combo.setCurrentText(current_text)
        self.name_combo.blockSignals(False)

    def _use_default_port(self) -> None:
        self.connection_edit.setPlainText(TallyODBCService.build_default_connection_string())
        self._fetch_companies(silent=True)

    def _fetch_companies(self, silent: bool = False) -> None:
        service = TallyODBCService()
        names, message = service.fetch_company_names(self.connection_edit.toPlainText().strip())
        if names:
            self._populate_company_choices(names, self.company.get("name", ""))
            if not silent:
                QMessageBox.information(self, "Tally companies", message)
        elif not silent:
            QMessageBox.warning(self, "Tally companies", message)

    def _test_connection(self) -> None:
        service = TallyODBCService()
        ok, message = service.test_connection(
            self.connection_edit.toPlainText().strip(),
            self.query_edit.toPlainText().strip() or None,
        )
        if ok:
            QMessageBox.information(self, "Tally connection test", message)
        else:
            QMessageBox.warning(self, "Tally connection test", message)

    def _validate(self) -> None:
        selected_name = self.name_combo.currentText().strip()
        if not selected_name or selected_name.casefold() == self.ADD_COMPANY_PLACEHOLDER.casefold():
            QMessageBox.warning(self, "Missing name", "Please connect to the Tally port and choose a company name.")
            return
        self.accept()

    def get_payload(self) -> dict:
        return {
            "name": self.name_combo.currentText().strip(),
            "connection_string": self.connection_edit.toPlainText().strip(),
            "custom_query": self.query_edit.toPlainText().strip(),
            "settings": {
                "demo_mode": self.demo_check.isChecked(),
            },
        }
