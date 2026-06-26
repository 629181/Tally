from __future__ import annotations

from datetime import datetime

from PyQt5.QtCore import QDate
from PyQt5.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QVBoxLayout,
)


class AssignmentDialog(QDialog):
    def __init__(self, party_row: dict, assignees: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Assign Follow-up")
        self.setModal(True)
        self.resize(560, 360)

        self.party_row = dict(party_row)
        self.assignees = [str(name).strip() for name in assignees if str(name).strip()]

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        info = QLabel("Create an assignment for unruly party behavior or escalation.")
        info.setWordWrap(True)
        root.addWidget(info)

        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        self.company_name = QLineEdit(str(self.party_row.get("company_name", "") or ""))
        self.party_name = QLineEdit(str(self.party_row.get("party_name", "") or ""))
        self.invoice_no = QLineEdit(str(self.party_row.get("invoice_number", "") or ""))

        title_default = f"Unruly behavior - {self.party_name.text().strip() or 'Party'}"
        self.title_edit = QLineEdit(title_default)

        self.assignee_combo = QComboBox()
        self.assignee_combo.addItems(self.assignees)

        self.priority_combo = QComboBox()
        self.priority_combo.addItems(["Low", "Medium", "High", "Critical"])
        self.priority_combo.setCurrentText("High")

        self.due_date = QDateEdit(QDate.currentDate())
        self.due_date.setCalendarPopup(True)
        self.due_date.setDisplayFormat("yyyy-MM-dd")

        self.description_edit = QTextEdit()
        self.description_edit.setPlaceholderText("Add details of issue and expected action...")
        self.description_edit.setFixedHeight(90)

        for widget in (self.company_name, self.party_name, self.invoice_no):
            widget.setReadOnly(True)

        form.addRow("Company", self.company_name)
        form.addRow("Party", self.party_name)
        form.addRow("Invoice", self.invoice_no)
        form.addRow("Title", self.title_edit)
        form.addRow("Assign To", self.assignee_combo)
        form.addRow("Priority", self.priority_combo)
        form.addRow("Due Date", self.due_date)
        form.addRow("Description", self.description_edit)
        root.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)

        footer = QHBoxLayout()
        footer.addWidget(buttons)
        root.addLayout(footer)

    def _validate_and_accept(self) -> None:
        if self.assignee_combo.count() <= 0 or not self.assignee_combo.currentText().strip():
            QMessageBox.warning(self, "Assign Follow-up", "No active users found to assign this task.")
            return

        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Assign Follow-up", "Task title is required.")
            return

        self.accept()

    def get_payload(self) -> dict:
        description = self.description_edit.toPlainText().strip()
        if not description:
            description = "Escalation created from follow-up window."

        return {
            "title": self.title_edit.text().strip(),
            "description": description,
            "assigned_user": self.assignee_combo.currentText().strip(),
            "priority": self.priority_combo.currentText().strip() or "Medium",
            "due_date": self.due_date.date().toString("yyyy-MM-dd"),
            "company_name": self.company_name.text().strip(),
            "party_name": self.party_name.text().strip(),
            "invoice_number": self.invoice_no.text().strip(),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
