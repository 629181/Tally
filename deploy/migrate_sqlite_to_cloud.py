from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

TABLES = [
    'companies',
    'users',
    'followups',
    'followup_history',
    'tasks',
    'task_notifications',
    'admin_audit_log',
    'mailing_accounts',
    'user_mailing_accounts',
    'app_state',
]


def load_table_rows(conn: sqlite3.Connection, table_name: str) -> list[dict]:
    try:
        rows = conn.execute(f'SELECT * FROM {table_name}').fetchall()
    except sqlite3.OperationalError:
        return []
    return [dict(row) for row in rows]


def post_import(api_base_url: str, import_secret: str, tables: dict[str, list[dict]]) -> dict:
    payload = json.dumps({'tables': tables}, ensure_ascii=False).encode('utf-8')
    request = urllib.request.Request(
        f"{api_base_url.rstrip('/')}/api/setup/import",
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'X-Import-Secret': import_secret,
        },
        method='POST',
    )
    with urllib.request.urlopen(request) as response:
        body = response.read().decode('utf-8', errors='ignore')
    return json.loads(body) if body else {'ok': False}


def main() -> int:
    parser = argparse.ArgumentParser(description='Migrate local Tally SQLite data to the cloud API.')
    parser.add_argument('--sqlite-db', required=True, help='Absolute path to the local SQLite database file.')
    parser.add_argument('--api-base-url', required=True, help='Base URL of the deployed cloud API, for example https://nextgeneng.co.in/tally-api')
    parser.add_argument('--import-secret', required=True, help='IMPORT_SECRET configured on the cloud API host.')
    args = parser.parse_args()

    sqlite_path = Path(args.sqlite_db).expanduser().resolve()
    if not sqlite_path.exists():
        print(f'SQLite database not found: {sqlite_path}', file=sys.stderr)
        return 1

    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row
    try:
        tables = {table_name: load_table_rows(conn, table_name) for table_name in TABLES}
    finally:
        conn.close()

    summary = {table_name: len(rows) for table_name, rows in tables.items()}
    print('Preparing import with row counts:')
    for table_name in TABLES:
        print(f'  {table_name}: {summary.get(table_name, 0)}')

    try:
        result = post_import(args.api_base_url, args.import_secret, tables)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        print(f'Import failed: HTTP {exc.code} {body}', file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f'Import failed: {exc.reason}', file=sys.stderr)
        return 1

    if not result.get('ok'):
        print(f'Import failed: {result}', file=sys.stderr)
        return 1

    print('Cloud import completed successfully.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
