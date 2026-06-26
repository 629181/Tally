from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


class RemoteDatabaseManager:
    def __init__(self, api_base_url: str, db_path: str | Path):
        self.api_base_url = str(api_base_url or '').rstrip('/')
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.session_path = self.db_path.parent / 'cloud_session.json'
        timeout_raw = str(os.getenv('TALLY_API_TIMEOUT_SECONDS', '30') or '30').strip()
        try:
            timeout_value = float(timeout_raw)
        except ValueError:
            timeout_value = 12.0
        # Avoid hanging UI forever on a stuck network call while keeping enough room for slow links.
        self.request_timeout_seconds = max(3.0, min(timeout_value, 120.0))
        self._session = self._load_session()

    def _load_session(self) -> dict[str, Any]:
        if not self.session_path.exists():
            return {'token': '', 'user': None}
        try:
            payload = json.loads(self.session_path.read_text(encoding='utf-8'))
            if not isinstance(payload, dict):
                return {'token': '', 'user': None}
            payload.setdefault('token', '')
            payload.setdefault('user', None)
            payload.setdefault('dashboard_state', {})
            return payload
        except Exception:
            return {'token': '', 'user': None}

    def _save_session(self) -> None:
        self.session_path.write_text(json.dumps(self._session, ensure_ascii=False, indent=2), encoding='utf-8')

    def _clear_session(self) -> None:
        self._session = {'token': '', 'user': None, 'dashboard_state': {}}
        if self.session_path.exists():
            self.session_path.unlink(missing_ok=True)

    def _headers(self, with_auth: bool = True) -> dict[str, str]:
        headers = {'Content-Type': 'application/json'}
        token = str(self._session.get('token', '') or '').strip()
        if with_auth and token:
            headers['Authorization'] = f'Bearer {token}'
        return headers

    def _request(
        self,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        with_auth: bool = True,
        method: str = 'POST',
        timeout: float | None = None,
    ) -> Any:
        url = f'{self.api_base_url}{path}'
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        request = urllib.request.Request(url, data=data, headers=self._headers(with_auth=with_auth), method=method)
        try:
            open_kwargs: dict[str, float] = {}
            if timeout is not None and timeout > 0:
                open_kwargs['timeout'] = timeout
            with urllib.request.urlopen(request, **open_kwargs) as response:
                text = response.read().decode('utf-8', errors='ignore')
        except urllib.error.HTTPError as exc:
            body = exc.read().decode('utf-8', errors='ignore')
            try:
                payload = json.loads(body)
                message = payload.get('error') or payload.get('message') or body
            except Exception:
                message = body or str(exc)
            raise RuntimeError(message) from exc
        except urllib.error.URLError as exc:
            reason = str(getattr(exc, 'reason', exc) or '').strip()
            if 'timed out' in reason.lower():
                effective_timeout = timeout if timeout is not None and timeout > 0 else self.request_timeout_seconds
                raise RuntimeError(f'Cloud API request timed out after {effective_timeout:.0f}s') from exc
            raise RuntimeError(f'Could not reach cloud API: {reason or exc}') from exc
        except (TimeoutError, socket.timeout) as exc:
            effective_timeout = timeout if timeout is not None and timeout > 0 else self.request_timeout_seconds
            raise RuntimeError(f'Cloud API request timed out after {effective_timeout:.0f}s') from exc

        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def _rpc(
        self,
        method_name: str,
        payload: dict[str, Any] | None = None,
        *,
        with_auth: bool = True,
        timeout: float | None = None,
    ) -> Any:
        effective_timeout = self.request_timeout_seconds if timeout is None else timeout
        request_payload = {'method': method_name, 'payload': payload or {}}
        try:
            response = self._request(
                '/api/storage/rpc',
                request_payload,
                with_auth=with_auth,
                timeout=effective_timeout,
            )
        except RuntimeError as exc:
            message = str(exc or '')
            should_retry = timeout is None and 'timed out' in message.casefold()
            if not should_retry:
                raise
            retry_timeout = max(self.request_timeout_seconds * 2, 30.0)
            retry_timeout = min(retry_timeout, 120.0)
            response = self._request(
                '/api/storage/rpc',
                request_payload,
                with_auth=with_auth,
                timeout=retry_timeout,
            )
        if isinstance(response, dict) and response.get('ok'):
            return response.get('result')
        if isinstance(response, dict) and response.get('error'):
            raise RuntimeError(str(response['error']))
        return response

    def initialize(self) -> None:
        self._rpc('initialize', {}, with_auth=False)

    def authenticate_user(self, username: str, password: str) -> dict[str, Any] | None:
        response = self._request('/api/auth/login', {'username': username, 'password': password}, with_auth=False)
        if not isinstance(response, dict) or not response.get('token') or not response.get('user'):
            return None
        self._session['token'] = response['token']
        self._session['user'] = response['user']
        self._save_session()
        return response['user']

    def authenticate_admin(self, username: str, password: str) -> dict[str, Any] | None:
        response = self._request('/api/auth/admin-login', {'username': username, 'password': password}, with_auth=False)
        if not isinstance(response, dict) or not response.get('token') or not response.get('user'):
            return None
        self._session['token'] = response['token']
        self._session['user'] = response['user']
        self._save_session()
        return response['user']

    def get_current_user(self) -> dict[str, Any] | None:
        token = str(self._session.get('token', '') or '').strip()
        if not token:
            return None
        try:
            user = self._request('/api/auth/me', None, method='GET')
        except Exception:
            return self._session.get('user')
        if isinstance(user, dict):
            self._session['user'] = user
            self._save_session()
            return user
        return None

    def logout_current_user(self) -> None:
        self._clear_session()

    def set_user_dashboard_state(self, user_id: int, company_name: str, outstanding_type: str, today_only: bool, due_only: bool, search_text: str) -> None:
        self._rpc(
            'set_user_dashboard_state',
            {
                'user_id': int(user_id or 0),
                'company_name': company_name,
                'outstanding_type': outstanding_type,
                'today_only': bool(today_only),
                'due_only': bool(due_only),
                'search_text': search_text,
            },
        )

    def get_companies(self) -> list[dict[str, Any]]:
        return self._rpc('get_companies', {}, with_auth=False) or []

    def get_company(self, name: str) -> dict[str, Any] | None:
        return self._rpc('get_company', {'name': name}, with_auth=False)

    def save_company(self, company: dict[str, Any]) -> None:
        self._rpc('save_company', {'company': company}, with_auth=False)

    def delete_company(self, name: str) -> None:
        self._rpc('delete_company', {'name': name}, with_auth=False)

    def sync_party_data(self, company_name: str, rows: list[dict[str, Any]]) -> int:
        return int(
            self._rpc(
                'sync_party_data',
                {'company_name': company_name, 'rows': rows},
                with_auth=False,
                timeout=0,
            ) or 0
        )

    def sync_receipt_vouchers(self, company_name: str, rows: list[dict[str, Any]]) -> int:
        return int(
            self._rpc(
                'sync_receipt_vouchers',
                {'company_name': company_name, 'rows': rows},
                with_auth=False,
                timeout=0,
            ) or 0
        )

    def get_dashboard_rows(
        self,
        company_name: str | None = None,
        today_only: bool = False,
        due_only: bool = False,
        search_text: str = '',
        outstanding_type: str = '',
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> list[dict[str, Any]]:
        return self._rpc(
            'get_dashboard_rows',
            {
                'company_name': company_name or 'All Companies',
                'today_only': bool(today_only),
                'due_only': bool(due_only),
                'search_text': search_text,
                'outstanding_type': outstanding_type,
                'assigned_parties': assigned_parties or [],
                'assigned_party_scopes': assigned_party_scopes or [],
            },
            with_auth=False,
        ) or []

    def get_summary(
        self,
        company_name: str | None = None,
        outstanding_type: str = '',
        today_only: bool = False,
        due_only: bool = False,
        search_text: str = '',
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        return self._rpc(
            'get_summary',
            {
                'company_name': company_name or 'All Companies',
                'outstanding_type': outstanding_type,
                'today_only': bool(today_only),
                'due_only': bool(due_only),
                'search_text': search_text,
                'assigned_parties': assigned_parties or [],
                'assigned_party_scopes': assigned_party_scopes or [],
            },
            with_auth=False,
        ) or {}

    def get_payment_collections(
        self,
        company_name: str | None = None,
        search_text: str = '',
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
        followup_by: str = '',
        limit: int = 3000,
        from_date: str = '',
        to_date: str = '',
    ) -> list[dict[str, Any]]:
        return self._rpc(
            'get_payment_collections',
            {
                'company_name': company_name or 'All Companies',
                'search_text': search_text,
                'assigned_parties': assigned_parties or [],
                'assigned_party_scopes': assigned_party_scopes or [],
                'followup_by': followup_by,
                'limit': int(limit),
                'from_date': from_date,
                'to_date': to_date,
            },
            timeout=45,
        ) or []

    def get_payment_collection_years(
        self,
        company_name: str | None = None,
        assigned_parties: list[str] | None = None,
        assigned_party_scopes: list[tuple[str, str]] | None = None,
    ) -> list[int]:
        return self._rpc(
            'get_payment_collection_years',
            {
                'company_name': company_name or 'All Companies',
                'assigned_parties': assigned_parties or [],
                'assigned_party_scopes': assigned_party_scopes or [],
            },
            timeout=30,
        ) or []

    def get_followup_history(
        self,
        company_name: str,
        party_name: str,
        sync_key: str = '',
        invoice_number: str = '',
        invoice_date: str = '',
    ) -> list[dict[str, Any]]:
        return self._rpc(
            'get_followup_history',
            {
                'company_name': company_name,
                'party_name': party_name,
                'sync_key': sync_key,
                'invoice_number': invoice_number,
                'invoice_date': invoice_date,
            },
        ) or []

    def delete_followup_history_entry(self, history_id: int) -> None:
        self._rpc('delete_followup_history_entry', {'history_id': int(history_id)})

    def save_followup(self, company_name: str, record: dict[str, Any]) -> None:
        self._rpc('save_followup', {'company_name': company_name, 'record': record})

    def get_user_collection_metrics(self, followup_by: str = '', user_id: int = 0) -> dict[str, float]:
        return self._rpc('get_user_collection_metrics', {'followup_by': followup_by, 'user_id': int(user_id or 0)}) or {'total_collection': 0.0, 'collection_goal': 0.0, 'delta': 0.0}

    def get_admin_users(self, search_text: str = '') -> list[dict[str, Any]]:
        return self._rpc('get_admin_users', {'search_text': search_text}, with_auth=False) or []

    def create_user_by_admin(self, payload: dict[str, Any], actor_username: str = '') -> dict[str, Any]:
        return self._rpc('create_user_by_admin', {'payload': payload, 'actor_username': actor_username}) or {}

    def update_user_governance(self, user_id: int, role: str | None = None, is_active: int | None = None, collection_goal: float | None = None, phone_number: str | None = None, actor_username: str = '') -> None:
        payload: dict[str, Any] = {'user_id': user_id, 'actor_username': actor_username}
        if role is not None:
            payload['role'] = role
        if is_active is not None:
            payload['is_active'] = is_active
        if collection_goal is not None:
            payload['collection_goal'] = collection_goal
        if phone_number is not None:
            payload['phone_number'] = phone_number
        self._rpc('update_user_governance', payload)

    def reset_user_password(self, user_id: int, new_password: str, actor_username: str = '') -> None:
        self._rpc('reset_user_password', {'user_id': user_id, 'new_password': new_password, 'actor_username': actor_username})

    def delete_user_by_admin(self, user_id: int, actor_username: str = '') -> None:
        self._rpc('delete_user_by_admin', {'user_id': user_id, 'actor_username': actor_username})

    def get_admin_followups(self, company_name: str = '', followup_by: str = '', status: str = '', outstanding_type: str = '', today_only: bool = False, search_text: str = '', limit: int = 500) -> list[dict[str, Any]]:
        return self._rpc('get_admin_followups', {'company_name': company_name, 'followup_by': followup_by, 'status': status, 'outstanding_type': outstanding_type, 'today_only': today_only, 'search_text': search_text, 'limit': int(limit)}) or []

    def get_admin_collections(self, company_name: str = '', followup_by: str = '', search_text: str = '', limit: int = 1000) -> list[dict[str, Any]]:
        rows = self._rpc(
            'get_payment_collections',
            {
                'company_name': company_name,
                'followup_by': followup_by,
                'search_text': search_text,
                'limit': int(limit),
            },
            timeout=45,
        ) or []
        for item in rows:
            if not item.get('remarks'):
                item['remarks'] = item.get('narration', '')
        return rows

    def save_task(self, task: dict[str, Any], actor_username: str = '') -> dict[str, Any]:
        return self._rpc('save_task', {'task': task, 'actor_username': actor_username}) or {}

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        return self._rpc('get_task', {'task_id': int(task_id)})

    def get_admin_tasks(self, assigned_user: str = '', status: str = '', priority: str = '', search_text: str = '', limit: int = 1000) -> list[dict[str, Any]]:
        return self._rpc('get_admin_tasks', {'assigned_user': assigned_user, 'status': status, 'priority': priority, 'search_text': search_text, 'limit': int(limit)}) or []

    def delete_task(self, task_id: int, actor_username: str = '') -> None:
        self._rpc('delete_task', {'task_id': int(task_id), 'actor_username': actor_username})

    def get_active_user_names(self) -> list[str]:
        return self._rpc('get_active_user_names', {}, with_auth=False) or []

    def get_user_assignments(self, name: str = '', username: str = '', limit: int = 100) -> list[dict[str, Any]]:
        return self._rpc('get_user_assignments', {'name': name, 'username': username, 'limit': int(limit)}, timeout=30) or []

    def get_user_tasks(self, name: str = '', username: str = '', status: str = '', priority: str = '', search_text: str = '', limit: int = 1000) -> list[dict[str, Any]]:
        return self._rpc('get_user_tasks', {'name': name, 'username': username, 'status': status, 'priority': priority, 'search_text': search_text, 'limit': int(limit)}, timeout=30) or []

    def get_task_notifications(self, name: str = '', username: str = '', limit: int = 100, unread_only: bool = False) -> list[dict[str, Any]]:
        return self._rpc('get_task_notifications', {'name': name, 'username': username, 'limit': int(limit), 'unread_only': bool(unread_only)}, timeout=30) or []

    def mark_task_notifications_read(self, name: str = '', username: str = '') -> int:
        return int(self._rpc('mark_task_notifications_read', {'name': name, 'username': username}) or 0)

    def clear_task_notifications(self, name: str = '', username: str = '') -> int:
        return int(self._rpc('clear_task_notifications', {'name': name, 'username': username}) or 0)

    def get_admin_overview(self) -> dict[str, Any]:
        return self._rpc('get_admin_overview', {}) or {}

    def get_mailing_accounts(self, active_only: bool = False) -> list[dict[str, Any]]:
        return self._rpc('get_mailing_accounts', {'active_only': bool(active_only)}) or []

    def save_mailing_account(self, payload: dict[str, Any], actor_username: str = '') -> dict[str, Any]:
        return self._rpc('save_mailing_account', {'payload': payload, 'actor_username': actor_username}) or {}

    def delete_mailing_account(self, account_id: int, actor_username: str = '') -> None:
        self._rpc('delete_mailing_account', {'account_id': int(account_id), 'actor_username': actor_username})

    def assign_mailing_account_to_user(self, user_id: int, account_id: int, actor_username: str = '') -> None:
        self._rpc('assign_mailing_account_to_user', {'user_id': int(user_id), 'account_id': int(account_id), 'actor_username': actor_username})

    def unassign_mailing_account_from_user(self, user_id: int, account_id: int, actor_username: str = '') -> None:
        self._rpc('unassign_mailing_account_from_user', {'user_id': int(user_id), 'account_id': int(account_id), 'actor_username': actor_username})

    def get_user_mailing_accounts(self, user_id: int) -> list[dict[str, Any]]:
        return self._rpc('get_user_mailing_accounts', {'user_id': int(user_id)}) or []

    def get_admin_audit_logs(self, limit: int = 500) -> list[dict[str, Any]]:
        return self._rpc('get_admin_audit_logs', {'limit': int(limit)}) or []

    def get_user_assigned_parties(self, user_id: int) -> list[str]:
        return self._rpc('get_user_assigned_parties', {'user_id': int(user_id)}) or []

    def get_user_assigned_party_scopes(self, user_id: int) -> list[tuple[str, str]]:
        rows = self._rpc('get_user_assigned_party_scopes', {'user_id': int(user_id)}) or []
        return [(str(item[0] or ''), str(item[1] or '')) for item in rows]

    def set_user_assigned_parties(self, user_id: int, parties: list[dict[str, Any] | str], actor_username: str = '') -> None:
        normalized: list[dict[str, str]] = []
        for item in parties:
            if isinstance(item, dict):
                normalized.append({'company_name': str(item.get('company_name', '') or ''), 'party_name': str(item.get('party_name', '') or '')})
            else:
                normalized.append({'company_name': '', 'party_name': str(item or '')})
        self._rpc('set_user_assigned_parties', {'user_id': int(user_id), 'parties': normalized, 'actor_username': actor_username})

    def get_user_pending_amount(self, user_id: int) -> float | None:
        value = self._rpc('get_user_pending_amount', {'user_id': int(user_id)})
        if value is None:
            return None
        return float(value or 0)
