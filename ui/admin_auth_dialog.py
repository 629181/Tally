from __future__ import annotations

from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QVBoxLayout


class AdminAuthDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Admin Login")
        self.resize(420, 180)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        helper = QLabel("Login as admin to open the control center.")
        helper.setWordWrap(True)
        layout.addWidget(helper)

        form = QFormLayout()
        self.username_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.username_edit.setPlaceholderText("admin")
        self.password_edit.setPlaceholderText("Enter admin password")

        form.addRow("Username", self.username_edit)
        form.addRow("Password", self.password_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self) -> None:
        if not self.username_edit.text().strip() or not self.password_edit.text().strip():
            QMessageBox.warning(self, "Missing credentials", "Please enter username and password.")
            return
        self.accept()

    def get_payload(self) -> dict[str, str]:
        return {
            "username": self.username_edit.text().strip(),
            "password": self.password_edit.text().strip(),
        }
