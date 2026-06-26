from __future__ import annotations

import re
import smtplib
import webbrowser
from email.message import EmailMessage
from urllib.parse import quote


class ReminderService:
    @staticmethod
    def _normalize_email(email: str) -> str:
        """Preserve email case exactly as supplied by TDL/user input."""
        return str(email or "").strip()

    @staticmethod
    def _split_emails(value: str | None) -> list[str]:
        emails: list[str] = []
        seen: set[str] = set()
        for token in re.split(r"[\r\n,;| ]+", str(value or "")):
            candidate = token.strip()
            if not candidate:
                continue
            preserved = ReminderService._normalize_email(candidate)
            if re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", preserved):
                key = preserved.lower()
                if key not in seen:
                    seen.add(key)
                    emails.append(preserved)
        return emails

    @staticmethod
    def build_subject(row: dict) -> str:
        party = row.get("party_name", "")
        
        base = f"Sub: Urgent Payment Reminder"
        if party:
            base += f" - {party}"
       
        return base

    @staticmethod
    def build_message(row: dict, invoice_rows: list[dict] | None = None) -> str:
        """Build a professional plain-text payment reminder email body.

        Args:
            row: Primary row supplying party name, company, and signature info.
            invoice_rows: List of invoice rows to include in the table.  When
                omitted, ``row`` itself is used as the single invoice entry.
        """
        party = row.get("party_name", "Sir / Madam")
        company = str(row.get("company_name", "") or "").strip()
        signature_name = str(row.get("company_mailing_name", "") or row.get("mailing_name", "") or company).strip()
        signature_address = str(row.get("company_address", "") or row.get("mailing_address", "") or "").strip()
        employee_name = str(
            row.get("followup_employee_name", "")
            or row.get("followup_by", "")
            or row.get("contact_person", "")
            or ""
        ).strip()
        employee_phone = str(row.get("followup_employee_phone", "") or "").strip()
        company_email = str(row.get("company_email", "") or "").strip()
        company_contact_no = str(row.get("company_contact_no", "") or "").strip()

        all_invoice_rows = invoice_rows if invoice_rows else [row]

        HDR = ("Invoice No.", "Invoice Date", "Due Date", "Pending Amount", "Overdue Amount")

        data_rows: list[tuple[str, str, str, str, str]] = []
        total_pending = 0.0
        total_overdue = 0.0
        for r in all_invoice_rows:
            inv_no = str(r.get("invoice_number", "") or "").strip() or "-"
            inv_date = str(r.get("invoice_date", "") or "").strip() or "-"
            due_date = str(r.get("due_date", "") or "").strip() or "-"
            pending = float(r.get("pending_amount", 0) or 0)
            overdue = float(r.get("overdue_amount", 0) or 0)
            total_pending += pending
            total_overdue += overdue
            data_rows.append(
                (
                    inv_no,
                    inv_date,
                    due_date,
                    f"Rs. {pending:,.2f}" if pending > 0 else "-",
                    f"Rs. {overdue:,.2f}" if overdue > 0 else "-",
                )
            )

        col_widths = [len(h) for h in HDR]
        for dr in data_rows:
            for i, v in enumerate(dr):
                col_widths[i] = max(col_widths[i], len(v))

        SEP = "    "    # 4-space column gap
        INDENT = "    "  # 4-space left indent

        def _fmt_row(cells: tuple[str, ...]) -> str:
            return INDENT + SEP.join(f"{c:<{w}}" for c, w in zip(cells, col_widths))

        separator = INDENT + SEP.join("-" * w for w in col_widths)

        lines: list[str] = [
            f"Dear {party},",
            "",
            "Sub: Urgent Payment Reminder",
            "",
            "We are sending herewith a payment reminder. Please find the following outstanding details "
            "and arrange to make payment for overdue bills on an urgent basis.",
            "",
            "Outstanding Details:",
            "",
            _fmt_row(HDR),
            separator,
        ]
        for dr in data_rows:
            lines.append(_fmt_row(dr))

        lines += [
            "",
            "Outstanding Totals:",
            "",
            f"{INDENT}{'Metric':<20}{'Amount'}",
            f"{INDENT}{'-' * 20}    {'-' * 20}",
            f"{INDENT}{'Total Pending Amount':<20}Rs. {total_pending:,.2f}",
            f"{INDENT}{'Total Overdue Amount':<20}Rs. {total_overdue:,.2f}",
            "",
            "Requesting you to kindly clear all outstanding dues at the earliest.",
            "",
            "For any techno-commercial clarification please feel free to contact us.",
            "",
            "With Best Regards,",
        ]
        if employee_name:
            lines.append(employee_name)
        if employee_phone:
            lines.extend([part.strip() for part in re.split(r"[\r\n]+", employee_phone) if part.strip()])
        if signature_name or company_email or company_contact_no or signature_address:
            lines.append("")
        if signature_name:
            lines.append(signature_name)
        if company_email:
            lines.extend([part.strip() for part in re.split(r"[\r\n,;]+", company_email) if part.strip()])
        if company_contact_no:
            lines.extend([part.strip() for part in re.split(r"[\r\n]+", company_contact_no) if part.strip()])
        if signature_address:
            lines.extend([part.strip() for part in re.split(r"[\r\n]+", signature_address) if part.strip()])

        return "\n".join(lines)

    def open_whatsapp_web(self, row: dict) -> str:
        raw_mobile = str(row.get("mobile_no", "") or "")
        number = ""
        for part in re.split(r"[\r\n,;|]+", raw_mobile):
            digits = "".join(ch for ch in part if ch.isdigit())
            if digits:
                number = digits
                break
        if not number:
            raise ValueError("Mobile number is missing for WhatsApp reminder.")
        if len(number) == 10:
            number = "91" + number
        url = f"https://wa.me/{number}?text={quote(self.build_message(row))}"
        webbrowser.open(url)
        return f"WhatsApp Web opened for {row.get('party_name', 'customer')}."

    def send_email(
        self,
        row: dict,
        settings: dict,
        *,
        to_emails: list[str] | None = None,
        cc_emails: list[str] | None = None,
        bcc_emails: list[str] | None = None,
        subject: str | None = None,
        body: str | None = None,
    ) -> str:
        """Send a payment reminder email.

        Args:
            row: The followup row data (used for fallback To, subject, body).
            settings: SMTP settings dict.
            to_emails: Explicit To recipients (overrides row email if given).
            cc_emails: CC recipients.
            bcc_emails: BCC recipients (hidden from other recipients).
            subject: Custom subject (overrides auto-generated if given).
            body: Custom body (overrides auto-generated if given).
        """
        recipients = to_emails if to_emails is not None else self._split_emails(row.get("email", ""))
        if not recipients:
            raise ValueError("No recipient email address available.")

        host = settings.get("smtp_host", "").strip()
        username = settings.get("smtp_user", "").strip()
        password = settings.get("smtp_password", "").strip()
        sender_email = settings.get("from_email", username).strip()
        display_name = settings.get("display_name", "").strip()
        port = int(settings.get("smtp_port", 587) or 587)

        if not host or not username or not password:
            raise ValueError("SMTP host, user, and password are required. Please check mail account settings.")

        from_header = f"{display_name} <{sender_email}>" if display_name else sender_email

        msg = EmailMessage()
        msg["Subject"] = subject if subject is not None else self.build_subject(row)
        msg["From"] = from_header
        msg["To"] = ", ".join(recipients)

        resolved_cc = [e for e in (cc_emails or []) if e not in recipients]
        if resolved_cc:
            msg["Cc"] = ", ".join(resolved_cc)

        resolved_bcc = [e for e in (bcc_emails or []) if e not in recipients and e not in resolved_cc]

        msg.set_content(body if body is not None else self.build_message(row))

        all_recipients = recipients + resolved_cc + resolved_bcc

        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(username, password)
            server.sendmail(from_header, all_recipients, msg.as_string())

        result_parts = [f"To: {', '.join(recipients)}"]
        if resolved_cc:
            result_parts.append(f"CC: {', '.join(resolved_cc)}")
        if resolved_bcc:
            result_parts.append(f"BCC: {len(resolved_bcc)} recipient(s)")
        return "Email sent successfully.\n" + "\n".join(result_parts)

    def send_sms(self, row: dict, settings: dict) -> str:
        raise ValueError("Direct SMS sending is not available without an external SMS gateway. Use Email or WhatsApp Web.")
