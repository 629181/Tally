#!/usr/bin/env bash
set -euo pipefail
set -a
source /opt/tally-cloud-api/.env
set +a

echo "DB_HOST=$DB_HOST"
echo "DB_NAME=$DB_NAME"
echo "DB_USER=$DB_USER"

mysql -h "$DB_HOST" -P "${DB_PORT:-3306}" -u "$DB_USER" -p"$DB_PASSWORD" -D "$DB_NAME" <<'SQL'
SELECT DATABASE() AS active_db;
SELECT id, company_name, party_name, invoice_number, invoice_date, due_date, pending_amount, overdue_amount,
       followup_remarks, payment_remarks, next_followup_date, next_followup_time,
       followup_by, status, sync_key, source_type, last_synced_at, updated_at
FROM followups
WHERE company_name = 'Soraj Instruments & Control Enterprise ( 2024-25 )'
  AND invoice_number = '014/26-27'
ORDER BY updated_at DESC, id DESC;

SELECT company_name, party_name, invoice_number, invoice_date, due_date, pending_amount, overdue_amount, COUNT(*) AS c
FROM followups
WHERE company_name = 'Soraj Instruments & Control Enterprise ( 2024-25 )'
GROUP BY company_name, party_name, invoice_number, invoice_date, due_date, pending_amount, overdue_amount
HAVING COUNT(*) > 1
ORDER BY c DESC
LIMIT 20;
SQL
