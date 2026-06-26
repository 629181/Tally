from __future__ import annotations

import re
from datetime import date, datetime, timezone
from html import escape

from PyQt5.QtCore import QDate, Qt, QTime, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTimeEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QLineEdit,
)

from ui.assignment_dialog import AssignmentDialog


class DoubleClickDateEdit(QDateEdit):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.lineEdit():
            self.lineEdit().setReadOnly(True)

    def open_calendar(self) -> None:
        self.setFocus(Qt.OtherFocusReason)


class ClickableLineEdit(QLineEdit):
    clicked = pyqtSignal()

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()
        super().mousePressEvent(event)


# ---------------------------------------------------------------------------
# Email Compose Dialog
# ---------------------------------------------------------------------------

class EmailComposeDialog(QDialog):
    """Professional email compose dialog shown before sending a payment reminder.

    Pre-fills To / CC / BCC / Subject / Body from the row and sender account;
    all fields are editable so the user can customise before hitting Send.
    """

    _STYLESHEET = """
        QDialog#emailComposeDialog {
            background-color: #f0f9ff;
            border: 1px solid #7dd3fc;
            border-radius: 14px;
        }
        QDialog#emailComposeDialog QLabel {
            color: #0c4a6e;
            background: transparent;
            border: none;
            font-weight: 600;
        }
        QDialog#emailComposeDialog QLabel#composeTitle {
            font-size: 15px;
            font-weight: 800;
            color: #0369a1;
        }
        QDialog#emailComposeDialog QLineEdit,
        QDialog#emailComposeDialog QTextEdit,
        QDialog#emailComposeDialog QComboBox {
            background-color: #ffffff;
            border: 1px solid #7dd3fc;
            border-radius: 8px;
            padding: 5px 8px;
            color: #0c4a6e;
        }
        QDialog#emailComposeDialog QLineEdit:focus,
        QDialog#emailComposeDialog QTextEdit:focus {
            border-color: #0284c7;
        }
        QDialog#emailComposeDialog QGroupBox {
            font-weight: 700;
            border: 1px solid #7dd3fc;
            border-radius: 10px;
            margin-top: 10px;
            padding-top: 8px;
            background-color: rgba(255, 255, 255, 0.85);
            color: #0369a1;
        }
        QDialog#emailComposeDialog QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 6px;
        }
        QDialog#emailComposeDialog QPushButton {
            border: none;
            border-radius: 8px;
            padding: 8px 18px;
            font-weight: 700;
            color: white;
        }
        QDialog#emailComposeDialog QPushButton#sendBtn {
            background-color: #0284c7;
            font-size: 13px;
        }
        QDialog#emailComposeDialog QPushButton#sendBtn:hover { background-color: #0369a1; }
        QDialog#emailComposeDialog QPushButton#cancelBtn { background-color: #64748b; }
        QDialog#emailComposeDialog QPushButton#cancelBtn:hover { background-color: #475569; }
        QDialog#emailComposeDialog QPushButton#addCcBtn,
        QDialog#emailComposeDialog QPushButton#addBccBtn {
            background-color: #0ea5e9;
            padding: 4px 10px;
            font-size: 11px;
        }
        QDialog#emailComposeDialog QPushButton#addCcBtn:hover,
        QDialog#emailComposeDialog QPushButton#addBccBtn:hover { background-color: #0284c7; }
        QDialog#emailComposeDialog QFrame#divider {
            background-color: #bae6fd;
        }
        QDialog#emailComposeDialog QListWidget {
            background-color: #f8fafc;
            border: 1px solid #bae6fd;
            border-radius: 6px;
        }
    """

    def __init__(
        self,
        reminder_service,
        smtp_settings: dict,
        row: dict,
        to_emails: list[str],
        cc_emails: list[str],
        bcc_emails: list[str],
        available_cc_emails: list[str],
        party_rows: list[dict] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("emailComposeDialog")
        self.reminder_service = reminder_service
        self.smtp_settings = smtp_settings
        self.row = row
        self._available_cc_emails = available_cc_emails
        self._party_rows = party_rows or [row]
        self.setWindowTitle("Compose Email – Payment Reminder")
        self.setWindowFlags(
            self.windowFlags() | Qt.Window | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint
        )
        self.resize(820, 680)
        self._build_ui(to_emails, cc_emails, bcc_emails)
        self.setStyleSheet(self._STYLESHEET)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self, to_emails: list[str], cc_emails: list[str], bcc_emails: list[str]) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Title row
        title = QLabel("Compose Payment Reminder Email")
        title.setObjectName("composeTitle")
        sender_label = QLabel(
            f"Sending as: <b>{self.smtp_settings.get('display_name', '') or self.smtp_settings.get('from_email', '')}"
            f" &lt;{self.smtp_settings.get('from_email', '')}&gt;</b>"
        )
        sender_label.setStyleSheet("font-size: 11px; color: #0369a1; font-weight: 400;")
        title_row = QHBoxLayout()
        title_row.addWidget(title, 1)
        title_row.addWidget(sender_label, 0)
        root.addLayout(title_row)

        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFrameShape(QFrame.HLine)
        divider.setFixedHeight(1)
        root.addWidget(divider)

        # Header fields box
        header_box = QGroupBox("Recipients & Subject")
        header_form = QGridLayout(header_box)
        header_form.setHorizontalSpacing(10)
        header_form.setVerticalSpacing(6)
        header_form.setColumnStretch(1, 1)

        # To
        self.to_edit = QLineEdit(", ".join(to_emails))
        self.to_edit.setPlaceholderText("Comma-separated recipient emails")
        header_form.addWidget(QLabel("To"), 0, 0)
        header_form.addWidget(self.to_edit, 0, 1, 1, 3)

        # CC
        self.cc_edit = QLineEdit(", ".join(cc_emails))
        self.cc_edit.setPlaceholderText("Comma-separated CC emails (optional)")
        add_cc_btn = QPushButton("+ From Contacts")
        add_cc_btn.setObjectName("addCcBtn")
        add_cc_btn.clicked.connect(lambda: self._pick_from_contacts(self.cc_edit))
        header_form.addWidget(QLabel("CC"), 1, 0)
        header_form.addWidget(self.cc_edit, 1, 1, 1, 2)
        header_form.addWidget(add_cc_btn, 1, 3)

        # BCC
        self.bcc_edit = QLineEdit(", ".join(bcc_emails))
        self.bcc_edit.setPlaceholderText("Comma-separated BCC emails (optional)")
        add_bcc_btn = QPushButton("+ From Contacts")
        add_bcc_btn.setObjectName("addBccBtn")
        add_bcc_btn.clicked.connect(lambda: self._pick_from_contacts(self.bcc_edit))
        header_form.addWidget(QLabel("BCC"), 2, 0)
        header_form.addWidget(self.bcc_edit, 2, 1, 1, 2)
        header_form.addWidget(add_bcc_btn, 2, 3)

        # Subject
        self.subject_edit = QLineEdit(self.reminder_service.build_subject(self.row))
        header_form.addWidget(QLabel("Subject"), 3, 0)
        header_form.addWidget(self.subject_edit, 3, 1, 1, 3)

        root.addWidget(header_box)

        # Invoice selector
        inv_box = QGroupBox("Invoices to Include")
        inv_layout = QVBoxLayout(inv_box)
        inv_layout.setContentsMargins(8, 6, 8, 6)
        self._invoice_list = QListWidget()
        self._invoice_list.setMaximumHeight(110)
        for r in self._party_rows:
            inv_no = str(r.get("invoice_number", "") or "").strip() or "-"
            inv_date = str(r.get("invoice_date", "") or "").strip() or "-"
            pending = float(r.get("pending_amount", 0) or 0)
            label = f"{inv_no}   |   {inv_date}   |   Rs. {pending:,.2f}" if pending > 0 else f"{inv_no}   |   {inv_date}"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self._invoice_list.addItem(item)
        self._invoice_list.itemChanged.connect(self._refresh_body)
        inv_layout.addWidget(self._invoice_list)
        root.addWidget(inv_box)

        # Body box
        body_box = QGroupBox("Message Body (editable)")
        body_layout = QVBoxLayout(body_box)
        body_layout.setContentsMargins(8, 8, 8, 8)
        self.body_edit = QTextEdit()
        self.body_edit.setFont(QFont("Courier New", 9))
        self._refresh_body()
        self.body_edit.setMinimumHeight(220)
        body_layout.addWidget(self.body_edit)
        root.addWidget(body_box, 1)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("cancelBtn")
        cancel_btn.clicked.connect(self.reject)
        send_btn = QPushButton("  Send Email  ")
        send_btn.setObjectName("sendBtn")
        send_btn.clicked.connect(self._on_send)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(send_btn)
        root.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_email_field(text: str) -> list[str]:
        emails: list[str] = []
        seen: set[str] = set()
        for token in re.split(r"[\r\n,;| ]+", str(text or "")):
            candidate = token.strip()
            if not candidate:
                continue
            if "@" not in candidate:
                continue
            if re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", candidate):
                key = candidate.lower()
                if key not in seen:
                    seen.add(key)
                    emails.append(candidate)
        return emails

    def _get_selected_rows(self) -> list[dict]:
        """Return the party rows currently checked in the invoice selector."""
        selected = [
            self._party_rows[i]
            for i in range(self._invoice_list.count())
            if self._invoice_list.item(i).checkState() == Qt.Checked
        ]
        return selected or [self.row]

    def _refresh_body(self) -> None:
        """Regenerate the message body from currently selected invoices."""
        self.body_edit.setPlainText(
            self.reminder_service.build_message(self.row, invoice_rows=self._get_selected_rows())
        )

    def _pick_from_contacts(self, target_edit: QLineEdit) -> None:
        """Open a multi-select picker from available contact emails and append selections."""
        if not self._available_cc_emails:
            QMessageBox.information(self, "Contacts", "No additional contact emails available for this party.")
            return

        already_selected = set(self._parse_email_field(target_edit.text()))

        dlg = QDialog(self)
        dlg.setWindowTitle("Select Contact Emails")
        dlg.setModal(True)
        dlg.resize(400, 320)
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel("Select emails to add:"))
        lst = QListWidget()
        lst.setSelectionMode(QListWidget.MultiSelection)
        for email in self._available_cc_emails:
            item = QListWidgetItem(email)
            lst.addItem(item)
            if email in already_selected:
                item.setSelected(True)
        v.addWidget(lst)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        v.addWidget(btns)

        if dlg.exec_() != QDialog.Accepted:
            return

        chosen = [item.text() for item in lst.selectedItems()]
        existing = self._parse_email_field(target_edit.text())
        for email in chosen:
            if email not in existing:
                existing.append(email)
        target_edit.setText(", ".join(existing))

    # ------------------------------------------------------------------
    # Send
    # ------------------------------------------------------------------

    def _on_send(self) -> None:
        to_emails = self._parse_email_field(self.to_edit.text())
        if not to_emails:
            QMessageBox.warning(self, "Compose", "At least one To recipient is required.")
            return

        cc_emails = self._parse_email_field(self.cc_edit.text())
        bcc_emails = self._parse_email_field(self.bcc_edit.text())
        subject = self.subject_edit.text().strip() or self.reminder_service.build_subject(self.row)
        body = self.body_edit.toPlainText().strip() or self.reminder_service.build_message(self.row)

        try:
            result = self.reminder_service.send_email(
                self.row,
                self.smtp_settings,
                to_emails=to_emails,
                cc_emails=cc_emails,
                bcc_emails=bcc_emails,
                subject=subject,
                body=body,
            )
            QMessageBox.information(self, "Email Sent", result)
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, "Send Failed", str(exc))


class FollowUpScheduleDialog(QDialog):
    def __init__(self, initial_date: QDate, initial_time: QTime, initial_status: str, initial_channel: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Complete Follow-up")
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("Complete Mandatory Follow-up Details")
        title.setStyleSheet("font-weight: 700; font-size: 14px; color: #9a3412;")
        subtitle = QLabel("Next follow-up date, time, and status are required to save.")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #7c2d12;")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(8)

        self.next_date = DoubleClickDateEdit(initial_date)
        self.next_date.setCalendarPopup(True)
        self.next_date.setDisplayFormat("dd-MM-yyyy")

        self.next_time = QTimeEdit(initial_time)
        self.next_time.setDisplayFormat("hh:mm AP")

        self.status = QComboBox()
        self.status.addItems(["Pending", "Done", "Promise to Pay", "No Response", "Escalated"])
        idx = self.status.findText(initial_status)
        if idx >= 0:
            self.status.setCurrentIndex(idx)

        self.channel = QComboBox()
        self.channel.addItems(["Call", "WhatsApp", "Email"])
        ch_idx = self.channel.findText(initial_channel)
        if ch_idx >= 0:
            self.channel.setCurrentIndex(ch_idx)

        form.addWidget(QLabel("Next Follow-up Date"), 0, 0)
        form.addWidget(self.next_date, 0, 1)
        form.addWidget(QLabel("Next Follow-up Time"), 1, 0)
        form.addWidget(self.next_time, 1, 1)
        form.addWidget(QLabel("Status"), 2, 0)
        form.addWidget(self.status, 2, 1)
        form.addWidget(QLabel("Channel"), 3, 0)
        form.addWidget(self.channel, 3, 1)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_values(self) -> tuple[str, str, str, str]:
        return (
            self.next_date.date().toString("dd-MM-yyyy"),
            self.next_time.time().toString("hh:mm AP"),
            self.status.currentText(),
            self.channel.currentText(),
        )


class FollowUpDialog(QDialog):
    def __init__(
        self,
        row: dict,
        history: list[dict],
        reminder_service,
        company_settings: dict,
        mail_accounts: list[dict] | None = None,
        current_user: dict | None = None,
        party_rows: list[dict] | None = None,
        db=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("followupDialog")
        self.row = dict(row)
        self.history = history
        self.reminder_service = reminder_service
        self.company_settings = company_settings
        self.mail_accounts = [dict(item) for item in (mail_accounts or [])]
        self.current_user = current_user or {}
        self.party_rows = [dict(item) for item in (party_rows or [row])]
        self.db = db
        self.total_pending_amount = float(self.row.get("party_total_pending", self.row.get("pending_amount", 0)) or 0)
        self.total_overdue_amount = float(self.row.get("party_total_overdue", self.row.get("overdue_amount", 0)) or 0)
        self._billwise_row_index = 0
        self.setWindowTitle(f"Follow-up - {row.get('party_name', '')}")
        self.setWindowFlags(self.windowFlags() | Qt.Window | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
        self.setModal(False)
        self.setWindowModality(Qt.NonModal)
        self.setMinimumSize(760, 520)
        self.resize(1180, 680)
        self._final_next_followup_date = self._initial_next_date().toString("dd-MM-yyyy")
        self._final_next_followup_time = self._initial_next_time().toString("hh:mm AP")
        self._final_status = self._initial_status_text()
        self._final_channel_used = self._initial_channel_text()
        self._build_ui()
        self._apply_theme()
        self._load_history()

    def _initial_next_date(self) -> QDate:
        text = str(self.row.get("next_followup_date", "") or "").strip()
        for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                parsed_date = datetime.strptime(text, fmt).date()
                return QDate(parsed_date.year, parsed_date.month, parsed_date.day)
            except ValueError:
                continue
        return QDate.currentDate().addDays(1)

    def _initial_next_time(self) -> QTime:
        next_time = self.row.get("next_followup_time", "")
        try:
            qtime = QTime.fromString(next_time, "hh:mm AP")
            if not qtime.isValid():
                qtime = QTime.fromString(next_time, "HH:mm")
        except Exception:
            qtime = QTime.currentTime()
        if not qtime.isValid():
            qtime = QTime.currentTime()
        return qtime

    def _initial_status_text(self) -> str:
        status = str(self.row.get("status", "Pending") or "Pending")
        allowed = {"Pending", "Done", "Promise to Pay", "No Response", "Escalated"}
        return status if status in allowed else "Pending"

    def _initial_channel_text(self) -> str:
        channel = str(self.row.get("channel_used", "Call") or "Call")
        allowed = {"Call", "WhatsApp", "Email"}
        return channel if channel in allowed else "Call"

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(12, 12, 12, 12)
        outer_layout.setSpacing(8)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        scroll_content = QWidget()
        layout = QVBoxLayout(scroll_content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        scroll_area.setWidget(scroll_content)
        outer_layout.addWidget(scroll_area, 1)

        company_name = self.row.get("company_name", "") or "Nextgen Engineering Services LLp."
        address_text = escape(str(self.row.get("address", "") or "")).replace("\n", "<br>")
        party_name = escape(str(self.row.get("party_name", "") or ""))
        header_row = QHBoxLayout()
        header = QLabel(
            f"<div style='line-height:1.3'>"
            f"<div style='font-size:18px; font-weight:700'>{escape(company_name)}</div>"
            f"<div style='color:#4b5563'>{address_text}</div>"
            f"<div style='margin-top:4px; font-size:16px; font-weight:600'>{party_name}</div>"
            f"</div>"
        )
        header.setObjectName("followupHeader")
        header.setWordWrap(True)
        header_row.addWidget(header, 1)

        amount_cards_widget = QWidget()
        amount_cards_layout = QHBoxLayout(amount_cards_widget)
        amount_cards_layout.setContentsMargins(0, 0, 0, 0)
        amount_cards_layout.setSpacing(10)

        pending_card = QLabel(
            f"<div style='text-align:right'>"
            f"<div style='font-size:12px; color:#78350f; font-weight:600'>PENDING AMOUNT</div>"
            f"<div style='font-size:24px; color:#a16207; font-weight:800'>Rs. {self.total_pending_amount:,.2f}</div>"
            f"</div>"
        )
        pending_card.setObjectName("followupPendingAmountCard")
        pending_card.setMinimumWidth(260)
        pending_card.setAlignment(Qt.AlignRight | Qt.AlignTop)
        amount_cards_layout.addWidget(pending_card, 0)

        overdue_card = QLabel(
            f"<div style='text-align:right'>"
            f"<div style='font-size:12px; color:#4b5563; font-weight:600'>OVERDUE AMOUNT</div>"
            f"<div style='font-size:24px; color:#b91c1c; font-weight:800'>Rs. {self.total_overdue_amount:,.2f}</div>"
            f"</div>"
        )
        overdue_card.setObjectName("followupOverdueCard")
        overdue_card.setMinimumWidth(260)
        overdue_card.setAlignment(Qt.AlignRight | Qt.AlignTop)
        amount_cards_layout.addWidget(overdue_card, 0)
        header_row.addWidget(amount_cards_widget, 0)
        layout.addLayout(header_row)

        followup_by_name = str(self.row.get("followup_by", "") or self.current_user.get("name", "") or "").strip()
        self.followup_by = QLineEdit(followup_by_name)
        self.contact_person = QLineEdit(self._display_primary_text(self.row.get("contact_person", "")))
        self.mobile_no = QLineEdit(self._display_primary_text(self.row.get("mobile_no", "")))
        self.other_contacts = QTableWidget(0, 4)
        self.other_contacts.setHorizontalHeaderLabels(["Contact Name", "Mobile No.", "Department", "Email"])
        self.other_contacts.horizontalHeader().setStretchLastSection(False)
        self.other_contacts.horizontalHeader().setSectionResizeMode(0, self.other_contacts.horizontalHeader().Stretch)
        self.other_contacts.horizontalHeader().setSectionResizeMode(1, self.other_contacts.horizontalHeader().ResizeToContents)
        self.other_contacts.horizontalHeader().setSectionResizeMode(2, self.other_contacts.horizontalHeader().Stretch)
        self.other_contacts.horizontalHeader().setSectionResizeMode(3, self.other_contacts.horizontalHeader().Stretch)
        self.other_contacts.verticalHeader().setVisible(False)
        self.other_contacts.setEditTriggers(QTableWidget.NoEditTriggers)
        self.other_contacts.setSelectionMode(QTableWidget.SingleSelection)
        self.other_contacts.setWordWrap(False)
        self.other_contacts.setColumnHidden(2, False)
        self.other_contacts.setSizePolicy(3, 3)

        self.email = ClickableLineEdit(self.row.get("email", ""))
        self.email.setPlaceholderText("Click to select one or more recipient emails")
        self.email.clicked.connect(self._open_email_picker)
        self.cc_email = ClickableLineEdit(self.row.get("cc_emails", ""))
        self.cc_email.setPlaceholderText("Click to select CC emails (optional)")
        self.cc_email.clicked.connect(self._open_cc_picker)
        self.bcc_email = ClickableLineEdit(self.row.get("bcc_emails", ""))
        self.bcc_email.setPlaceholderText("Click to select BCC emails (optional)")
        self.bcc_email.clicked.connect(self._open_bcc_picker)
        self.sender_account_combo = QComboBox()
        self.invoice_number = QLineEdit(self.row.get("invoice_number", ""))
        self.invoice_date = QLineEdit(self._format_date_display(self.row.get("invoice_date", "")))
        self.credit_period = QLineEdit(self.row.get("credit_period", ""))
        self.today_receipt = QLineEdit(str(self.row.get("today_receipt", 0) or 0))
        self.pending_amount = QLineEdit(str(self.row.get("pending_amount", 0) or 0))
        self.overdue_amount = QLineEdit(str(self.row.get("overdue_amount", 0) or 0))
        self.payment_remarks = QTextEdit(self._format_previous_remarks_display(self.row))
        self.followup_remarks = QTextEdit(self._display_current_followup_remarks(self.row))


        for widget in (
            self.followup_by,
            self.contact_person,
            self.mobile_no,
            self.email,
            self.cc_email,
            self.bcc_email,
            self.invoice_number,
            self.invoice_date,
            self.credit_period,
            self.pending_amount,
            self.overdue_amount,
        ):
            widget.setReadOnly(True)
            widget.setFixedHeight(28)


        self.payment_remarks.setReadOnly(True)
        self.payment_remarks.setFixedHeight(90)
        self.followup_remarks.setFixedHeight(90)

        body_grid = QGridLayout()
        body_grid.setHorizontalSpacing(10)
        body_grid.setVerticalSpacing(8)

        form_box = QGroupBox("Follow-up details")
        form_box.setObjectName("followupFormBox")
        form_layout = QGridLayout(form_box)
        form_layout.setHorizontalSpacing(8)
        form_layout.setVerticalSpacing(6)

        form_layout.addWidget(QLabel("Primary Contact Name"), 0, 0, 1, 1)
        form_layout.addWidget(self.contact_person, 0, 1, 1, 2)
        form_layout.addWidget(QLabel("Primary Contact No."), 0, 3, 1, 1)
        form_layout.addWidget(self.mobile_no, 0, 4, 1, 2)
        form_layout.addWidget(QLabel("Other Contact Details"), 1, 0, 1, 2)
        form_layout.addWidget(self.other_contacts, 1, 2, 4, 4)
        form_layout.addWidget(QLabel("Previous Follow-up Remarks"), 5, 0, 1, 2)
        form_layout.addWidget(self.payment_remarks, 5, 2, 1, 4)
        form_layout.addWidget(QLabel("Follow-up Remarks"), 6, 0, 1, 2)
        form_layout.addWidget(self.followup_remarks, 6, 2, 1, 4)
        form_layout.addWidget(QLabel("Email"), 7, 0, 1, 1)
        form_layout.addWidget(self.email, 7, 1, 1, 5)
        form_layout.addWidget(QLabel("CC"), 8, 0, 1, 1)
        form_layout.addWidget(self.cc_email, 8, 1, 1, 5)
        form_layout.addWidget(QLabel("BCC"), 9, 0, 1, 1)
        form_layout.addWidget(self.bcc_email, 9, 1, 1, 5)
        form_layout.addWidget(QLabel("Send From"), 10, 0, 1, 1)
        form_layout.addWidget(self.sender_account_combo, 10, 1, 1, 5)

        self.contacts_box = QGroupBox("Bills (All Pending)")
        self.contacts_box.setObjectName("followupBillsBox")
        contacts_layout = QVBoxLayout(self.contacts_box)
        contacts_layout.setContentsMargins(8, 8, 8, 8)
        contacts_layout.setSpacing(6)
        filter_row = QHBoxLayout()
        self.overdues_only_check = QCheckBox("Overdues")
        self.overdues_only_check.toggled.connect(self._on_overdues_filter_toggled)
        filter_row.addWidget(self.overdues_only_check)
        filter_row.addStretch(1)
        contacts_layout.addLayout(filter_row)
        self.due_bills_table = QTableWidget(0, 6)
        self.due_bills_table.setHorizontalHeaderLabels(["Sr No", "Invoice No.", "Pending Amount", "Overdue Amount", "Credit Period", "Overdue Days"])
        self.due_bills_table.horizontalHeader().setStretchLastSection(False)
        self.due_bills_table.horizontalHeader().setSectionResizeMode(0, self.due_bills_table.horizontalHeader().ResizeToContents)
        self.due_bills_table.horizontalHeader().setSectionResizeMode(1, self.due_bills_table.horizontalHeader().Stretch)
        self.due_bills_table.horizontalHeader().setSectionResizeMode(2, self.due_bills_table.horizontalHeader().ResizeToContents)
        self.due_bills_table.horizontalHeader().setSectionResizeMode(3, self.due_bills_table.horizontalHeader().ResizeToContents)
        self.due_bills_table.horizontalHeader().setSectionResizeMode(4, self.due_bills_table.horizontalHeader().ResizeToContents)
        self.due_bills_table.horizontalHeader().setSectionResizeMode(5, self.due_bills_table.horizontalHeader().ResizeToContents)
        self.due_bills_table.verticalHeader().setVisible(False)
        self.due_bills_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.due_bills_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.due_bills_table.setAlternatingRowColors(True)
        self.due_bills_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.due_bills_table.setColumnWidth(0, 48)
        self.due_bills_table.setColumnWidth(2, 108)
        self.due_bills_table.setColumnWidth(3, 108)
        self.due_bills_table.setColumnWidth(4, 88)
        self.due_bills_table.setColumnWidth(5, 84)

        self.due_bill_records = self._extract_due_bill_rows(self.row, self.party_rows)
        self._visible_due_bill_records: list[dict] = list(self.due_bill_records)
        self.due_bills_table.setSizePolicy(3, 3)
        self._populate_due_bills_table()
        self.due_bills_table.cellClicked.connect(self._sync_selected_due_bill)

        contacts_layout.addWidget(self.due_bills_table, 1)

        right_column_layout = QVBoxLayout()
        right_column_layout.setContentsMargins(0, 0, 0, 0)
        right_column_layout.setSpacing(8)
        right_column_layout.addWidget(self.contacts_box, 1)

        body_grid.addWidget(form_box, 0, 0)
        body_grid.addLayout(right_column_layout, 0, 1)
        body_grid.setColumnStretch(0, 3)
        body_grid.setColumnStretch(1, 2)
        body_grid.setRowStretch(0, 1)
        layout.addLayout(body_grid)

        history_label = QLabel("Previous Follow-up Details")
        history_label.setObjectName("followupHistoryLabel")
        layout.addWidget(history_label)
        self.history_table = QTableWidget(0, 7)
        self.history_table.setHorizontalHeaderLabels(
            ["Date", "Time", "By", "Contact", "Follow-up Remarks", "Next", "Channel"]
        )
        self.history_table.horizontalHeader().setStretchLastSection(False)
        self.history_table.horizontalHeader().setSectionResizeMode(4, self.history_table.horizontalHeader().Stretch)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.history_table.setAlternatingRowColors(True)
        self.history_table.setFixedHeight(230)
        layout.addWidget(self.history_table)

        actions = QHBoxLayout()
        save_buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save_buttons.accepted.connect(self._on_save_clicked)
        save_buttons.rejected.connect(self.reject)

        save_button = save_buttons.button(QDialogButtonBox.Save)
        cancel_button = save_buttons.button(QDialogButtonBox.Cancel)
        if save_button:
            save_button.setProperty("role", "followup-save")
        if cancel_button:
            cancel_button.setProperty("role", "followup-cancel")

        whatsapp_btn = save_buttons.addButton("WhatsApp Web", QDialogButtonBox.ActionRole)
        email_btn = save_buttons.addButton("Send Email", QDialogButtonBox.ActionRole)
        assign_btn = save_buttons.addButton("Assign", QDialogButtonBox.ActionRole)
        whatsapp_btn.setProperty("role", "followup-whatsapp")
        email_btn.setProperty("role", "followup-email")
        assign_btn.setProperty("role", "followup-save")
        whatsapp_btn.clicked.connect(self._send_whatsapp)
        email_btn.clicked.connect(self._send_email)
        assign_btn.clicked.connect(self._open_assign_dialog)

        for button in (save_button, cancel_button, whatsapp_btn, email_btn, assign_btn):
            if button is not None:
                button.style().unpolish(button)
                button.style().polish(button)

        actions.addWidget(save_buttons)
        outer_layout.addLayout(actions)

        self._populate_other_contacts_table(self.row.get("other_contacts", ""))
        self._set_selected_emails_from_text(str(self.row.get("email", "") or ""))
        self._populate_sender_accounts()

        # Keep compatibility controls available for existing tests/flows.
        self.next_date = DoubleClickDateEdit(self._initial_next_date())
        self.next_date.setCalendarPopup(True)
        self.next_date.setDisplayFormat("dd-MM-yyyy")
        self.next_time = QTimeEdit(self._initial_next_time())
        self.next_time.setDisplayFormat("hh:mm AP")
        self.status = QComboBox()
        self.status.addItems(["Pending", "Done", "Promise to Pay", "No Response", "Escalated"])
        status_index = self.status.findText(self._initial_status_text())
        if status_index >= 0:
            self.status.setCurrentIndex(status_index)
        self.channel = QComboBox()
        self.channel.addItems(["Call", "WhatsApp", "Email"])
        channel_index = self.channel.findText(self._initial_channel_text())
        if channel_index >= 0:
            self.channel.setCurrentIndex(channel_index)

        for widget in (self.next_date, self.next_time, self.status, self.channel):
            widget.setVisible(False)

    def _on_save_clicked(self) -> None:
        schedule_dialog = FollowUpScheduleDialog(
            initial_date=self._initial_next_date(),
            initial_time=self._initial_next_time(),
            initial_status=self._initial_status_text(),
            initial_channel=self._initial_channel_text(),
            parent=self,
        )
        if schedule_dialog.exec_() != QDialog.Accepted:
            return

        next_date, next_time, status, channel = schedule_dialog.get_values()
        if not next_date.strip() or not next_time.strip() or not status.strip() or not channel.strip():
            QMessageBox.warning(self, "Required", "Date, time, status, and channel are mandatory to save follow-up.")
            return

        self._final_next_followup_date = next_date
        self._final_next_followup_time = next_time
        self._final_status = status
        self._final_channel_used = channel
        self.accept()

    def _populate_sender_accounts(self) -> None:
        self.sender_account_combo.clear()
        for account in self.mail_accounts:
            label = f"{account.get('display_name', '')} <{account.get('from_email', '')}>"
            self.sender_account_combo.addItem(label, account)
        if self.sender_account_combo.count() == 0:
            self.sender_account_combo.addItem("No assigned sender accounts", None)
            self.sender_account_combo.setEnabled(False)
        else:
            self.sender_account_combo.setEnabled(True)

    def _apply_theme(self) -> None:
        self.setStyleSheet(
            """
            QDialog#followupDialog {
                background-color: #fff7ed;
                border: 1px solid #fdba74;
                border-radius: 16px;
            }
            QDialog#followupDialog QLabel {
                color: #7c2d12;
                background: transparent;
                border: none;
            }
            QDialog#followupDialog QLabel#followupHeader {
                background: #fffbeb;
                border: 1px solid #fed7aa;
                border-radius: 12px;
                padding: 12px;
            }
            QDialog#followupDialog QLabel#followupPendingAmountCard {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #fefce8, stop:1 #fef3c7);
                border: 1px solid #f59e0b;
                border-radius: 12px;
                padding: 12px;
            }
            QDialog#followupDialog QLabel#followupOverdueCard {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #fff1f2, stop:1 #ffedd5);
                border: 1px solid #fdba74;
                border-radius: 12px;
                padding: 12px;
            }
            QDialog#followupDialog QGroupBox {
                font-weight: 700;
                border: 1px solid #fdba74;
                border-radius: 12px;
                margin-top: 12px;
                padding-top: 10px;
                background-color: rgba(255, 255, 255, 0.92);
            }
            QDialog#followupDialog QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: #9a3412;
            }
            QDialog#followupDialog QLineEdit,
            QDialog#followupDialog QTextEdit,
            QDialog#followupDialog QComboBox,
            QDialog#followupDialog QDateEdit,
            QDialog#followupDialog QTimeEdit,
            QDialog#followupDialog QTableWidget {
                background-color: #fffdf8;
                border: 1px solid #fdba74;
                border-radius: 8px;
                padding: 4px 6px;
                color: #431407;
            }
            QDialog#followupDialog QHeaderView::section {
                background-color: #ea580c;
                color: white;
                padding: 6px;
                border: none;
            }
            QDialog#followupDialog QPushButton {
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px 14px;
                font-weight: 700;
            }
            QDialog#followupDialog QPushButton[role="followup-save"] { background-color: #ea580c; }
            QDialog#followupDialog QPushButton[role="followup-save"]:hover { background-color: #c2410c; }
            QDialog#followupDialog QPushButton[role="followup-cancel"] { background-color: #78716c; }
            QDialog#followupDialog QPushButton[role="followup-cancel"]:hover { background-color: #57534e; }
            QDialog#followupDialog QPushButton[role="followup-whatsapp"] { background-color: #16a34a; }
            QDialog#followupDialog QPushButton[role="followup-whatsapp"]:hover { background-color: #15803d; }
            QDialog#followupDialog QPushButton[role="followup-email"] { background-color: #0284c7; }
            QDialog#followupDialog QPushButton[role="followup-email"]:hover { background-color: #0369a1; }
            """
        )

    @staticmethod
    def _add_labeled_widget(layout: QGridLayout, row: int, column: int, label_text: str, widget) -> None:
        label = QLabel(label_text)
        label.setStyleSheet("font-weight: 600;")
        layout.addWidget(label, row, column)
        layout.addWidget(widget, row, column + 1)

    def eventFilter(self, obj, event):
        return super().eventFilter(obj, event)

    @staticmethod
    def _normalize_email(email: str) -> str:
        """Preserve email case exactly as received from TDL/user input."""
        return str(email or "").strip()

    @staticmethod
    def _split_email_values(value: str | None) -> list[str]:
        emails: list[str] = []
        seen: set[str] = set()
        for token in re.split(r"[\r\n,;| ]+", str(value or "")):
            candidate = token.strip()
            if not candidate:
                continue
            preserved = FollowUpDialog._normalize_email(candidate)
            if re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", preserved):
                key = preserved.lower()
                if key not in seen:
                    seen.add(key)
                    emails.append(preserved)
        return emails

    @classmethod
    def _parse_other_contact_line(cls, line: str) -> tuple[str, str, str, str]:
        text = str(line or "").strip()
        if not text:
            return "", "", "", ""

        parts = [part.strip() for part in re.split(r"\s{2,}|\t+", text) if part.strip()]
        if len(parts) >= 4:
            name = parts[0]
            mobile = parts[1]
            email_values = cls._split_email_values(parts[-1])
            email = email_values[0] if email_values else ""
            department = " ".join(parts[2:-1] if email else parts[2:])
            return name, mobile, department, email
        if len(parts) == 3:
            email_values = cls._split_email_values(parts[2])
            if email_values:
                return parts[0], parts[1], "", email_values[0]
            return parts[0], parts[1], parts[2], ""
        if len(parts) == 2:
            return parts[0], parts[1], "", ""

        tokens = [tok for tok in re.split(r"\s+", text) if tok]
        if not tokens:
            return "", "", "", ""

        email = ""
        email_index = -1
        for idx, token in enumerate(tokens):
            if cls._split_email_values(token):
                email = cls._split_email_values(token)[0]
                email_index = idx
                break

        mobile = ""
        mobile_index = -1
        for idx, token in enumerate(tokens):
            digits = re.sub(r"[^0-9+]", "", token)
            if len(re.sub(r"\D", "", digits)) >= 7:
                mobile = digits
                mobile_index = idx
                break

        name = tokens[0]
        remaining: list[str] = []
        for idx, token in enumerate(tokens[1:], start=1):
            if idx in {email_index, mobile_index}:
                continue
            remaining.append(token)
        department = " ".join(remaining)
        return name, mobile, department, email

    @classmethod
    def _parse_other_contacts_rows(cls, raw_value: str | None) -> list[tuple[str, str, str, str]]:
        rows: list[tuple[str, str, str, str]] = []
        seen: set[tuple[str, str, str, str]] = set()
        for raw_line in str(raw_value or "").splitlines():
            parsed = cls._parse_other_contact_line(raw_line)
            if not any(parsed):
                continue
            if parsed in seen:
                continue
            seen.add(parsed)
            rows.append(parsed)
        return rows

    def _populate_other_contacts_table(self, raw_value: str | None) -> None:
        contact_rows = self._parse_other_contacts_rows(raw_value)
        self.other_contacts.clearContents()
        self.other_contacts.setRowCount(len(contact_rows))
        for row_idx, (name, mobile, department, email) in enumerate(contact_rows):
            values = [name, mobile, department, email]
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.other_contacts.setItem(row_idx, col_idx, item)
        self.other_contacts.resizeRowsToContents()

    def _collect_available_emails(self) -> list[str]:
        emails: list[str] = []
        seen: set[str] = set()
        
        def _add_email(email: str) -> None:
            preserved = self._normalize_email(email.strip())
            if not preserved:
                return
            key = preserved.lower()
            if key not in seen:
                seen.add(key)
                emails.append(preserved)

        for value in (self.email.text(), self.row.get("email", "")):
            for email in self._split_email_values(value):
                _add_email(email)

        for row_idx in range(self.other_contacts.rowCount()):
            email_item = self.other_contacts.item(row_idx, 3)
            email_text = email_item.text() if email_item else ""
            for email in self._split_email_values(email_text):
                _add_email(email)

        raw_other = str(self.row.get("other_contacts", "") or "")
        for email in self._split_email_values(raw_other):
            _add_email(email)
        
        return emails

    def _set_selected_emails_from_text(self, value: str | None) -> None:
        selected = self._split_email_values(value)
        self.email.setText(", ".join(selected))

    def _open_email_picker_for(self, target_field: ClickableLineEdit, title: str, prompt: str) -> None:
        available_emails = self._collect_available_emails()
        if not available_emails:
            QMessageBox.information(self, "Email", "No email addresses found in primary or other contacts.")
            return

        selected_set = set(self._split_email_values(target_field.text()))

        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setModal(True)
        picker_layout = QVBoxLayout(dialog)
        picker_layout.addWidget(QLabel(prompt))

        email_list = QListWidget()
        email_list.setSelectionMode(QListWidget.MultiSelection)
        for email in available_emails:
            item = QListWidgetItem(email)
            email_list.addItem(item)
            if email in selected_set:
                item.setSelected(True)
        picker_layout.addWidget(email_list)

        controls = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        controls.accepted.connect(dialog.accept)
        controls.rejected.connect(dialog.reject)
        picker_layout.addWidget(controls)

        if dialog.exec_() != QDialog.Accepted:
            return

        selected = [item.text() for item in email_list.selectedItems()]
        target_field.setText(", ".join(selected))

    def _open_email_picker(self) -> None:
        self._open_email_picker_for(self.email, "Select Recipients", "Select one or more recipient emails:")

    def _open_cc_picker(self) -> None:
        self._open_email_picker_for(self.cc_email, "Select CC Recipients", "Select one or more CC emails:")

    def _open_bcc_picker(self) -> None:
        self._open_email_picker_for(self.bcc_email, "Select BCC Recipients", "Select one or more BCC emails:")

    def _on_overdues_filter_toggled(self, _checked: bool) -> None:
        self._populate_due_bills_table()

    def _open_calendar_popup(self) -> None:
        self.next_date.open_calendar()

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
    def _display_previous_remarks(cls, item: dict) -> str:
        previous_remarks = str(item.get("payment_remarks", "") or "").strip()
        current_followup_remarks = str(item.get("followup_remarks", "") or "").strip()
        next_followup_date = cls._parse_date_value(item.get("next_followup_date", ""))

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

    def _format_datetime_display(self, value: str | None) -> str:
        text = str(value or "").strip()
        if not text:
            return ""

        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                parsed = datetime.strptime(text, fmt)
                return parsed.strftime("%d-%m-%Y %I:%M %p")
            except ValueError:
                continue

        iso_candidate = text.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(iso_candidate)
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone()
            return parsed.strftime("%d-%m-%Y %I:%M %p")
        except ValueError:
            pass

        return text

    def _format_followup_at_parts(self, value: str | None) -> tuple[str, str]:
        formatted = self._format_datetime_display(value)
        if not formatted:
            return "", ""
        for fmt in ("%d-%m-%Y %I:%M %p", "%d-%m-%Y %I:%M:%S %p"):
            try:
                parsed = datetime.strptime(formatted, fmt)
                return parsed.strftime("%d-%m-%Y"), parsed.strftime("%I:%M %p")
            except ValueError:
                continue
        return formatted, ""

    def _format_previous_remarks_display(self, item: dict) -> str:
        # Mirror due-date roll behavior for cloud payloads where backend roll is delayed.
        remarks = self._display_previous_remarks(item)
        if not remarks:
            return ""
        followup_at = self._format_datetime_display(item.get("followup_at", ""))
        return f"{followup_at}\n{remarks}".strip() if followup_at else remarks

    @staticmethod
    def _split_contact_values(value: str | None) -> list[str]:
        return [item.strip() for item in re.split(r"[\r\n,;|]+", str(value or "")) if item.strip()]

    @classmethod
    def _display_primary_text(cls, value: str | None) -> str:
        items = cls._split_contact_values(value)
        return items[0] if items else ""

    @classmethod
    def _extract_contact_rows(cls, contact_names: str | None, mobile_numbers: str | None, limit: int = 5) -> list[tuple[str, str]]:
        names = cls._split_contact_values(contact_names)
        numbers = cls._split_contact_values(mobile_numbers)
        total = min(max(len(names), len(numbers)), limit)
        return [
            (
                names[idx] if idx < len(names) else "",
                numbers[idx] if idx < len(numbers) else "",
            )
            for idx in range(total)
        ]

    @classmethod
    def _extract_due_bill_rows(cls, row: dict, party_rows: list[dict] | None = None) -> list[dict]:
        candidates = [dict(item) for item in (party_rows or [row])]
        target_party = str(row.get("party_name", "") or "").strip().casefold()
        target_company = str(row.get("company_name", "") or "").strip().casefold()

        filtered: list[dict] = []
        for item in candidates:
            if str(item.get("party_name", "") or "").strip().casefold() != target_party:
                continue
            item_company = str(item.get("company_name", "") or "").strip().casefold()
            if target_company and item_company and item_company != target_company:
                continue
            pending_amount = float(item.get("pending_amount", 0) or 0)
            overdue_amount = float(item.get("overdue_amount", 0) or 0)
            if pending_amount <= 0 and overdue_amount <= 0:
                continue
            filtered.append(item)

        if not filtered:
            filtered = [dict(row)]

        return filtered

    def _filtered_due_bill_rows(self) -> list[dict]:
        if not getattr(self, "overdues_only_check", None) or not self.overdues_only_check.isChecked():
            return list(self.due_bill_records)

        filtered: list[dict] = []
        for bill in self.due_bill_records:
            overdue_amount = float(bill.get("overdue_amount", 0) or 0)
            overdue_days = int(bill.get("overdue_days", 0) or 0)
            if overdue_amount > 0 or overdue_days > 0:
                filtered.append(bill)
        return filtered

    def _populate_due_bills_table(self) -> None:
        self._visible_due_bill_records = self._filtered_due_bill_rows()
        self.due_bills_table.clearContents()
        self.due_bills_table.setRowCount(len(self._visible_due_bill_records))
        for row_idx, bill in enumerate(self._visible_due_bill_records):
            pending = float(bill.get("pending_amount", 0) or 0)
            overdue = float(bill.get("overdue_amount", 0) or 0)
            overdue_days = int(bill.get("overdue_days", 0) or 0)
            credit_period = str(bill.get("credit_period", "") or "")
            values = [
                str(row_idx + 1),
                str(bill.get("invoice_number", "") or "-"),
                f"Rs. {pending:,.2f}" if pending > 0 else "",
                f"Rs. {overdue:,.2f}" if overdue > 0 else "",
                credit_period,
                str(overdue_days) if overdue_days > 0 else "",
            ]
            for col_idx, value in enumerate(values):
                self.due_bills_table.setItem(row_idx, col_idx, QTableWidgetItem(value))

        if self._visible_due_bill_records:
            default_index = 0
            current_sync = str(self.row.get("sync_key", "") or "")
            for index, bill in enumerate(self._visible_due_bill_records):
                if str(bill.get("sync_key", "") or "") == current_sync:
                    default_index = index
                    break
            self._billwise_row_index = default_index
            self.due_bills_table.selectRow(default_index)
            self._sync_selected_due_bill(default_index, 0)
        else:
            self._billwise_row_index = -1

    def _sync_selected_due_bill(self, row_index: int, _column: int) -> None:
        if row_index < 0 or row_index >= len(self._visible_due_bill_records):
            return
        self._billwise_row_index = row_index
        selected = dict(self._visible_due_bill_records[row_index])
        self.row.update(selected)
        self.contact_person.setText(self._display_primary_text(selected.get("contact_person", "")))
        self.mobile_no.setText(self._display_primary_text(selected.get("mobile_no", "")))
        self._populate_other_contacts_table(str(selected.get("other_contacts", "") or ""))
        self._set_selected_emails_from_text(str(selected.get("email", "") or ""))
        self.invoice_number.setText(str(selected.get("invoice_number", "") or ""))
        self.invoice_date.setText(self._format_date_display(selected.get("invoice_date", "")))
        self.credit_period.setText(str(selected.get("credit_period", "") or ""))
        self.today_receipt.setText(str(selected.get("today_receipt", 0) or 0))
        self.pending_amount.setText(str(selected.get("pending_amount", 0) or 0))
        self.overdue_amount.setText(str(selected.get("overdue_amount", 0) or 0))
        self.payment_remarks.setPlainText(self._format_previous_remarks_display(selected))
        self.followup_remarks.setPlainText(self._display_current_followup_remarks(selected))
        self._final_status = str(selected.get("status", "Pending") or "Pending")

    @classmethod
    def _merge_primary_value(cls, original: str | None, primary_value: str, limit: int = 5) -> str:
        items = cls._split_contact_values(original)
        cleaned_primary = primary_value.strip()
        if cleaned_primary:
            if items:
                items[0] = cleaned_primary
            else:
                items = [cleaned_primary]
        elif items:
            items = items[1:]
        return "\n".join(items[:limit])

    def _load_history(self) -> None:
        self.history_table.setRowCount(len(self.history))
        for row_idx, item in enumerate(self.history):
            followup_date, followup_time = self._format_followup_at_parts(item.get("followup_at", ""))
            values = [
                followup_date,
                followup_time,
                item.get("followup_by", ""),
                item.get("contact_person", ""),
                item.get("followup_remarks", "") or item.get("payment_remarks", ""),
                f"{self._format_date_display(item.get('next_followup_date', ''))} {item.get('next_followup_time', '')}".strip(),
                item.get("channel_used", "Call"),
            ]
            for col_idx, value in enumerate(values):
                self.history_table.setItem(row_idx, col_idx, QTableWidgetItem(str(value)))
        self.history_table.resizeRowsToContents()

    def _delete_history_entry(self, history_id: int, row_idx: int) -> None:
        if not self.db or not history_id:
            return
        confirm = QMessageBox.question(
            self,
            "Delete history",
            "Delete this follow-up history entry?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        self.db.delete_followup_history_entry(history_id)
        self.history = [item for item in self.history if int(item.get("id", 0) or 0) != history_id]
        self._load_history()

    def get_payload(self) -> dict:
        payload = dict(self.row)
        effective_previous_remarks = self._display_previous_remarks(self.row)
        # Preserve the source invoice identity; the dialog field is display-formatted.
        payload.update(
            {
                "party_name": self.row.get("party_name", ""),
                "followup_by": self.followup_by.text().strip(),
                "contact_person": self._merge_primary_value(self.row.get("contact_person", ""), self.contact_person.text()),
                "mobile_no": self._merge_primary_value(self.row.get("mobile_no", ""), self.mobile_no.text()),
                "address": self.row.get("address", "").strip(),
                "email": self.email.text().strip(),
                "cc_emails": self.cc_email.text().strip(),
                "bcc_emails": self.bcc_email.text().strip(),
                "invoice_number": self.invoice_number.text().strip(),
                "invoice_date": str(self.row.get("invoice_date", "") or "").strip(),
                "credit_period": self.credit_period.text().strip(),
                "salesperson": str(self.row.get("salesperson", "") or "").strip(),
                "today_receipt": float(self.today_receipt.text() or 0),
                "pending_amount": float(self.pending_amount.text() or 0),
                "overdue_amount": float(self.overdue_amount.text() or 0),
                "payment_remarks": effective_previous_remarks,
                "followup_remarks": self.followup_remarks.toPlainText().strip(),
                "next_followup_date": self._final_next_followup_date,
                "next_followup_time": self._final_next_followup_time,
                "channel_used": self._final_channel_used,
                "status": self._final_status,
            }
        )
        return payload

    def _send_whatsapp(self) -> None:
        try:
            self.reminder_service.open_whatsapp_web(self.get_payload())
            QMessageBox.information(self, "WhatsApp", "WhatsApp Web opened successfully.")
        except Exception as exc:
            QMessageBox.warning(self, "WhatsApp", str(exc))

    def _send_email(self) -> None:
        selected_account = self.sender_account_combo.currentData()
        if not selected_account:
            QMessageBox.warning(
                self,
                "No Mail Account",
                "No sender account assigned. Please contact the admin to assign a mail account.",
            )
            return

        smtp_settings = {
            "display_name": selected_account.get("display_name", ""),
            "smtp_host": selected_account.get("smtp_host", ""),
            "smtp_port": selected_account.get("smtp_port", 587),
            "smtp_user": selected_account.get("smtp_user", ""),
            "smtp_password": selected_account.get("smtp_password", ""),
            "from_email": selected_account.get("from_email", ""),
        }

        # To — from the selected emails field
        to_emails = self._split_email_values(self.email.text())

        # CC — dialog field (user-selected) merged with account default_cc
        to_set = set(to_emails)
        cc_from_dialog = self._split_email_values(self.cc_email.text())
        cc_from_account = self._split_email_values(selected_account.get("default_cc", ""))
        seen_cc: set[str] = set()
        cc_emails: list[str] = []
        for e in cc_from_dialog + cc_from_account:
            if e not in to_set and e.lower() not in seen_cc:
                seen_cc.add(e.lower())
                cc_emails.append(e)

        # BCC — dialog field merged with account default_bcc
        bcc_from_dialog = self._split_email_values(self.bcc_email.text())
        bcc_from_account = self._split_email_values(selected_account.get("default_bcc", ""))
        seen_bcc: set[str] = set()
        bcc_emails: list[str] = []
        for e in bcc_from_dialog + bcc_from_account:
            if e.lower() not in seen_bcc:
                seen_bcc.add(e.lower())
                bcc_emails.append(e)

        # Available extras for the "From Contacts" picker inside compose dialog
        available_cc = [e for e in self._collect_available_emails() if e not in to_set]

        compose = EmailComposeDialog(
            reminder_service=self.reminder_service,
            smtp_settings=smtp_settings,
            row=self.get_payload(),
            to_emails=to_emails,
            cc_emails=cc_emails,
            bcc_emails=bcc_emails,
            available_cc_emails=available_cc,
            party_rows=self.party_rows,
            parent=self,
        )
        compose.exec_()

    def _open_assign_dialog(self) -> None:
        if not self.db:
            QMessageBox.warning(self, "Assign", "Database is not available.")
            return

        assignees = self.db.get_active_user_names()
        dialog = AssignmentDialog(self.get_payload(), assignees, parent=self)
        if dialog.exec_() != QDialog.Accepted:
            return

        task_payload = dialog.get_payload()
        task_payload["status"] = "Open"
        actor_username = str(self.current_user.get("username", "") or "").strip()
        self.db.save_task(task_payload, actor_username=actor_username)
        parent = self.parent()
        if parent is not None and hasattr(parent, "_refresh_notifications"):
            try:
                parent._refresh_notifications()
            except Exception:
                pass
        QMessageBox.information(self, "Assign", "Assignment created successfully.")

