from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import deque
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4


class DatabaseManager:
    _ALLOWED_FOLLOWUP_STATUSES = {"Pending", "Done", "Promise to Pay", "No Response", "Escalated"}
    _ALLOWED_FOLLOWUP_CHANNELS = {"Call", "WhatsApp", "Email"}

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self) -> None:
        with closing(self.connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    connection_string TEXT DEFAULT '',
                    custom_query TEXT DEFAULT '',
                    settings_json TEXT DEFAULT '{}',
                    last_sync_target TEXT DEFAULT '',
                    last_sync_base_url TEXT DEFAULT '',
                    last_sync_at TEXT DEFAULT NULL
                );

                CREATE TABLE IF NOT EXISTS followups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company_name TEXT NOT NULL,
                    party_name TEXT NOT NULL,
                    sync_key TEXT NOT NULL DEFAULT '',
                    followup_by TEXT DEFAULT '',
                    contact_person TEXT DEFAULT '',
                    mobile_no TEXT DEFAULT '',
                    address TEXT DEFAULT '',
                    email TEXT DEFAULT '',
                    outstanding_type TEXT DEFAULT 'Receivables',
                    invoice_number TEXT DEFAULT '',
                    invoice_date TEXT DEFAULT '',
                    due_date TEXT DEFAULT '',
                    credit_period TEXT DEFAULT '',
                    salesperson TEXT DEFAULT '',
                    today_receipt REAL DEFAULT 0,
                    pending_amount REAL DEFAULT 0,
                    overdue_amount REAL DEFAULT 0,
                    payment_remarks TEXT DEFAULT '',
                    followup_remarks TEXT DEFAULT '',
                    next_followup_date TEXT DEFAULT '',
                    next_followup_time TEXT DEFAULT '',
                    status TEXT DEFAULT 'Pending',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    source_type TEXT DEFAULT 'manual',
                    last_synced_at TEXT DEFAULT NULL,
                    sync_batch_id TEXT DEFAULT '',
                    UNIQUE(company_name, sync_key, invoice_number, invoice_date)
                );

                CREATE TABLE IF NOT EXISTS followup_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company_name TEXT NOT NULL,
                    party_name TEXT NOT NULL,
                    sync_key TEXT DEFAULT '',
                    followup_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    followup_by TEXT DEFAULT '',
                    contact_person TEXT DEFAULT '',
                    mobile_no TEXT DEFAULT '',
                    address TEXT DEFAULT '',
                    email TEXT DEFAULT '',
                    outstanding_type TEXT DEFAULT 'Receivables',
                    invoice_number TEXT DEFAULT '',
                    invoice_date TEXT DEFAULT '',
                    due_date TEXT DEFAULT '',
                    credit_period TEXT DEFAULT '',
                    salesperson TEXT DEFAULT '',
                    today_receipt REAL DEFAULT 0,
                    payment_remarks TEXT DEFAULT '',
                    followup_remarks TEXT DEFAULT '',
                    next_followup_date TEXT DEFAULT '',
                    next_followup_time TEXT DEFAULT '',
                    channel_used TEXT DEFAULT 'Manual',
                    status TEXT DEFAULT 'Pending'
                );

                DROP TRIGGER IF EXISTS trg_followups_validate_insert;
                DROP TRIGGER IF EXISTS trg_followups_validate_update;
                DROP TRIGGER IF EXISTS trg_followup_history_validate_insert;

                CREATE TRIGGER IF NOT EXISTS trg_followup_history_validate_insert
                BEFORE INSERT ON followup_history
                FOR EACH ROW
                BEGIN
                    SELECT CASE
                        WHEN TRIM(COALESCE(NEW.next_followup_date, '')) = ''
                             OR NEW.next_followup_date NOT GLOB '[0-9][0-9]-[0-9][0-9]-[0-9][0-9][0-9][0-9]'
                        THEN RAISE(ABORT, 'Next follow-up date is required and must be DD-MM-YYYY.')
                    END;
                    SELECT CASE
                        WHEN TRIM(COALESCE(NEW.next_followup_time, '')) = ''
                             OR NEW.next_followup_time NOT GLOB '[0-1][0-9]:[0-5][0-9] [AP]M'
                        THEN RAISE(ABORT, 'Next follow-up time is required and must be hh:mm AM/PM.')
                    END;
                    SELECT CASE
                        WHEN TRIM(COALESCE(NEW.status, '')) = ''
                             OR NEW.status NOT IN ('Pending', 'Done', 'Promise to Pay', 'No Response', 'Escalated')
                        THEN RAISE(ABORT, 'Follow-up status is required and must be valid.')
                    END;
                    SELECT CASE
                        WHEN TRIM(COALESCE(NEW.channel_used, '')) = ''
                             OR NEW.channel_used NOT IN ('Call', 'WhatsApp', 'Email')
                        THEN RAISE(ABORT, 'Follow-up channel is required and must be valid.')
                    END;
                END;

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    username TEXT NOT NULL UNIQUE,
                    phone_number TEXT DEFAULT '',
                    password_hash TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'user',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    total_collection REAL DEFAULT 0,
                    collection_goal REAL DEFAULT 0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    last_login_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    assigned_user TEXT DEFAULT '',
                    company_name TEXT DEFAULT '',
                    party_name TEXT DEFAULT '',
                    due_date TEXT DEFAULT '',
                    priority TEXT DEFAULT 'Medium',
                    status TEXT DEFAULT 'Open',
                    created_by TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS task_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recipient_key TEXT NOT NULL,
                    task_id INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS admin_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_username TEXT DEFAULT '',
                    action TEXT NOT NULL,
                    entity_type TEXT DEFAULT '',
                    entity_key TEXT DEFAULT '',
                    details_json TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS mailing_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    display_name TEXT NOT NULL UNIQUE,
                    smtp_host TEXT NOT NULL DEFAULT '',
                    smtp_port INTEGER NOT NULL DEFAULT 587,
                    smtp_user TEXT NOT NULL DEFAULT '',
                    smtp_password TEXT NOT NULL DEFAULT '',
                    from_email TEXT NOT NULL DEFAULT '',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS user_mailing_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    mailing_account_id INTEGER NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(user_id, mailing_account_id)
                );

                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS receipt_vouchers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company_name TEXT NOT NULL,
                    party_name TEXT NOT NULL,
                    voucher_type TEXT NOT NULL,
                    voucher_number TEXT NOT NULL,
                    voucher_date TEXT NOT NULL,
                    amount REAL DEFAULT 0,
                    narration TEXT DEFAULT '',
                    synced_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(company_name, voucher_type, voucher_number, party_name, voucher_date)
                );

                CREATE TABLE IF NOT EXISTS user_bill_restrictions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    company_name TEXT NOT NULL,
                    party_name TEXT NOT NULL,
                    invoice_number TEXT NOT NULL,
                    invoice_date TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(user_id, company_name, party_name, invoice_number, invoice_date)
                );
                """
            )
            self._migrate_followups_table(conn)
            self._migrate_users_table(conn)
            self._ensure_column(conn, "followups", "address", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "sync_key", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "outstanding_type", "TEXT DEFAULT 'Receivables'")
            self._ensure_column(conn, "followups", "invoice_number", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "invoice_date", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "due_date", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "credit_period", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "overdue_days", "INTEGER DEFAULT 0")
            self._ensure_column(conn, "followups", "other_contacts", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followups", "source_type", "TEXT DEFAULT 'manual'")
            self._ensure_column(conn, "followups", "last_synced_at", "TEXT DEFAULT NULL")
            self._ensure_column(conn, "followups", "sync_batch_id", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "address", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "sync_key", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "outstanding_type", "TEXT DEFAULT 'Receivables'")
            self._ensure_column(conn, "followup_history", "invoice_number", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "invoice_date", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "due_date", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "credit_period", "TEXT DEFAULT ''")
            self._ensure_column(conn, "followup_history", "today_receipt", "REAL DEFAULT 0")
            self._ensure_column(conn, "companies", "last_sync_target", "TEXT DEFAULT ''")
            self._ensure_column(conn, "companies", "last_sync_base_url", "TEXT DEFAULT ''")
            self._ensure_column(conn, "companies", "last_sync_at", "TEXT DEFAULT NULL")
            self._ensure_column(conn, "users", "username", "TEXT DEFAULT ''")
            self._ensure_column(conn, "users", "phone_number", "TEXT DEFAULT ''")
            self._ensure_column(conn, "users", "password_hash", "TEXT DEFAULT ''")
            self._ensure_column(conn, "users", "role", "TEXT NOT NULL DEFAULT 'user'")
            self._ensure_column(conn, "users", "is_active", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "users", "total_collection", "REAL DEFAULT 0")
            self._ensure_column(conn, "users", "collection_goal", "REAL DEFAULT 0")
            self._ensure_column(conn, "users", "assigned_parties", "TEXT DEFAULT ''")
            self._ensure_column(conn, "tasks", "task_comment", "TEXT DEFAULT ''")
            self._ensure_column(conn, "task_notifications", "is_read", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "mailing_accounts", "default_cc", "TEXT DEFAULT ''")
            self._ensure_column(conn, "mailing_accounts", "default_bcc", "TEXT DEFAULT ''")
            conn.execute("INSERT OR IGNORE INTO app_state (key, value) VALUES ('current_user_id', '')")
            conn.commit()
        self.ensure_default_company()
        self.ensure_admin_user()

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, table_name: str, column_name: str, column_sql: str) -> None:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
        if column_name not in existing:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}")

    @staticmethod
    def _normalize_text(value: Any) -> str:
        return str(value or "").strip()

    @classmethod
    def _normalize_username(cls, value: Any) -> str:
        return cls._normalize_text(value).lower()

    @classmethod
    def _normalize_role(cls, value: Any) -> str:
        role = cls._normalize_text(value).lower()
        return role if role in {"admin", "user"} else "user"

    @staticmethod
    def _hash_password(password: Any) -> str:
        return hashlib.sha256(str(password or "").encode("utf-8")).hexdigest()

    @staticmethod
    def _parse_date_value(value: Any) -> date | None:
        text = str(value or "").strip()
        if not text:
            return None
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _parse_time_value(value: Any) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        for fmt in ("%I:%M %p", "%H:%M"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
        return None

    @classmethod
    def _validate_required_followup_fields(cls, record: dict[str, Any]) -> None:
        next_followup_date = cls._normalize_text(record.get("next_followup_date", ""))
        if not next_followup_date:
            next_followup_date = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            record["next_followup_date"] = next_followup_date
        if cls._parse_date_value(next_followup_date) is None:
            raise ValueError("Next follow-up date format is invalid.")

        next_followup_time = cls._normalize_text(record.get("next_followup_time", ""))
        if not next_followup_time:
            next_followup_time = datetime.now().strftime("%I:%M %p")
            record["next_followup_time"] = next_followup_time
        if cls._parse_time_value(next_followup_time) is None:
            raise ValueError("Next follow-up time format is invalid.")

        status = cls._normalize_text(record.get("status", ""))
        if not status:
            status = "Pending"
            record["status"] = status
        if status not in cls._ALLOWED_FOLLOWUP_STATUSES:
            raise ValueError("Follow-up status is invalid.")

        channel_used = cls._normalize_text(record.get("channel_used", ""))
        if not channel_used:
            channel_used = "Call"
            record["channel_used"] = channel_used
        if channel_used not in cls._ALLOWED_FOLLOWUP_CHANNELS:
            raise ValueError("Follow-up channel is invalid.")

    @classmethod
    def _resolve_effective_overdue_days(cls, due_date_value: Any, overdue_days: Any) -> int:
        explicit_text = "" if overdue_days is None else str(overdue_days).strip()
        try:
            explicit_days = max(int(explicit_text), 0) if explicit_text != "" else None
        except (TypeError, ValueError):
            explicit_days = None
        if explicit_days is not None:
            return explicit_days
        due_date_value = cls._parse_date_value(due_date_value)
        if not due_date_value:
            return 0
        computed_days = max((date.today() - due_date_value).days, 0)
        return computed_days

    @classmethod
    def _resolve_effective_overdue_amount(cls, pending_amount: Any, overdue_days: Any, due_date_value: Any = "") -> float:
        resolved_days = cls._resolve_effective_overdue_days(due_date_value, overdue_days)
        try:
            pending_value = max(float(pending_amount or 0), 0.0)
        except (TypeError, ValueError):
            pending_value = 0.0
        return pending_value if resolved_days > 0 and pending_value > 0 else 0.0

    @staticmethod
    def _current_month_bounds(reference_day: date | None = None) -> tuple[str, str]:
        current = reference_day or date.today()
        month_start = current.replace(day=1)
        if current.month == 12:
            next_month = date(current.year + 1, 1, 1)
        else:
            next_month = date(current.year, current.month + 1, 1)
        month_end = next_month - timedelta(days=1)
        return month_start.strftime("%Y-%m-%d"), month_end.strftime("%Y-%m-%d")

    @staticmethod
    def _financial_year_bounds(reference_day: date | None = None) -> tuple[str, str]:
        current = reference_day or date.today()
        start_year = current.year if current.month >= 4 else current.year - 1
        fy_start = date(start_year, 4, 1)
        return fy_start.strftime("%Y-%m-%d"), current.strftime("%Y-%m-%d")

    def authenticate_user(self, username: str, password: str) -> dict[str, Any] | None:
        clean_username = self._normalize_username(username)
        clean_password = str(password or "")
        if not clean_username or not clean_password:
            return None

        with closing(self.connect()) as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE lower(username) = ? AND password_hash = ? AND is_active = 1",
                (clean_username, self._hash_password(clean_password)),
            ).fetchone()
            if not row:
                return None
            user = dict(row)
            conn.execute("UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?", (user["id"],))
            conn.execute(
                "INSERT INTO app_state (key, value) VALUES ('current_user_id', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(user["id"]),),
            )
            conn.commit()
            return user

    def get_current_user(self) -> dict[str, Any] | None:
        with closing(self.connect()) as conn:
            state = conn.execute("SELECT value FROM app_state WHERE key = 'current_user_id'").fetchone()
            user_id = self._normalize_text(state[0] if state else "")
            if not user_id:
                return None
            row = conn.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone()
            return dict(row) if row else None

    def logout_current_user(self) -> None:
        with closing(self.connect()) as conn:
            conn.execute(
                "INSERT INTO app_state (key, value) VALUES ('current_user_id', '') ON CONFLICT(key) DO UPDATE SET value=excluded.value"
            )
            conn.commit()

    def set_user_dashboard_state(
        self,
        user_id: int,
        company_name: str,
        outstanding_type: str,
        today_only: bool,
        due_only: bool,
        search_text: str,
    ) -> None:
        clean_user_id = int(user_id or 0)
        if clean_user_id <= 0:
            return
        payload = {
            "company_name": self._normalize_text(company_name) or "All Companies",
            "outstanding_type": self._normalize_text(outstanding_type) or "Receivables",
            "today_only": bool(today_only),
            "due_only": bool(due_only),
            "search_text": self._normalize_text(search_text),
        }
        key = f"user_dashboard_state:{clean_user_id}"
        with closing(self.connect()) as conn:
            conn.execute(
                "INSERT INTO app_state (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(payload, ensure_ascii=True)),
            )
            conn.commit()

    def get_user_dashboard_state(self, user_id: int) -> dict[str, Any]:
        clean_user_id = int(user_id or 0)
        if clean_user_id <= 0:
            return {}
        key = f"user_dashboard_state:{clean_user_id}"
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
        if not row:
            return {}
        raw = self._normalize_text(row[0])
        if not raw:
            return {}
        try:
            payload = json.loads(raw)
            return payload if isinstance(payload, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _default_main_company_name(self) -> str:
        companies = self.get_companies()
        visible = [item for item in companies if self._normalize_text(item.get("name", "")) != "Demo Company"]
        target = visible or companies
        if not target:
            return "All Companies"
        return self._normalize_text(target[0].get("name", "")) or "All Companies"

    @staticmethod
    def _build_sync_key(row: dict[str, Any], fallback_index: int = 0) -> str:
        party_name = str(row.get("party_name", "") or "").strip().lower()
        invoice_number = str(row.get("invoice_number", "") or "").strip().lower()
        invoice_date = str(row.get("invoice_date", "") or "").strip()
        key = "|".join([party_name, invoice_number, invoice_date]).strip("|")
        return key or f"{party_name or 'row'}|{fallback_index}"

    @staticmethod
    def _parse_followup_date(value: str | None) -> date | None:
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
    def _should_roll_followup_remarks(cls, next_followup_date: str | None) -> bool:
        target_date = cls._parse_followup_date(next_followup_date)
        return bool(target_date and target_date < date.today())

    @classmethod
    def _parse_any_date(cls, value: Any) -> date | None:
        return cls._parse_date_value(value)

    @classmethod
    def _is_followup_date_today(cls, value: Any, today_value: date | None = None) -> bool:
        parsed = cls._parse_any_date(value)
        if not parsed:
            return False
        return parsed == (today_value or date.today())

    @classmethod
    def _matches_due_filter(cls, item: dict[str, Any], today_value: date | None = None) -> bool:
        reference_day = today_value or date.today()
        effective_overdue_days = cls._resolve_effective_overdue_days(item.get("due_date", ""), item.get("overdue_days", 0))
        if effective_overdue_days > 0:
            return True

        due_date_value = cls._parse_any_date(item.get("due_date", ""))
        if due_date_value and due_date_value < reference_day:
            return True

        next_followup_date_value = cls._parse_any_date(item.get("next_followup_date", ""))
        if next_followup_date_value and next_followup_date_value <= reference_day:
            return True

        return False

    @classmethod
    def _prepare_remark_state(cls, record: dict[str, Any]) -> tuple[str, str, str, str]:
        current_previous_remarks = str(record.get("payment_remarks", "") or "").strip()
        current_followup_remarks = str(record.get("followup_remarks", "") or "").strip()

        if cls._should_roll_followup_remarks(record.get("next_followup_date", "")):
            next_previous_remarks = current_followup_remarks or current_previous_remarks
            next_followup_remarks = ""
        else:
            next_previous_remarks = current_previous_remarks
            next_followup_remarks = current_followup_remarks

        return current_previous_remarks, current_followup_remarks, next_previous_remarks, next_followup_remarks

    @classmethod
    def _resolve_previous_remarks_for_save(cls, record: dict[str, Any] | None) -> str:
        if not record:
            return ""

        current_previous_remarks = str(record.get("payment_remarks", "") or "").strip()
        current_followup_remarks = str(record.get("followup_remarks", "") or "").strip()
        target_date = cls._parse_followup_date(record.get("next_followup_date", ""))
        if current_followup_remarks and target_date and target_date <= date.today():
            return current_followup_remarks or current_previous_remarks
        return current_previous_remarks

    def _roll_due_followup_remarks(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            """
            SELECT id, payment_remarks, followup_remarks, next_followup_date
            FROM followups
            WHERE TRIM(COALESCE(followup_remarks, '')) != ''
              AND TRIM(COALESCE(next_followup_date, '')) != ''
            """
        ).fetchall()

        for row in rows:
            record = dict(row)
            if not self._should_roll_followup_remarks(record.get("next_followup_date", "")):
                continue
            _, _, next_previous_remarks, next_followup_remarks = self._prepare_remark_state(record)
            conn.execute(
                """
                UPDATE followups
                SET payment_remarks=?, followup_remarks=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (next_previous_remarks, next_followup_remarks, int(record["id"])),
            )

    def _sync_user_total_collection(self, conn: sqlite3.Connection, followup_by: str | None = "") -> None:
        clean_name = str(followup_by or "").strip()
        if not clean_name:
            return

        user_row = conn.execute(
            """
            SELECT id, assigned_parties
            FROM users
            WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?)
            ORDER BY id DESC
            LIMIT 1
            """,
            (clean_name, clean_name),
        ).fetchone()
        if not user_row:
            return

        scopes = self._resolve_assigned_party_scopes(conn, str(dict(user_row).get("assigned_parties", "") or ""))
        total_collection, _today_collection = self._calculate_collection_totals_for_scopes(conn, scopes)
        if not scopes:
            history_total = conn.execute(
                """
                SELECT COALESCE(SUM(today_receipt), 0)
                FROM followup_history
                WHERE LOWER(followup_by) = LOWER(?)
                """,
                (clean_name,),
            ).fetchone()
            total_collection = float((history_total[0] if history_total else 0) or 0)

        conn.execute(
            """
            UPDATE users
            SET total_collection = ?
            WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?)
            """,
            (total_collection, clean_name, clean_name),
        )

    def _resolve_assigned_party_scopes(self, conn: sqlite3.Connection, raw: str) -> list[tuple[str, str]]:
        entries = self._parse_assigned_party_entries(raw)
        scopes: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in entries:
            company_name = self._normalize_text(item.get("company_name", ""))
            party_name = self._normalize_text(item.get("party_name", ""))
            if not party_name:
                continue

            if not company_name:
                company_rows = conn.execute(
                    """
                    SELECT DISTINCT company_name
                    FROM followups
                    WHERE TRIM(LOWER(party_name)) = TRIM(LOWER(?))
                    """,
                    (party_name,),
                ).fetchall()
                companies = [self._normalize_text(r[0]) for r in company_rows if self._normalize_text(r[0])]
                if len(companies) == 1:
                    company_name = companies[0]

            key = f"{company_name.casefold()}::{party_name.casefold()}"
            if key in seen:
                continue
            seen.add(key)
            scopes.append((company_name, party_name))
        return scopes

    def _append_party_scope_filters(
        self,
        sql: str,
        params: list[Any],
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> str:
        if assigned_party_scopes:
            clauses: list[str] = []
            for scoped_company, scoped_party in assigned_party_scopes:
                party = str(scoped_party or "").strip()
                company = str(scoped_company or "").strip()
                if not party:
                    continue
                if company:
                    clauses.append("(TRIM(LOWER(company_name)) = TRIM(LOWER(?)) AND TRIM(LOWER(party_name)) = TRIM(LOWER(?)))")
                    params.extend([company, party])
                else:
                    clauses.append("TRIM(LOWER(party_name)) = TRIM(LOWER(?))")
                    params.append(party)
            if clauses:
                sql += " AND (" + " OR ".join(clauses) + ")"
        elif assigned_parties:
            placeholders = ", ".join("?" * len(assigned_parties))
            sql += f" AND TRIM(LOWER(party_name)) IN ({placeholders})"
            params.extend(p.strip().lower() for p in assigned_parties)
        return sql

    def _calculate_collection_totals_for_scopes(
        self,
        conn: sqlite3.Connection,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
        assigned_parties: list[str] | None = None,
    ) -> tuple[float, float]:
        month_start, month_end = self._financial_year_bounds()
        today_value = date.today().strftime("%Y-%m-%d")
        sql = "SELECT voucher_date, amount, company_name, party_name FROM receipt_vouchers WHERE voucher_date >= ? AND voucher_date <= ?"
        params: list[Any] = [month_start, month_end]
        sql = self._append_party_scope_filters(sql, params, assigned_parties, assigned_party_scopes)
        rows = conn.execute(sql, params).fetchall()
        total_collection = 0.0
        today_collection = 0.0
        for row in rows:
            item = dict(row)
            amount = float(item.get("amount", 0) or 0)
            total_collection += amount
            if str(item.get("voucher_date", "") or "").strip() == today_value:
                today_collection += amount
        return total_collection, today_collection

    def _refresh_all_user_collection_totals(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute("SELECT id, assigned_parties FROM users").fetchall()
        for row in rows:
            payload = dict(row)
            total_collection, _today_collection = self._calculate_collection_totals_for_scopes(
                conn,
                self._resolve_assigned_party_scopes(conn, str(payload.get("assigned_parties", "") or "")),
            )
            conn.execute("UPDATE users SET total_collection = ? WHERE id = ?", (total_collection, int(payload.get("id", 0) or 0)))

    def _build_assigned_user_lookup(self, conn: sqlite3.Connection) -> tuple[dict[tuple[str, str], str], dict[str, str]]:
        exact_lookup: dict[tuple[str, str], str] = {}
        party_lookup: dict[str, str] = {}
        ambiguous_party_names: set[str] = set()

        rows = conn.execute("SELECT name, username, assigned_parties FROM users WHERE is_active = 1 ORDER BY id").fetchall()
        for row in rows:
            payload = dict(row)
            assigned_name = self._normalize_text(payload.get("name", "")) or self._normalize_text(payload.get("username", ""))
            if not assigned_name:
                continue
            scopes = self._resolve_assigned_party_scopes(conn, str(payload.get("assigned_parties", "") or ""))
            for company_name, party_name in scopes:
                exact_lookup.setdefault((company_name.casefold(), party_name.casefold()), assigned_name)
                party_key = party_name.casefold()
                if party_key in ambiguous_party_names:
                    continue
                existing = party_lookup.get(party_key)
                if existing and existing != assigned_name:
                    party_lookup.pop(party_key, None)
                    ambiguous_party_names.add(party_key)
                    continue
                party_lookup[party_key] = assigned_name

        return exact_lookup, party_lookup

    def _resolve_assigned_user_name(
        self,
        company_name: str,
        party_name: str,
        exact_lookup: dict[tuple[str, str], str],
        party_lookup: dict[str, str],
    ) -> str:
        company_key = self._normalize_text(company_name).casefold()
        party_key = self._normalize_text(party_name).casefold()
        if not party_key:
            return ""
        return exact_lookup.get((company_key, party_key), party_lookup.get(party_key, ""))

    def _migrate_followups_table(self, conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(followups)").fetchall()}
        if not columns:
            return

        needs_rebuild = "sync_key" not in columns
        if not needs_rebuild:
            expected_unique_columns = {"company_name", "sync_key", "invoice_number", "invoice_date"}
            unique_indexes = conn.execute("PRAGMA index_list(followups)").fetchall()
            for index_row in unique_indexes:
                if not int(index_row[2]):
                    continue
                index_name = str(index_row[1] or "")
                index_columns = {
                    str(info[2] or "")
                    for info in conn.execute(f"PRAGMA index_info({json.dumps(index_name)})").fetchall()
                }
                if index_columns == expected_unique_columns:
                    break
            else:
                needs_rebuild = True

        if not needs_rebuild:
            return

        rows = [dict(row) for row in conn.execute("SELECT * FROM followups ORDER BY id").fetchall()]
        conn.executescript(
            """
            DROP TABLE IF EXISTS followups_old;
            ALTER TABLE followups RENAME TO followups_old;
            CREATE TABLE followups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL,
                party_name TEXT NOT NULL,
                sync_key TEXT NOT NULL DEFAULT '',
                followup_by TEXT DEFAULT '',
                contact_person TEXT DEFAULT '',
                mobile_no TEXT DEFAULT '',
                address TEXT DEFAULT '',
                email TEXT DEFAULT '',
                outstanding_type TEXT DEFAULT 'Receivables',
                invoice_number TEXT DEFAULT '',
                invoice_date TEXT DEFAULT '',
                due_date TEXT DEFAULT '',
                credit_period TEXT DEFAULT '',
                salesperson TEXT DEFAULT '',
                today_receipt REAL DEFAULT 0,
                pending_amount REAL DEFAULT 0,
                overdue_amount REAL DEFAULT 0,
                payment_remarks TEXT DEFAULT '',
                followup_remarks TEXT DEFAULT '',
                next_followup_date TEXT DEFAULT '',
                next_followup_time TEXT DEFAULT '',
                status TEXT DEFAULT 'Pending',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company_name, sync_key, invoice_number, invoice_date)
            );
            """
        )
        for idx, row in enumerate(rows):
            conn.execute(
                """
                INSERT INTO followups (
                    id, company_name, party_name, sync_key, followup_by, contact_person, mobile_no, address, email,
                    outstanding_type, invoice_number, invoice_date, due_date, credit_period, salesperson, today_receipt, pending_amount, overdue_amount,
                    payment_remarks, followup_remarks, next_followup_date, next_followup_time, status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row.get("id"),
                    row.get("company_name", ""),
                    row.get("party_name", ""),
                    self._build_sync_key(row, idx),
                    row.get("followup_by", ""),
                    row.get("contact_person", ""),
                    row.get("mobile_no", ""),
                    row.get("address", ""),
                    row.get("email", ""),
                    row.get("outstanding_type", "Receivables"),
                    row.get("invoice_number", ""),
                    row.get("invoice_date", ""),
                    row.get("due_date", ""),
                    row.get("credit_period", ""),
                    row.get("salesperson", ""),
                    float(row.get("today_receipt", 0) or 0),
                    float(row.get("pending_amount", 0) or 0),
                    float(row.get("overdue_amount", 0) or 0),
                    row.get("payment_remarks", ""),
                    row.get("followup_remarks", ""),
                    row.get("next_followup_date", ""),
                    row.get("next_followup_time", ""),
                    row.get("status", "Pending"),
                    row.get("updated_at", ""),
                ),
            )
        conn.execute("DROP TABLE IF EXISTS followups_old")

    def _migrate_users_table(self, conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if not columns or ("phone" not in columns and "email" not in columns):
            return

        rows = [dict(row) for row in conn.execute("SELECT * FROM users ORDER BY id").fetchall()]
        conn.executescript(
            """
            DROP TABLE IF EXISTS users_old;
            ALTER TABLE users RENAME TO users_old;
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE,
                phone_number TEXT DEFAULT '',
                password_hash TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL DEFAULT 'user',
                is_active INTEGER NOT NULL DEFAULT 1,
                total_collection REAL DEFAULT 0,
                collection_goal REAL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_login_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        used_usernames: set[str] = set()
        for row in rows:
            base_username = self._normalize_username(
                row.get("username") or row.get("email") or row.get("phone") or row.get("name") or f"user_{row.get('id', '')}"
            ) or f"user_{row.get('id', '')}"
            username = base_username
            suffix = 1
            while username in used_usernames:
                username = f"{base_username}_{suffix}"
                suffix += 1
            used_usernames.add(username)

            conn.execute(
                """
                INSERT INTO users (id, name, username, phone_number, password_hash, role, is_active, total_collection, collection_goal, created_at, last_login_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row.get("id"),
                    row.get("name", ""),
                    username,
                    self._normalize_text(row.get("phone_number", "") or row.get("phone", "")),
                    row.get("password_hash", ""),
                    self._normalize_role(row.get("role", "user")),
                    int(row.get("is_active", 1) or 1),
                    float(row.get("total_collection", 0) or 0),
                    float(row.get("collection_goal", 0) or 0),
                    row.get("created_at") or None,
                    row.get("last_login_at") or None,
                ),
            )

        conn.execute("DROP TABLE IF EXISTS users_old")

    def ensure_default_company(self) -> None:
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM followup_history WHERE company_name = ?", ("Demo Company",))
            conn.execute("DELETE FROM followups WHERE company_name = ?", ("Demo Company",))
            conn.execute("DELETE FROM companies WHERE name = ?", ("Demo Company",))
            conn.commit()

    def save_company(self, company: dict[str, Any]) -> None:
        settings = company.get("settings")
        settings_json = company.get("settings_json")
        company_name = company.get("name", "").strip()

        with closing(self.connect()) as conn:
            existing_row = conn.execute(
                "SELECT * FROM companies WHERE name = ? LIMIT 1",
                (company_name,),
            ).fetchone()
            existing = dict(existing_row) if existing_row else {}
            if settings_json is None:
                if settings is not None:
                    settings_json = json.dumps(settings or {}, ensure_ascii=False)
                else:
                    settings_json = existing.get("settings_json") or json.dumps({}, ensure_ascii=False)
            last_sync_target = company.get("last_sync_target")
            if last_sync_target is None:
                last_sync_target = existing.get("last_sync_target", "")
            last_sync_base_url = company.get("last_sync_base_url")
            if last_sync_base_url is None:
                last_sync_base_url = existing.get("last_sync_base_url", "")
            last_sync_at = company.get("last_sync_at")
            if last_sync_at is None:
                last_sync_at = existing.get("last_sync_at")
            conn.execute(
                """
                INSERT INTO companies (
                    name,
                    connection_string,
                    custom_query,
                    settings_json,
                    last_sync_target,
                    last_sync_base_url,
                    last_sync_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    connection_string=excluded.connection_string,
                    custom_query=excluded.custom_query,
                    settings_json=excluded.settings_json,
                    last_sync_target=excluded.last_sync_target,
                    last_sync_base_url=excluded.last_sync_base_url,
                    last_sync_at=excluded.last_sync_at
                """,
                (
                    company_name,
                    company.get("connection_string", ""),
                    company.get("custom_query", ""),
                    settings_json,
                    last_sync_target,
                    last_sync_base_url,
                    last_sync_at,
                ),
            )
            conn.commit()

    def get_companies(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT * FROM companies ORDER BY name").fetchall()
        payload = []
        for row in rows:
            item = dict(row)
            try:
                item["settings"] = json.loads(item.get("settings_json") or "{}")
            except json.JSONDecodeError:
                item["settings"] = {}
            payload.append(item)
        return payload

    def get_company(self, name: str) -> dict[str, Any] | None:
        companies = self.get_companies()
        for item in companies:
            if item["name"] == name:
                return item
        return None

    def delete_company(self, name: str) -> None:
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM followup_history WHERE company_name = ?", (name,))
            conn.execute("DELETE FROM followups WHERE company_name = ?", (name,))
            conn.execute("DELETE FROM companies WHERE name = ?", (name,))
            conn.commit()
        self.ensure_default_company()

    def sync_party_data(self, company_name: str, rows: list[dict[str, Any]]) -> int:
        valid_rows = [row for row in rows if str(row.get("party_name", "")).strip()]
        sync_batch_id = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}-{uuid4().hex[:8]}"

        def _identity_full(item: dict[str, Any]) -> str:
            party = str(item.get("party_name", "") or "").strip().casefold()
            invoice_number = str(item.get("invoice_number", "") or "").strip().casefold()
            invoice_date = str(item.get("invoice_date", "") or "").strip()
            return "|".join([party, invoice_number, invoice_date]).strip("|")

        def _identity_relaxed(item: dict[str, Any]) -> str:
            party = str(item.get("party_name", "") or "").strip().casefold()
            invoice_number = str(item.get("invoice_number", "") or "").strip().casefold()
            return "|".join([party, invoice_number]).strip("|")

        live_identity_full = {_identity_full(item) for item in valid_rows if _identity_full(item)}
        live_identity_relaxed = {_identity_relaxed(item) for item in valid_rows if _identity_relaxed(item)}
        live_parties = {
            str(item.get("party_name", "") or "").strip().casefold()
            for item in valid_rows
            if str(item.get("party_name", "") or "").strip()
        }

        with closing(self.connect()) as conn:
            existing_rows = [dict(row) for row in conn.execute("SELECT * FROM followups WHERE company_name = ? ORDER BY id", (company_name,)).fetchall()]
            existing_by_key = {}
            existing_by_identity_full: dict[str, deque[dict[str, Any]]] = {}
            existing_by_identity_relaxed: dict[str, deque[dict[str, Any]]] = {}
            synced_row_ids: set[int] = set()
            manual_row_ids: set[int] = set()
            
            for idx, row in enumerate(existing_rows):
                row_id = int(row.get("id", 0) or 0)
                source = str(row.get("source_type", "manual") or "manual").strip().lower()
                if source != "manual":
                    synced_row_ids.add(row_id)
                else:
                    manual_row_ids.add(row_id)
                
                stored_key = str(row.get("sync_key", "") or "").strip()
                if stored_key:
                    existing_by_key[stored_key] = row
                # Also index by stable computed key so legacy sync_key formats still map.
                stable_key = self._build_sync_key(row, idx)
                if stable_key:
                    existing_by_key[stable_key] = row
                full_key = _identity_full(row)
                if full_key:
                    existing_by_identity_full.setdefault(full_key, deque()).append(row)
                relaxed_key = _identity_relaxed(row)
                if relaxed_key:
                    existing_by_identity_relaxed.setdefault(relaxed_key, deque()).append(row)

            # CRITICAL FIX: Only delete previously synced rows, preserve manual follow-ups
            conn.execute(
                "DELETE FROM followups WHERE company_name = ? AND (source_type IS NULL OR source_type != 'manual')",
                (company_name,),
            )

            used_keys: dict[str, int] = {}
            preserve_fields = [
                "mobile_no",
                "address",
                "email",
                "outstanding_type",
                "invoice_number",
                "invoice_date",
                "due_date",
                "credit_period",
                "salesperson",
            ]
            sticky_followup_fields = [
                "followup_by",
                "payment_remarks",
                "followup_remarks",
                "next_followup_date",
                "next_followup_time",
                "status",
            ]

            for idx, source_row in enumerate(valid_rows):
                row = dict(source_row)
                sync_key = self._build_sync_key(row, idx)
                duplicate_count = used_keys.get(sync_key, 0)
                used_keys[sync_key] = duplicate_count + 1
                if duplicate_count:
                    sync_key = f"{sync_key}|dup-{duplicate_count}"

                identity_full_key = _identity_full(row)
                identity_relaxed_key = _identity_relaxed(row)
                previous = existing_by_key.get(sync_key) or existing_by_key.get(self._build_sync_key(row, idx))
                if previous is None and identity_full_key:
                    queue = existing_by_identity_full.get(identity_full_key)
                    if queue:
                        previous = queue.popleft()
                if previous is None and identity_relaxed_key:
                    queue = existing_by_identity_relaxed.get(identity_relaxed_key)
                    if queue:
                        previous = queue.popleft()
                if previous:
                    for field in preserve_fields:
                        if not str(row.get(field, "") or "").strip() and str(previous.get(field, "") or "").strip():
                            row[field] = previous[field]
                    # Keep user-managed follow-up state stable across Tally re-syncs.
                    for field in sticky_followup_fields:
                        if str(previous.get(field, "") or "").strip():
                            row[field] = previous[field]

                conn.execute(
                    """
                    INSERT INTO followups (
                        company_name, party_name, sync_key, followup_by, contact_person, mobile_no, address, email,
                        outstanding_type, invoice_number, invoice_date, due_date, credit_period, salesperson, today_receipt, pending_amount, overdue_amount,
                        overdue_days, other_contacts, payment_remarks, followup_remarks, next_followup_date, next_followup_time, status, source_type, last_synced_at, sync_batch_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
                    """,
                    (
                        company_name,
                        row.get("party_name", ""),
                        sync_key,
                        row.get("followup_by", ""),
                        row.get("contact_person", ""),
                        row.get("mobile_no", ""),
                        row.get("address", ""),
                        row.get("email", ""),
                        row.get("outstanding_type", "Receivables"),
                        row.get("invoice_number", ""),
                        row.get("invoice_date", ""),
                        row.get("due_date", ""),
                        row.get("credit_period", ""),
                        row.get("salesperson", ""),
                        float(row.get("today_receipt", 0) or 0),
                        float(row.get("pending_amount", 0) or 0),
                        float(row.get("overdue_amount", 0) or 0),
                        int(row.get("overdue_days", 0) or 0),
                        row.get("other_contacts", ""),
                        row.get("payment_remarks", ""),
                        row.get("followup_remarks", ""),
                        row.get("next_followup_date", ""),
                        row.get("next_followup_time", ""),
                        row.get("status", "Pending"),
                        "sync",
                        sync_batch_id,
                    ),
                )

            manual_rows = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, party_name, invoice_number, invoice_date, pending_amount, overdue_amount, payment_remarks
                    FROM followups
                    WHERE company_name = ?
                      AND source_type = 'manual'
                      AND (pending_amount > 0 OR overdue_amount > 0)
                    """,
                    (company_name,),
                ).fetchall()
            ]

            for item in manual_rows:
                manual_full = _identity_full(item)
                manual_relaxed = _identity_relaxed(item)
                manual_party = str(item.get("party_name", "") or "").strip().casefold()
                has_invoice_identity = bool(
                    str(item.get("invoice_number", "") or "").strip()
                    or str(item.get("invoice_date", "") or "").strip()
                )

                keep_row = False
                if manual_full and manual_full in live_identity_full:
                    keep_row = True
                elif manual_relaxed and manual_relaxed in live_identity_relaxed:
                    keep_row = True
                elif not has_invoice_identity and manual_party and manual_party in live_parties:
                    keep_row = True

                if keep_row:
                    continue

                previous_remarks = str(item.get("payment_remarks", "") or "").strip()
                close_note = "Auto-closed: not present in latest Tally sync"
                if close_note in previous_remarks:
                    merged_remarks = previous_remarks
                elif previous_remarks:
                    merged_remarks = f"{previous_remarks} | {close_note}"
                else:
                    merged_remarks = close_note

                conn.execute(
                    """
                    UPDATE followups
                    SET pending_amount = 0,
                        overdue_amount = 0,
                        overdue_days = 0,
                        payment_remarks = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (merged_remarks, int(item.get("id", 0) or 0)),
                )
            conn.commit()
        return len(valid_rows)

    def save_followup(self, company_name: str, record: dict[str, Any]) -> None:
        self._validate_required_followup_fields(record)
        explicit_sync_key = str(record.get("sync_key", "") or "").strip()
        sync_key = str(explicit_sync_key or self._build_sync_key(record)).strip()

        with closing(self.connect()) as conn:
            target_id = int(record.get("id", 0) or 0)
            if target_id <= 0 and not explicit_sync_key:
                candidate = conn.execute(
                    """
                    SELECT id
                    FROM followups
                    WHERE company_name = ?
                      AND TRIM(LOWER(party_name)) = TRIM(LOWER(?))
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (company_name, record.get("party_name", "")),
                ).fetchone()
                if candidate:
                    target_id = int(candidate[0] or 0)

            if target_id <= 0:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO followups (
                        company_name, party_name, sync_key,
                        invoice_number, invoice_date,
                        next_followup_date, next_followup_time, status, source_type
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        company_name,
                        record.get("party_name", ""),
                        sync_key,
                        record.get("invoice_number", ""),
                        record.get("invoice_date", ""),
                        record.get("next_followup_date", ""),
                        record.get("next_followup_time", ""),
                        record.get("status", "Pending"),
                        "manual",
                    ),
                )

            existing_record: dict[str, Any] | None = None
            if target_id > 0:
                existing_row = conn.execute(
                    "SELECT payment_remarks, followup_remarks, next_followup_date FROM followups WHERE id = ? LIMIT 1",
                    (target_id,),
                ).fetchone()
                existing_record = dict(existing_row) if existing_row else None
            else:
                existing_row = conn.execute(
                    """
                    SELECT payment_remarks, followup_remarks, next_followup_date
                    FROM followups
                    WHERE company_name = ? AND sync_key = ? AND invoice_number = ? AND invoice_date = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (company_name, sync_key, record.get("invoice_number", ""), record.get("invoice_date", "")),
                ).fetchone()
                existing_record = dict(existing_row) if existing_row else None

            effective_previous_remarks = str(record.get("payment_remarks", "") or "").strip()
            if existing_record:
                effective_previous_remarks = self._resolve_previous_remarks_for_save(existing_record)

            current_previous_remarks = effective_previous_remarks
            current_followup_remarks = str(record.get("followup_remarks", "") or "").strip()
            # Keep newly entered remarks in the current follow-up column.
            # Only previously stored due remarks should be rolled forward here.
            next_previous_remarks = current_previous_remarks
            next_followup_remarks = current_followup_remarks

            update_params = (
                record.get("followup_by", ""),
                record.get("contact_person", ""),
                record.get("mobile_no", ""),
                record.get("address", ""),
                record.get("email", ""),
                record.get("outstanding_type", "Receivables"),
                record.get("invoice_number", ""),
                record.get("invoice_date", ""),
                record.get("due_date", ""),
                record.get("credit_period", ""),
                record.get("salesperson", ""),
                float(record.get("today_receipt", 0) or 0),
                float(record.get("pending_amount", 0) or 0),
                float(record.get("overdue_amount", 0) or 0),
                int(record.get("overdue_days", 0) or 0),
                next_previous_remarks,
                next_followup_remarks,
                record.get("next_followup_date", ""),
                record.get("next_followup_time", ""),
                record.get("status", "Pending"),
            )

            if target_id > 0:
                conn.execute(
                    """
                    UPDATE followups
                    SET followup_by=?, contact_person=?, mobile_no=?, address=?, email=?, outstanding_type=?,
                        invoice_number=?, invoice_date=?, due_date=?, credit_period=?, salesperson=?,
                        today_receipt=?, pending_amount=?, overdue_amount=?, overdue_days=?, payment_remarks=?,
                        followup_remarks=?, next_followup_date=?, next_followup_time=?, status=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (*update_params, target_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE followups
                    SET followup_by=?, contact_person=?, mobile_no=?, address=?, email=?, outstanding_type=?,
                        invoice_number=?, invoice_date=?, due_date=?, credit_period=?, salesperson=?,
                        today_receipt=?, pending_amount=?, overdue_amount=?, overdue_days=?, payment_remarks=?,
                        followup_remarks=?, next_followup_date=?, next_followup_time=?, status=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE company_name=? AND sync_key=? AND invoice_number=? AND invoice_date=?
                    """,
                    (*update_params, company_name, sync_key, record.get("invoice_number", ""), record.get("invoice_date", "")),
                )

            conn.execute(
                """
                INSERT INTO followup_history (
                    company_name, party_name, sync_key, followup_by, contact_person, mobile_no, address, email,
                    outstanding_type, invoice_number, invoice_date, due_date, credit_period, salesperson, today_receipt, payment_remarks, followup_remarks, next_followup_date,
                    next_followup_time, channel_used, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    company_name,
                    record.get("party_name", ""),
                    sync_key,
                    record.get("followup_by", ""),
                    record.get("contact_person", ""),
                    record.get("mobile_no", ""),
                    record.get("address", ""),
                    record.get("email", ""),
                    record.get("outstanding_type", "Receivables"),
                    record.get("invoice_number", ""),
                    record.get("invoice_date", ""),
                    record.get("due_date", ""),
                    record.get("credit_period", ""),
                    record.get("salesperson", ""),
                    float(record.get("today_receipt", 0) or 0),
                    current_previous_remarks,
                    current_followup_remarks,
                    record.get("next_followup_date", ""),
                    record.get("next_followup_time", ""),
                    record.get("channel_used", "Manual"),
                    record.get("status", "Pending"),
                ),
            )
            self._sync_user_total_collection(conn, record.get("followup_by", ""))
            conn.commit()

    _PARTY_SEPARATOR = " | "

    def _parse_assigned_party_entries(self, raw: str) -> list[dict[str, str]]:
        text = str(raw or "").strip()
        if not text:
            return []

        entries: list[dict[str, str]] = []
        seen: set[str] = set()

        if text.startswith("["):
            try:
                payload = json.loads(text)
            except Exception:
                payload = []
            if isinstance(payload, list):
                for item in payload:
                    if isinstance(item, dict):
                        company_name = self._normalize_text(item.get("company_name", ""))
                        party_name = self._normalize_text(item.get("party_name", ""))
                    else:
                        company_name = ""
                        party_name = self._normalize_text(item)
                    if not party_name:
                        continue
                    key = f"{company_name.casefold()}::{party_name.casefold()}"
                    if key in seen:
                        continue
                    seen.add(key)
                    entries.append({"company_name": company_name, "party_name": party_name})
                return entries

        # Legacy format: plain party names separated by _PARTY_SEPARATOR.
        for name in text.split(self._PARTY_SEPARATOR):
            party_name = self._normalize_text(name)
            if not party_name:
                continue
            key = f"::{party_name.casefold()}"
            if key in seen:
                continue
            seen.add(key)
            entries.append({"company_name": "", "party_name": party_name})
        return entries

    def get_user_assigned_parties(self, user_id: int) -> list[str]:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT assigned_parties FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if not row:
            return []
        raw = str(dict(row).get("assigned_parties", "") or "")
        entries = self._parse_assigned_party_entries(raw)
        names: list[str] = []
        seen: set[str] = set()
        for item in entries:
            party_name = self._normalize_text(item.get("party_name", ""))
            key = party_name.casefold()
            if not party_name or key in seen:
                continue
            seen.add(key)
            names.append(party_name)
        return names

    def get_user_assigned_party_scopes(self, user_id: int) -> list[tuple[str, str]]:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT assigned_parties FROM users WHERE id = ?", (int(user_id),)).fetchone()
            if not row:
                return []
            raw = str(dict(row).get("assigned_parties", "") or "")
            return self._resolve_assigned_party_scopes(conn, raw)

    def set_user_assigned_parties(self, user_id: int, parties: list[dict[str, Any] | str], actor_username: str = "") -> None:
        clean: list[dict[str, str]] = []
        seen: set[str] = set()
        for p in parties:
            if isinstance(p, dict):
                company_name = self._normalize_text(p.get("company_name", ""))
                party_name = self._normalize_text(p.get("party_name", ""))
            else:
                company_name = ""
                party_name = self._normalize_text(p)
            if not party_name:
                continue
            key = f"{company_name.casefold()}::{party_name.casefold()}"
            if key in seen:
                continue
            seen.add(key)
            clean.append({"company_name": company_name, "party_name": party_name})
        serialized = json.dumps(clean, ensure_ascii=True)
        with closing(self.connect()) as conn:
            conn.execute("UPDATE users SET assigned_parties = ? WHERE id = ?", (serialized, int(user_id)))
            conn.commit()
        self._log_admin_event(
            actor_username=actor_username,
            action="SET_USER_PARTIES",
            entity_type="users",
            entity_key=str(user_id),
            details={"assigned_parties_count": len(clean)},
        )

    def get_user_bill_restrictions(self, user_id: int) -> list[dict[str, Any]]:
        """Get all hidden bills for a user (bills they cannot see)."""
        with closing(self.connect()) as conn:
            rows = conn.execute(
                """
                SELECT company_name, party_name, invoice_number, invoice_date
                FROM user_bill_restrictions
                WHERE user_id = ?
                ORDER BY company_name, party_name, invoice_date DESC
                """,
                (int(user_id),)
            ).fetchall()
            return [dict(row) for row in rows]

    def set_user_bill_restrictions(
        self,
        user_id: int,
        hidden_bills: list[dict[str, str]],
        actor_username: str = ""
    ) -> None:
        """Set which bills are hidden from a user. Only bills in this list will be hidden; all others visible."""
        user_id = int(user_id)
        with closing(self.connect()) as conn:
            # Clear all existing restrictions for this user
            conn.execute("DELETE FROM user_bill_restrictions WHERE user_id = ?", (user_id,))
            
            # Insert new restrictions (hidden bills)
            for bill in hidden_bills:
                company_name = self._normalize_text(bill.get("company_name", ""))
                party_name = self._normalize_text(bill.get("party_name", ""))
                invoice_number = self._normalize_text(bill.get("invoice_number", ""))
                invoice_date = self._normalize_text(bill.get("invoice_date", ""))
                
                if not all([company_name, party_name, invoice_number, invoice_date]):
                    continue
                
                try:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO user_bill_restrictions
                        (user_id, company_name, party_name, invoice_number, invoice_date)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (user_id, company_name, party_name, invoice_number, invoice_date)
                    )
                except sqlite3.IntegrityError:
                    pass
            
            conn.commit()
        
        self._log_admin_event(
            actor_username=actor_username,
            action="SET_USER_BILL_RESTRICTIONS",
            entity_type="users",
            entity_key=str(user_id),
            details={"hidden_bills_count": len(hidden_bills)},
        )

    def is_bill_visible_to_user(
        self,
        user_id: int,
        company_name: str,
        party_name: str,
        invoice_number: str,
        invoice_date: str
    ) -> bool:
        """Check if a specific bill is visible to a user.
        Returns True unless bill is explicitly hidden (restricted)."""
        user_id = int(user_id)
        company_name = self._normalize_text(company_name)
        party_name = self._normalize_text(party_name)
        invoice_number = self._normalize_text(invoice_number)
        invoice_date = self._normalize_text(invoice_date)
        
        with closing(self.connect()) as conn:
            # Check if this bill is in the restrictions (hidden) list
            restricted = conn.execute(
                """
                SELECT 1 FROM user_bill_restrictions
                WHERE user_id = ? AND company_name = ? AND party_name = ?
                AND invoice_number = ? AND invoice_date = ?
                """,
                (user_id, company_name, party_name, invoice_number, invoice_date)
            ).fetchone()
            
            # If found in restrictions, bill is hidden; otherwise visible
            return restricted is None

    def get_dashboard_rows(
        self,
        company_name: str | None = None,
        today_only: bool = False,
        due_only: bool = False,
        search_text: str = "",
        outstanding_type: str = "",
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM followups WHERE 1=1"
        params: list[Any] = []
        today_date = date.today()

        sql += """
            AND TRIM(COALESCE(sync_batch_id, '')) != ''
            AND sync_batch_id = (
                SELECT MAX(f2.sync_batch_id)
                FROM followups f2
                WHERE TRIM(LOWER(f2.company_name)) = TRIM(LOWER(followups.company_name))
                  AND TRIM(COALESCE(f2.sync_batch_id, '')) != ''
            )
        """

        if company_name and company_name != "All Companies":
            sql += " AND TRIM(LOWER(company_name)) = TRIM(LOWER(?))"
            params.append(company_name)
        sql += " AND (pending_amount > 0 OR overdue_amount > 0)"
        if outstanding_type and outstanding_type != "All Outstandings":
            sql += " AND outstanding_type = ?"
            params.append(outstanding_type)
        if search_text:
            term = f"%{search_text.lower()}%"
            sql += " AND (LOWER(company_name) LIKE ? OR LOWER(party_name) LIKE ? OR LOWER(invoice_number) LIKE ? OR LOWER(invoice_date) LIKE ? OR LOWER(due_date) LIKE ? OR LOWER(contact_person) LIKE ? OR LOWER(mobile_no) LIKE ? OR LOWER(address) LIKE ? OR LOWER(email) LIKE ?)"
            params.extend([term, term, term, term, term, term, term, term, term])
        sql = self._append_party_scope_filters(sql, params, assigned_parties, assigned_party_scopes)

        sql += " ORDER BY pending_amount DESC, overdue_amount DESC, party_name"

        with closing(self.connect()) as conn:
            self._roll_due_followup_remarks(conn)
            conn.commit()
            rows = conn.execute(sql, params).fetchall()
        payload = []
        for row in rows:
            item = dict(row)
            if today_only and not self._is_followup_date_today(item.get("next_followup_date", ""), today_date):
                continue
            if due_only and not self._matches_due_filter(item, today_date):
                continue
            item["overdue_days"] = self._resolve_effective_overdue_days(item.get("due_date", ""), item.get("overdue_days", 0))
            item["overdue_amount"] = self._resolve_effective_overdue_amount(
                item.get("pending_amount", 0),
                item.get("overdue_days", 0),
                item.get("due_date", ""),
            )
            item["credit_period"] = str(item.get("credit_period", "") or "").strip()
            item["remarks"] = item.get("followup_remarks") or item.get("payment_remarks") or ""
            payload.append(item)
        return payload

    def sync_receipt_vouchers(self, company_name: str, rows: list[dict[str, Any]]) -> int:
        clean_company = self._normalize_text(company_name)
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM receipt_vouchers WHERE TRIM(LOWER(company_name)) = TRIM(LOWER(?))", (clean_company,))
            for row in rows:
                conn.execute(
                    """
                    INSERT INTO receipt_vouchers (
                        company_name, party_name, voucher_type, voucher_number, voucher_date, amount, narration
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(company_name, voucher_type, voucher_number, party_name, voucher_date)
                    DO UPDATE SET amount=excluded.amount, narration=excluded.narration, synced_at=CURRENT_TIMESTAMP
                    """,
                    (
                        clean_company,
                        self._normalize_text(row.get("party_name", "")),
                        self._normalize_text(row.get("voucher_type", "")),
                        self._normalize_text(row.get("voucher_number", "")),
                        self._normalize_text(row.get("voucher_date", "")),
                        float(row.get("amount", 0) or 0),
                        self._normalize_text(row.get("narration", "")),
                    ),
                )
            conn.commit()
        return len(rows)

    def get_payment_collections(
        self,
        company_name: str | None = None,
        search_text: str = "",
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
        followup_by: str = "",
        limit: int = 3000,
        from_date: str = "",
        to_date: str = "",
    ) -> list[dict[str, Any]]:
        month_start, month_end = self._financial_year_bounds()
        clean_from = self._normalize_text(from_date)
        clean_to = self._normalize_text(to_date)
        use_date_bounds = bool(clean_from and clean_to)
        if use_date_bounds:
            month_start, month_end = clean_from, clean_to
        sql = """
            SELECT
                id, company_name, party_name, voucher_type, voucher_number, voucher_date,
                amount, narration, synced_at
            FROM receipt_vouchers
            WHERE 1=1
        """
        params: list[Any] = []
        if use_date_bounds:
            sql += " AND voucher_date >= ? AND voucher_date <= ?"
            params.extend([month_start, month_end])
        if company_name and company_name != "All Companies":
            sql += " AND TRIM(LOWER(company_name)) = TRIM(LOWER(?))"
            params.append(company_name)
        search = self._normalize_text(search_text)
        if search:
            term = f"%{search.lower()}%"
            sql += " AND (LOWER(party_name) LIKE ? OR LOWER(voucher_number) LIKE ? OR LOWER(voucher_type) LIKE ? OR LOWER(narration) LIKE ? OR LOWER(company_name) LIKE ?)"
            params.extend([term, term, term, term, term])
        sql = self._append_party_scope_filters(sql, params, assigned_parties, assigned_party_scopes)
        sql += " ORDER BY voucher_date DESC, id DESC LIMIT ?"
        params.append(int(limit))

        with closing(self.connect()) as conn:
            exact_lookup, party_lookup = self._build_assigned_user_lookup(conn)
            rows = conn.execute(sql, params).fetchall()

        payload: list[dict[str, Any]] = []
        filter_name = self._normalize_text(followup_by).casefold()
        for row in rows:
            item = dict(row)
            assigned_name = self._resolve_assigned_user_name(
                str(item.get("company_name", "") or ""),
                str(item.get("party_name", "") or ""),
                exact_lookup,
                party_lookup,
            )
            if filter_name and filter_name not in {"all users", "all"} and assigned_name.casefold() != filter_name:
                continue
            amount = float(item.get("amount", 0) or 0)
            item["followup_by"] = assigned_name
            item["today_receipt"] = amount
            item["invoice_number"] = item.get("voucher_number", "")
            item["invoice_date"] = item.get("voucher_date", "")
            item["followup_at"] = f"{item.get('voucher_date', '')} 00:00:00" if item.get("voucher_date") else ""
            item["status"] = "Credited"
            payload.append(item)
        return payload

    def get_payment_collection_years(
        self,
        company_name: str | None = None,
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> list[int]:
        sql = """
            SELECT DISTINCT SUBSTR(voucher_date, 1, 4) AS voucher_year
            FROM receipt_vouchers
            WHERE voucher_date GLOB '????-??-??'
        """
        params: list[Any] = []
        if company_name and company_name != "All Companies":
            sql += " AND TRIM(LOWER(company_name)) = TRIM(LOWER(?))"
            params.append(company_name)
        sql = self._append_party_scope_filters(sql, params, assigned_parties, assigned_party_scopes)
        sql += " ORDER BY voucher_year DESC"

        with closing(self.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()

        years: list[int] = []
        for row in rows:
            raw = str(dict(row).get("voucher_year", "") or "").strip()
            if raw.isdigit() and len(raw) == 4:
                years.append(int(raw))
        return years

    def get_followup_history(
        self,
        company_name: str,
        party_name: str,
        sync_key: str = "",
        invoice_number: str = "",
        invoice_date: str = "",
    ) -> list[dict[str, Any]]:
        return self.get_followup_history_for_invoice(
            company_name,
            party_name,
            sync_key=sync_key,
            invoice_number=invoice_number,
            invoice_date=invoice_date,
        )

    def get_followup_history_for_invoice(
        self,
        company_name: str,
        party_name: str,
        sync_key: str = "",
        invoice_number: str = "",
        invoice_date: str = "",
    ) -> list[dict[str, Any]]:
        sql = """
                SELECT * FROM followup_history
                WHERE company_name = ? AND party_name = ?
                ORDER BY id DESC
                """
        with closing(self.connect()) as conn:
            rows = [dict(row) for row in conn.execute(sql, [company_name, party_name]).fetchall()]

        clean_sync_key = str(sync_key or "").strip()
        clean_invoice_number = str(invoice_number or "").strip().casefold()
        target_invoice_date = self._parse_date_value(invoice_date)

        if clean_invoice_number or target_invoice_date is not None:
            invoice_rows = [
                row
                for row in rows
                if (
                    (not clean_invoice_number or str(row.get("invoice_number", "") or "").strip().casefold() == clean_invoice_number)
                    and (
                        target_invoice_date is None
                        or self._parse_date_value(row.get("invoice_date", "")) == target_invoice_date
                    )
                )
            ]
            if invoice_rows:
                return invoice_rows

        if clean_sync_key:
            sync_rows = [row for row in rows if str(row.get("sync_key", "") or "").strip() == clean_sync_key]
            if sync_rows:
                return sync_rows

        return rows

    def delete_followup_history_entry(self, history_id: int) -> None:
        with closing(self.connect()) as conn:
            row = conn.execute(
                "SELECT followup_by FROM followup_history WHERE id = ?", (history_id,)
            ).fetchone()
            conn.execute("DELETE FROM followup_history WHERE id = ?", (history_id,))
            conn.commit()
            if row:
                self._sync_user_total_collection(conn, dict(row).get("followup_by", ""))
                conn.commit()

    def get_total_collection_for_user(self, followup_by: str = "") -> float:
        clean_name = str(followup_by or "").strip()
        if not clean_name:
            return 0.0

        with closing(self.connect()) as conn:
            self._sync_user_total_collection(conn, clean_name)
            conn.commit()
            row = conn.execute(
                """
                SELECT total_collection
                FROM users
                WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?)
                ORDER BY id DESC
                LIMIT 1
                """,
                (clean_name, clean_name),
            ).fetchone()
        return float((dict(row) if row else {}).get("total_collection", 0) or 0)

    def get_user_collection_metrics(self, followup_by: str = "", user_id: int = 0) -> dict[str, float]:
        clean_user_id = int(user_id or 0)
        clean_name = str(followup_by or "").strip()
        if not clean_name and clean_user_id <= 0:
            return {"total_collection": 0.0, "today_collection": 0.0, "collection_goal": 0.0, "delta": 0.0}

        with closing(self.connect()) as conn:
            if clean_user_id > 0:
                row = conn.execute(
                    """
                    SELECT id, total_collection, collection_goal, assigned_parties
                    FROM users
                    WHERE id = ?
                    LIMIT 1
                    """,
                    (clean_user_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT id, total_collection, collection_goal, assigned_parties
                    FROM users
                    WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?)
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (clean_name, clean_name),
                ).fetchone()
            payload = dict(row) if row else {}
            scopes = self._resolve_assigned_party_scopes(conn, str(payload.get("assigned_parties", "") or "")) if payload else []
            total_collection, today_collection = self._calculate_collection_totals_for_scopes(conn, scopes)
            if payload.get("id"):
                conn.execute("UPDATE users SET total_collection = ? WHERE id = ?", (total_collection, int(payload.get("id", 0) or 0)))
                conn.commit()

        collection_goal = float(payload.get("collection_goal", 0) or 0)
        return {
            "total_collection": total_collection,
            "today_collection": today_collection,
            "collection_goal": collection_goal,
            "delta": total_collection - collection_goal,
        }

    def get_user_pending_amount(self, user_id: int) -> float | None:
        clean_user_id = int(user_id or 0)
        if clean_user_id <= 0:
            return None

        # If user has no party restrictions, pending is not meaningful – return None so
        # the admin table can show "-" instead of the whole-DB total.
        assigned_party_scopes = self.get_user_assigned_party_scopes(clean_user_id)
        if not assigned_party_scopes:
            return None

        state = self.get_user_dashboard_state(clean_user_id)
        company_name = self._normalize_text(state.get("company_name", "")) or self._default_main_company_name()
        outstanding_type = self._normalize_text(state.get("outstanding_type", "")) or "Receivables"
        today_only = bool(state.get("today_only", False))
        due_only = bool(state.get("due_only", False))
        search_text = self._normalize_text(state.get("search_text", ""))

        summary = self.get_summary(
            company_name=company_name,
            outstanding_type=outstanding_type,
            today_only=today_only,
            due_only=due_only,
            search_text=search_text,
            assigned_party_scopes=assigned_party_scopes,
        )
        return float(summary.get("pending", 0) or 0)

    def get_summary(
        self,
        company_name: str | None = None,
        outstanding_type: str = "",
        today_only: bool = False,
        due_only: bool = False,
        search_text: str = "",
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        rows = self.get_dashboard_rows(
            company_name=company_name or "All Companies",
            today_only=today_only,
            due_only=due_only,
            search_text=search_text,
            outstanding_type=outstanding_type,
            assigned_parties=assigned_parties,
            assigned_party_scopes=assigned_party_scopes,
        )
        today_date = date.today()

        parties = {
            str(row.get("party_name", "") or "").strip().casefold()
            for row in rows
            if str(row.get("party_name", "") or "").strip()
        }
        pending_total = sum(float(row.get("pending_amount", 0) or 0) for row in rows)
        overdue_total = sum(float(row.get("overdue_amount", 0) or 0) for row in rows)
        today_followups = sum(1 for row in rows if self._is_followup_date_today(row.get("next_followup_date", ""), today_date))

        return {
            "parties": len(parties),
            "total_rows": len(rows),
            "pending": pending_total,
            "overdue": overdue_total,
            "today_followups": today_followups,
        }

    def ensure_admin_user(self) -> None:
        default_admin_name = "System Admin"
        default_admin_username = "admin"
        default_admin_password = "admin@123"

        with closing(self.connect()) as conn:
            admin_row = conn.execute(
                "SELECT id FROM users WHERE role = 'admin' ORDER BY id LIMIT 1"
            ).fetchone()
            if admin_row:
                return

            row = conn.execute(
                "SELECT id FROM users WHERE lower(username) = ?",
                (default_admin_username,),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE users SET role='admin', is_active=1 WHERE id = ?",
                    (int(dict(row)["id"]),),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO users (name, username, password_hash, role, is_active, total_collection, last_login_at)
                    VALUES (?, ?, ?, 'admin', 1, 0, CURRENT_TIMESTAMP)
                    """,
                    (default_admin_name, default_admin_username, self._hash_password(default_admin_password)),
                )
            conn.commit()

    def authenticate_admin(self, username: str, password: str) -> dict[str, Any] | None:
        clean_username = self._normalize_username(username)
        clean_password = str(password or "")
        if not clean_username or not clean_password:
            return None

        with closing(self.connect()) as conn:
            row = conn.execute(
                """
                SELECT * FROM users
                WHERE lower(username) = ?
                  AND password_hash = ?
                  AND role = 'admin'
                  AND is_active = 1
                """,
                (clean_username, self._hash_password(clean_password)),
            ).fetchone()
            if not row:
                return None
            user = dict(row)
            conn.execute("UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?", (int(user["id"]),))
            conn.commit()
            return user

    def _log_admin_event(
        self,
        actor_username: str,
        action: str,
        entity_type: str = "",
        entity_key: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        payload = json.dumps(details or {}, ensure_ascii=False)
        with closing(self.connect()) as conn:
            conn.execute(
                """
                INSERT INTO admin_audit_log (actor_username, action, entity_type, entity_key, details_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    self._normalize_username(actor_username),
                    str(action or "").strip(),
                    str(entity_type or "").strip(),
                    str(entity_key or "").strip(),
                    payload,
                ),
            )
            conn.commit()

    def get_admin_overview(self) -> dict[str, Any]:
        today_value = str(date.today())
        month_start = date.today().replace(day=1).isoformat()
        with closing(self.connect()) as conn:
            self._refresh_all_user_collection_totals(conn)
            conn.commit()
            users_total = int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()[0])
            users_active = int(conn.execute("SELECT COUNT(*) AS c FROM users WHERE is_active = 1").fetchone()[0])
            companies_total = int(conn.execute("SELECT COUNT(*) AS c FROM companies").fetchone()[0])
            open_followups = int(
                conn.execute("SELECT COUNT(*) AS c FROM followups WHERE pending_amount > 0").fetchone()[0]
            )
            due_today = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM followups WHERE TRIM(COALESCE(next_followup_date, '')) = ?",
                    (today_value,),
                ).fetchone()[0]
            )
            collection_month = float(
                conn.execute(
                    """
                    SELECT COALESCE(SUM(amount), 0)
                    FROM receipt_vouchers
                    WHERE voucher_date >= ?
                    """,
                    (month_start,),
                ).fetchone()[0]
                or 0
            )
            tasks_open = int(conn.execute("SELECT COUNT(*) FROM tasks WHERE status IN ('Open', 'In Progress')").fetchone()[0])

        return {
            "users_total": users_total,
            "users_active": users_active,
            "companies_total": companies_total,
            "open_followups": open_followups,
            "due_today": due_today,
            "collection_month": collection_month,
            "tasks_open": tasks_open,
        }

    def get_admin_users(self, search_text: str = "") -> list[dict[str, Any]]:
        sql = "SELECT id, name, username, phone_number, role, is_active, total_collection, collection_goal, created_at, last_login_at FROM users WHERE 1=1"
        params: list[Any] = []
        search = self._normalize_text(search_text)
        if search:
            term = f"%{search.lower()}%"
            sql += " AND (LOWER(name) LIKE ? OR LOWER(username) LIKE ? OR LOWER(COALESCE(phone_number, '')) LIKE ?)"
            params.extend([term, term, term])
        sql += " ORDER BY role DESC, name, username"
        with closing(self.connect()) as conn:
            self._refresh_all_user_collection_totals(conn)
            conn.commit()
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def get_mailing_accounts(self, active_only: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM mailing_accounts WHERE 1=1"
        params: list[Any] = []
        if active_only:
            sql += " AND is_active = 1"
        sql += " ORDER BY display_name"
        with closing(self.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def save_mailing_account(self, payload: dict[str, Any], actor_username: str = "") -> dict[str, Any]:
        account_id = int(payload.get("id", 0) or 0)
        display_name = self._normalize_text(payload.get("display_name", ""))
        smtp_host = self._normalize_text(payload.get("smtp_host", ""))
        smtp_user = self._normalize_text(payload.get("smtp_user", ""))
        smtp_password = str(payload.get("smtp_password", "") or "")
        from_email = self._normalize_text(payload.get("from_email", ""))
        smtp_port = int(payload.get("smtp_port", 587) or 587)
        is_active = 1 if int(payload.get("is_active", 1) or 0) else 0
        default_cc = self._normalize_text(payload.get("default_cc", ""))
        default_bcc = self._normalize_text(payload.get("default_bcc", ""))

        if not display_name:
            raise ValueError("Mail account name is required.")
        if not smtp_host or not smtp_user or not smtp_password or not from_email:
            raise ValueError("SMTP host, user, password, and from email are required.")

        with closing(self.connect()) as conn:
            existing = conn.execute(
                "SELECT id FROM mailing_accounts WHERE lower(display_name) = lower(?)",
                (display_name,),
            ).fetchone()
            existing_id = int((dict(existing) if existing else {}).get("id", 0) or 0)

            if account_id and existing_id and existing_id != account_id:
                raise ValueError("Mail account name already exists.")
            if not account_id and existing_id:
                raise ValueError("Mail account name already exists.")

            if account_id:
                conn.execute(
                    """
                    UPDATE mailing_accounts
                    SET display_name=?, smtp_host=?, smtp_port=?, smtp_user=?, smtp_password=?, from_email=?,
                        is_active=?, default_cc=?, default_bcc=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (display_name, smtp_host, smtp_port, smtp_user, smtp_password, from_email,
                     is_active, default_cc, default_bcc, account_id),
                )
                target_id = account_id
                action = "UPDATE_MAIL_ACCOUNT"
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO mailing_accounts
                        (display_name, smtp_host, smtp_port, smtp_user, smtp_password, from_email, is_active, default_cc, default_bcc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (display_name, smtp_host, smtp_port, smtp_user, smtp_password, from_email,
                     is_active, default_cc, default_bcc),
                )
                target_id = int(cursor.lastrowid)
                action = "CREATE_MAIL_ACCOUNT"
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action=action,
            entity_type="mailing_accounts",
            entity_key=str(target_id),
            details={"display_name": display_name, "smtp_user": smtp_user, "from_email": from_email, "is_active": is_active},
        )

        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM mailing_accounts WHERE id = ?", (target_id,)).fetchone()
        return dict(row) if row else {}

    def delete_mailing_account(self, account_id: int, actor_username: str = "") -> None:
        clean_id = int(account_id or 0)
        if clean_id <= 0:
            return
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM user_mailing_accounts WHERE mailing_account_id = ?", (clean_id,))
            conn.execute("DELETE FROM mailing_accounts WHERE id = ?", (clean_id,))
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="DELETE_MAIL_ACCOUNT",
            entity_type="mailing_accounts",
            entity_key=str(clean_id),
            details={},
        )

    def assign_mailing_account_to_user(self, user_id: int, account_id: int, actor_username: str = "") -> None:
        clean_user_id = int(user_id or 0)
        clean_account_id = int(account_id or 0)
        if clean_user_id <= 0 or clean_account_id <= 0:
            raise ValueError("User and mail account are required.")
        with closing(self.connect()) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO user_mailing_accounts (user_id, mailing_account_id) VALUES (?, ?)",
                (clean_user_id, clean_account_id),
            )
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="ASSIGN_MAIL_ACCOUNT",
            entity_type="user_mailing_accounts",
            entity_key=f"{clean_user_id}:{clean_account_id}",
            details={},
        )

    def unassign_mailing_account_from_user(self, user_id: int, account_id: int, actor_username: str = "") -> None:
        clean_user_id = int(user_id or 0)
        clean_account_id = int(account_id or 0)
        if clean_user_id <= 0 or clean_account_id <= 0:
            return
        with closing(self.connect()) as conn:
            conn.execute(
                "DELETE FROM user_mailing_accounts WHERE user_id = ? AND mailing_account_id = ?",
                (clean_user_id, clean_account_id),
            )
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="UNASSIGN_MAIL_ACCOUNT",
            entity_type="user_mailing_accounts",
            entity_key=f"{clean_user_id}:{clean_account_id}",
            details={},
        )

    def get_user_mailing_accounts(self, user_id: int) -> list[dict[str, Any]]:
        clean_user_id = int(user_id or 0)
        if clean_user_id <= 0:
            return []
        with closing(self.connect()) as conn:
            rows = conn.execute(
                """
                SELECT m.*
                FROM mailing_accounts m
                INNER JOIN user_mailing_accounts uma ON uma.mailing_account_id = m.id
                WHERE uma.user_id = ? AND m.is_active = 1
                ORDER BY m.display_name
                """,
                (clean_user_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_user_by_admin(self, payload: dict[str, Any], actor_username: str = "") -> dict[str, Any]:
        clean_name = self._normalize_text(payload.get("name", ""))
        clean_username = self._normalize_username(payload.get("username", ""))
        clean_phone_number = self._normalize_text(payload.get("phone_number", ""))
        clean_password = str(payload.get("password", "") or "")
        clean_role = self._normalize_role(payload.get("role", "user"))
        is_active = 1 if bool(payload.get("is_active", True)) else 0

        if not clean_name or not clean_username or not clean_password:
            raise ValueError("Name, username and password are required.")

        with closing(self.connect()) as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE lower(username) = ?",
                (clean_username,),
            ).fetchone()
            if existing:
                raise ValueError("Username already exists.")
            cursor = conn.execute(
                """
                INSERT INTO users (name, username, phone_number, password_hash, role, is_active, total_collection, collection_goal, last_login_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?, CURRENT_TIMESTAMP)
                """,
                (
                    clean_name,
                    clean_username,
                    clean_phone_number,
                    self._hash_password(clean_password),
                    clean_role,
                    is_active,
                    float(payload.get("collection_goal", 0) or 0),
                ),
            )
            user_id = int(cursor.lastrowid)
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="CREATE_USER",
            entity_type="users",
            entity_key=str(user_id),
            details={"username": clean_username, "phone_number": clean_phone_number, "role": clean_role, "is_active": is_active},
        )

        with closing(self.connect()) as conn:
            row = conn.execute(
                "SELECT id, name, username, phone_number, role, is_active, total_collection, collection_goal, created_at, last_login_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return dict(row) if row else {}

    def update_user_governance(
        self,
        user_id: int,
        role: str | None = None,
        is_active: int | None = None,
        collection_goal: float | None = None,
        phone_number: str | None = None,
        actor_username: str = "",
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        details: dict[str, Any] = {}

        if role is not None:
            clean_role = self._normalize_role(role)
            updates.append("role = ?")
            params.append(clean_role)
            details["role"] = clean_role
        if is_active is not None:
            active_value = 1 if int(is_active) else 0
            updates.append("is_active = ?")
            params.append(active_value)
            details["is_active"] = active_value
        if collection_goal is not None:
            goal_value = max(float(collection_goal or 0), 0.0)
            updates.append("collection_goal = ?")
            params.append(goal_value)
            details["collection_goal"] = goal_value
        if phone_number is not None:
            clean_phone_number = self._normalize_text(phone_number)
            updates.append("phone_number = ?")
            params.append(clean_phone_number)
            details["phone_number"] = clean_phone_number
        if not updates:
            return

        params.append(int(user_id))
        with closing(self.connect()) as conn:
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="UPDATE_USER",
            entity_type="users",
            entity_key=str(user_id),
            details=details,
        )

    def reset_user_password(self, user_id: int, new_password: str, actor_username: str = "") -> None:
        clean_password = str(new_password or "")
        if not clean_password:
            raise ValueError("Password cannot be empty.")

        with closing(self.connect()) as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (self._hash_password(clean_password), int(user_id)),
            )
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="RESET_PASSWORD",
            entity_type="users",
            entity_key=str(user_id),
        )

    def delete_user_by_admin(self, user_id: int, actor_username: str = "") -> None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT username, role FROM users WHERE id = ?", (int(user_id),)).fetchone()
            if not row:
                return
            row_payload = dict(row)
            if row_payload.get("role") == "admin":
                admin_count = int(conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0])
                if admin_count <= 1:
                    raise ValueError("At least one admin user must exist.")
            conn.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="DELETE_USER",
            entity_type="users",
            entity_key=str(user_id),
            details={"username": row_payload.get("username", "")},
        )

    def get_admin_followups(
        self,
        company_name: str = "",
        followup_by: str = "",
        status: str = "",
        outstanding_type: str = "",
        today_only: bool = False,
        search_text: str = "",
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM followups WHERE 1=1"
        params: list[Any] = []

        company = self._normalize_text(company_name)
        user_name = self._normalize_text(followup_by)
        followup_status = self._normalize_text(status)
        type_name = self._normalize_text(outstanding_type)
        search = self._normalize_text(search_text)

        if company and company != "All Companies":
            sql += " AND company_name = ?"
            params.append(company)
        if user_name and user_name != "All Users":
            sql += " AND lower(followup_by) = lower(?)"
            params.append(user_name)
        if followup_status and followup_status != "All":
            sql += " AND status = ?"
            params.append(followup_status)
        if type_name and type_name != "All Outstandings":
            sql += " AND outstanding_type = ?"
            params.append(type_name)
        if today_only:
            today_iso = date.today().strftime("%Y-%m-%d")
            today_local = date.today().strftime("%d-%m-%Y")
            sql += " AND TRIM(COALESCE(next_followup_date, '')) IN (?, ?)"
            params.extend([today_iso, today_local])
        if search:
            term = f"%{search.lower()}%"
            sql += " AND (LOWER(party_name) LIKE ? OR LOWER(invoice_number) LIKE ? OR LOWER(contact_person) LIKE ? OR LOWER(mobile_no) LIKE ? OR LOWER(followup_remarks) LIKE ? OR LOWER(payment_remarks) LIKE ?)"
            params.extend([term, term, term, term, term, term])

        sql += " ORDER BY updated_at DESC, id DESC LIMIT ?"
        params.append(int(limit))

        with closing(self.connect()) as conn:
            self._roll_due_followup_remarks(conn)
            conn.commit()
            rows = conn.execute(sql, params).fetchall()
        payload: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["remarks"] = item.get("followup_remarks") or item.get("payment_remarks") or ""
            payload.append(item)
        return payload

    def get_admin_collections(
        self,
        company_name: str = "",
        followup_by: str = "",
        search_text: str = "",
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        rows = self.get_payment_collections(
            company_name=company_name,
            search_text=search_text,
            followup_by=followup_by,
            limit=limit,
        )
        for item in rows:
            item["remarks"] = item.get("narration", "")
        return rows

    def save_task(self, task: dict[str, Any], actor_username: str = "") -> dict[str, Any]:
        title = self._normalize_text(task.get("title", ""))
        if not title:
            raise ValueError("Task title is required.")

        description = self._normalize_text(task.get("description", ""))
        assigned_user = self._normalize_text(task.get("assigned_user", ""))
        company_name = self._normalize_text(task.get("company_name", ""))
        party_name = self._normalize_text(task.get("party_name", ""))
        due_date = self._normalize_text(task.get("due_date", ""))
        task_comment = self._normalize_text(task.get("task_comment", ""))
        priority = self._normalize_text(task.get("priority", "Medium")) or "Medium"
        if priority not in {"Low", "Medium", "High", "Critical"}:
            priority = "Medium"
        status = self._normalize_text(task.get("status", "Open")) or "Open"
        if status not in {"Open", "In Progress", "Blocked", "Done", "Cancelled"}:
            status = "Open"

        task_id = int(task.get("id", 0) or 0)
        actor_key = self._normalize_username(actor_username)

        def _resolve_user_targets(conn: sqlite3.Connection, identity: str) -> set[str]:
            clean = self._normalize_text(identity)
            if not clean:
                return set()
            targets = {clean.casefold()}
            row = conn.execute(
                "SELECT name, username FROM users WHERE lower(name) = lower(?) OR lower(username) = lower(?) LIMIT 1",
                (clean, clean),
            ).fetchone()
            if row:
                payload = dict(row)
                for value in (payload.get("name", ""), payload.get("username", "")):
                    text = str(value or "").strip().casefold()
                    if text:
                        targets.add(text)
            return targets

        def _push_task_notification(conn: sqlite3.Connection, recipient: str, message: str, item_task_id: int) -> None:
            text = self._normalize_text(message)
            if not text:
                return
            for target in _resolve_user_targets(conn, recipient):
                conn.execute(
                    "INSERT INTO task_notifications (recipient_key, task_id, message) VALUES (?, ?, ?)",
                    (target, int(item_task_id), text),
                )

        with closing(self.connect()) as conn:
            existing_task: dict[str, Any] = {}
            if task_id:
                row_existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
                existing_task = dict(row_existing) if row_existing else {}

            if task_id:
                conn.execute(
                    """
                    UPDATE tasks
                    SET title=?, description=?, assigned_user=?, company_name=?, party_name=?, due_date=?,
                        priority=?, status=?, task_comment=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (
                        title,
                        description,
                        assigned_user,
                        company_name,
                        party_name,
                        due_date,
                        priority,
                        status,
                        task_comment,
                        task_id,
                    ),
                )
                action = "UPDATE_TASK"
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO tasks (title, description, assigned_user, company_name, party_name, due_date, priority, status, created_by, task_comment)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        title,
                        description,
                        assigned_user,
                        company_name,
                        party_name,
                        due_date,
                        priority,
                        status,
                        actor_key,
                        task_comment,
                    ),
                )
                task_id = int(cursor.lastrowid)
                action = "CREATE_TASK"

            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            saved_task = dict(row) if row else {}

            if action == "CREATE_TASK" and assigned_user:
                creator_label = actor_key or "system"
                _push_task_notification(
                    conn,
                    assigned_user,
                    f"New task assigned by {creator_label}: {title}",
                    task_id,
                )
            elif existing_task:
                old_status = self._normalize_text(existing_task.get("status", "Open")) or "Open"
                old_assigned = self._normalize_text(existing_task.get("assigned_user", ""))
                creator_key = self._normalize_text(existing_task.get("created_by", ""))
                actor_label = actor_key or "system"

                if old_assigned.casefold() != assigned_user.casefold() and assigned_user:
                    _push_task_notification(
                        conn,
                        assigned_user,
                        f"Task assigned by {actor_label}: {title}",
                        task_id,
                    )

                if old_status != status:
                    note_suffix = f" | note: {task_comment}" if task_comment else ""
                    if creator_key:
                        _push_task_notification(
                            conn,
                            creator_key,
                            f"Task status updated to {status} by {actor_label}: {title}{note_suffix}",
                            task_id,
                        )
                    if assigned_user:
                        _push_task_notification(
                            conn,
                            assigned_user,
                            f"Task status changed to {status}: {title}{note_suffix}",
                            task_id,
                        )

            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action=action,
            entity_type="tasks",
            entity_key=str(task_id),
            details={
                "title": title,
                "assigned_user": assigned_user,
                "status": status,
                "priority": priority,
                "task_comment": task_comment,
            },
        )

        return saved_task

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (int(task_id),)).fetchone()
        return dict(row) if row else None

    def get_admin_tasks(
        self,
        assigned_user: str = "",
        status: str = "",
        priority: str = "",
        search_text: str = "",
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM tasks WHERE 1=1"
        params: list[Any] = []

        assignee = self._normalize_text(assigned_user)
        state = self._normalize_text(status)
        level = self._normalize_text(priority)
        search = self._normalize_text(search_text)

        if assignee and assignee != "All Users":
            sql += " AND lower(assigned_user) = lower(?)"
            params.append(assignee)
        if state and state != "All":
            sql += " AND status = ?"
            params.append(state)
        if level and level != "All":
            sql += " AND priority = ?"
            params.append(level)
        if search:
            term = f"%{search.lower()}%"
            sql += " AND (LOWER(title) LIKE ? OR LOWER(description) LIKE ? OR LOWER(company_name) LIKE ? OR LOWER(party_name) LIKE ?)"
            params.extend([term, term, term, term])

        sql += " ORDER BY CASE priority WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END DESC, due_date, updated_at DESC LIMIT ?"
        params.append(int(limit))

        with closing(self.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def get_active_user_names(self) -> list[str]:
        with closing(self.connect()) as conn:
            rows = conn.execute(
                """
                SELECT name
                FROM users
                WHERE is_active = 1
                ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, name
                """
            ).fetchall()
        names: list[str] = []
        for row in rows:
            name = str(dict(row).get("name", "") or "").strip()
            if name and name not in names:
                names.append(name)
        return names

    def get_user_assignments(self, name: str = "", username: str = "", limit: int = 100) -> list[dict[str, Any]]:
        assignee_name = self._normalize_text(name)
        assignee_username = self._normalize_text(username)
        if not assignee_name and not assignee_username:
            return []

        sql = """
            SELECT *
            FROM tasks
            WHERE status IN ('Open', 'In Progress', 'Blocked')
              AND (
                    lower(assigned_user) = lower(?)
                 OR lower(assigned_user) = lower(?)
              )
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
        """

        with closing(self.connect()) as conn:
            rows = conn.execute(sql, (assignee_name, assignee_username, int(limit))).fetchall()
        return [dict(row) for row in rows]

    def get_user_tasks(
        self,
        name: str = "",
        username: str = "",
        status: str = "",
        priority: str = "",
        search_text: str = "",
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        assignee_name = self._normalize_text(name)
        assignee_username = self._normalize_text(username)
        if not assignee_name and not assignee_username:
            return []

        state = self._normalize_text(status)
        level = self._normalize_text(priority)
        search = self._normalize_text(search_text)

        sql = """
            SELECT *
            FROM tasks
            WHERE (
                    lower(assigned_user) = lower(?)
                 OR lower(assigned_user) = lower(?)
                 OR lower(created_by) = lower(?)
            )
        """
        params: list[Any] = [assignee_name, assignee_username, assignee_username]

        if state and state != "All":
            sql += " AND status = ?"
            params.append(state)
        if level and level != "All":
            sql += " AND priority = ?"
            params.append(level)
        if search:
            term = f"%{search.lower()}%"
            sql += " AND (LOWER(title) LIKE ? OR LOWER(description) LIKE ? OR LOWER(company_name) LIKE ? OR LOWER(party_name) LIKE ?)"
            params.extend([term, term, term, term])

        sql += " ORDER BY CASE priority WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END DESC, due_date, updated_at DESC LIMIT ?"
        params.append(int(limit))

        with closing(self.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def get_task_notifications(
        self,
        name: str = "",
        username: str = "",
        limit: int = 100,
        unread_only: bool = False,
    ) -> list[dict[str, Any]]:
        name_key = self._normalize_text(name).casefold()
        username_key = self._normalize_text(username).casefold()
        keys = {item for item in (name_key, username_key) if item}
        if not keys:
            return []

        placeholders = ",".join(["?"] * len(keys))
        sql = f"""
            SELECT id, recipient_key, task_id, message, is_read, created_at
            FROM task_notifications
            WHERE lower(recipient_key) IN ({placeholders})
        """
        if unread_only:
            sql += " AND is_read = 0"
        sql += " ORDER BY id DESC LIMIT ?"
        params: list[Any] = [*keys, int(limit)]
        with closing(self.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def mark_task_notifications_read(self, name: str = "", username: str = "") -> int:
        name_key = self._normalize_text(name).casefold()
        username_key = self._normalize_text(username).casefold()
        keys = {item for item in (name_key, username_key) if item}
        if not keys:
            return 0

        placeholders = ",".join(["?"] * len(keys))
        sql = f"UPDATE task_notifications SET is_read = 1 WHERE lower(recipient_key) IN ({placeholders}) AND is_read = 0"
        with closing(self.connect()) as conn:
            cursor = conn.execute(sql, [*keys])
            conn.commit()
            return int(cursor.rowcount or 0)

    def clear_task_notifications(self, name: str = "", username: str = "") -> int:
        name_key = self._normalize_text(name).casefold()
        username_key = self._normalize_text(username).casefold()
        keys = {item for item in (name_key, username_key) if item}
        if not keys:
            return 0

        placeholders = ",".join(["?"] * len(keys))
        sql = f"DELETE FROM task_notifications WHERE lower(recipient_key) IN ({placeholders})"
        with closing(self.connect()) as conn:
            cursor = conn.execute(sql, [*keys])
            conn.commit()
            return int(cursor.rowcount or 0)

    def delete_task(self, task_id: int, actor_username: str = "") -> None:
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (int(task_id),))
            conn.commit()

        self._log_admin_event(
            actor_username=actor_username,
            action="DELETE_TASK",
            entity_type="tasks",
            entity_key=str(task_id),
        )

    def get_admin_audit_logs(self, limit: int = 500) -> list[dict[str, Any]]:
        with closing(self.connect()) as conn:
            rows = conn.execute(
                """
                SELECT id, actor_username, action, entity_type, entity_key, details_json, created_at
                FROM admin_audit_log
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()

        payload: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["details"] = json.loads(item.get("details_json") or "{}")
            except json.JSONDecodeError:
                item["details"] = {}
            payload.append(item)
        return payload
