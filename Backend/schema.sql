CREATE TABLE IF NOT EXISTS companies (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(255) NOT NULL UNIQUE,
    connection_string TEXT,
    custom_query LONGTEXT,
    settings_json LONGTEXT,
    last_sync_target VARCHAR(255) NOT NULL DEFAULT '',
    last_sync_base_url TEXT,
    last_sync_at TIMESTAMP NULL DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(255) NOT NULL,
    username VARCHAR(190) NOT NULL UNIQUE,
    phone_number VARCHAR(64) NOT NULL DEFAULT '',
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'user') NOT NULL DEFAULT 'user',
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    total_collection DECIMAL(18,2) NOT NULL DEFAULT 0,
    collection_goal DECIMAL(18,2) NOT NULL DEFAULT 0,
    assigned_parties LONGTEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS followups (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    company_name VARCHAR(255) NOT NULL,
    party_name VARCHAR(255) NOT NULL,
    sync_key VARCHAR(255) NOT NULL,
    followup_by VARCHAR(255) DEFAULT '',
    contact_person TEXT,
    mobile_no TEXT,
    address LONGTEXT,
    email VARCHAR(255) DEFAULT '',
    outstanding_type VARCHAR(64) DEFAULT 'Receivables',
    invoice_number VARCHAR(255) DEFAULT '',
    invoice_date VARCHAR(32) DEFAULT '',
    due_date VARCHAR(32) DEFAULT '',
    credit_period VARCHAR(128) DEFAULT '',
    salesperson VARCHAR(255) DEFAULT '',
    today_receipt DECIMAL(18,2) NOT NULL DEFAULT 0,
    pending_amount DECIMAL(18,2) NOT NULL DEFAULT 0,
    overdue_amount DECIMAL(18,2) NOT NULL DEFAULT 0,
    overdue_days INT NOT NULL DEFAULT 0,
    other_contacts LONGTEXT,
    payment_remarks LONGTEXT,
    followup_remarks LONGTEXT,
    next_followup_date VARCHAR(32) DEFAULT '',
    next_followup_time VARCHAR(32) DEFAULT '',
    status VARCHAR(64) DEFAULT 'Pending',
    source_type VARCHAR(32) NOT NULL DEFAULT 'manual',
    last_synced_at TIMESTAMP NULL DEFAULT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uk_followups_company_invoice (company_name(100), sync_key(100), invoice_number(100), invoice_date(20)),
    KEY idx_followups_company (company_name),
    KEY idx_followups_party (party_name),
    KEY idx_followups_status (status),
    KEY idx_followups_company_party (company_name, party_name),
    KEY idx_followups_company_type (company_name, outstanding_type)
);

CREATE TABLE IF NOT EXISTS followup_history (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    company_name VARCHAR(255) NOT NULL,
    party_name VARCHAR(255) NOT NULL,
    sync_key VARCHAR(255) DEFAULT '',
    followup_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    followup_by VARCHAR(255) DEFAULT '',
    contact_person TEXT,
    mobile_no TEXT,
    address LONGTEXT,
    email VARCHAR(255) DEFAULT '',
    outstanding_type VARCHAR(64) DEFAULT 'Receivables',
    invoice_number VARCHAR(255) DEFAULT '',
    invoice_date VARCHAR(32) DEFAULT '',
    due_date VARCHAR(32) DEFAULT '',
    credit_period VARCHAR(128) DEFAULT '',
    salesperson VARCHAR(255) DEFAULT '',
    today_receipt DECIMAL(18,2) NOT NULL DEFAULT 0,
    payment_remarks LONGTEXT,
    followup_remarks LONGTEXT,
    next_followup_date VARCHAR(32) DEFAULT '',
    next_followup_time VARCHAR(32) DEFAULT '',
    channel_used VARCHAR(64) DEFAULT 'Manual',
    status VARCHAR(64) DEFAULT 'Pending',
    KEY idx_history_company (company_name),
    KEY idx_history_party (party_name),
    KEY idx_history_followup_by (followup_by)
);

CREATE TABLE IF NOT EXISTS receipt_vouchers (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    company_name VARCHAR(255) NOT NULL,
    party_name VARCHAR(255) NOT NULL,
    voucher_type VARCHAR(128) NOT NULL,
    voucher_number VARCHAR(255) NOT NULL,
    voucher_date VARCHAR(32) NOT NULL,
    amount DECIMAL(18,2) NOT NULL DEFAULT 0,
    narration LONGTEXT,
    synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uk_receipt_vouchers_identity (company_name(100), voucher_type(60), voucher_number(100), party_name(100), voucher_date(20)),
    KEY idx_receipt_vouchers_company (company_name),
    KEY idx_receipt_vouchers_party (party_name),
    KEY idx_receipt_vouchers_date (voucher_date)
);

CREATE TABLE IF NOT EXISTS tasks (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    title VARCHAR(255) NOT NULL,
    description LONGTEXT,
    assigned_user VARCHAR(255) DEFAULT '',
    company_name VARCHAR(255) DEFAULT '',
    party_name VARCHAR(255) DEFAULT '',
    due_date VARCHAR(32) DEFAULT '',
    priority VARCHAR(32) DEFAULT 'Medium',
    status VARCHAR(32) DEFAULT 'Open',
    created_by VARCHAR(255) DEFAULT '',
    task_comment LONGTEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_tasks_assigned_user (assigned_user),
    KEY idx_tasks_status (status),
    KEY idx_tasks_priority (priority)
);

CREATE TABLE IF NOT EXISTS task_notifications (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    recipient_key VARCHAR(255) NOT NULL,
    task_id BIGINT NOT NULL,
    message LONGTEXT NOT NULL,
    is_read TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY idx_task_notifications_recipient (recipient_key),
    KEY idx_task_notifications_task (task_id)
);

CREATE TABLE IF NOT EXISTS admin_audit_log (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    actor_username VARCHAR(255) DEFAULT '',
    action VARCHAR(128) NOT NULL,
    entity_type VARCHAR(128) DEFAULT '',
    entity_key VARCHAR(255) DEFAULT '',
    details_json LONGTEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY idx_audit_actor (actor_username),
    KEY idx_audit_action (action)
);

CREATE TABLE IF NOT EXISTS mailing_accounts (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    display_name VARCHAR(255) NOT NULL UNIQUE,
    smtp_host VARCHAR(255) NOT NULL DEFAULT '',
    smtp_port INT NOT NULL DEFAULT 587,
    smtp_user VARCHAR(255) NOT NULL DEFAULT '',
    smtp_password TEXT NOT NULL,
    from_email VARCHAR(255) NOT NULL DEFAULT '',
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    default_cc TEXT,
    default_bcc TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_mailing_accounts (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    mailing_account_id BIGINT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uk_user_mailing_accounts (user_id, mailing_account_id)
);

CREATE TABLE IF NOT EXISTS app_state (
    `key` VARCHAR(190) PRIMARY KEY,
    `value` LONGTEXT
);
