import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

import bcrypt from 'bcryptjs';
import cors from 'cors';
import dotenv from 'dotenv';
import express from 'express';
import rateLimit from 'express-rate-limit';
import helmet from 'helmet';
import jwt from 'jsonwebtoken';
import mysql from 'mysql2/promise';

dotenv.config();

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const app = express();
const port = Number(process.env.PORT || 3000);
const jwtSecret = String(process.env.JWT_SECRET || 'change_me');
const importSecret = String(process.env.IMPORT_SECRET || '');
const corsOrigin = process.env.CORS_ORIGIN || '*';

const pool = mysql.createPool({
    host: process.env.DB_HOST,
    port: Number(process.env.DB_PORT || 3306),
    database: process.env.DB_NAME,
    user: process.env.DB_USER,
    password: process.env.DB_PASSWORD,
    waitForConnections: true,
    connectionLimit: 10,
    queueLimit: 0,
    decimalNumbers: true,
    supportBigNumbers: true,
});

app.use(helmet());
app.use(cors({ origin: corsOrigin === '*' ? true : corsOrigin, credentials: true }));
app.use(express.json({ limit: '25mb' }));
app.use(rateLimit({ windowMs: 60_000, max: 300 }));

function cleanText(value) {
    return String(value ?? '').trim();
}

function normalizeLookupText(value) {
    return cleanText(value)
        .replace(/\u00A0/g, ' ')
        .replace(/[^\p{L}\p{N}]+/gu, ' ')
        .replace(/\s+/g, ' ')
        .toLowerCase()
        .trim();
}

function normalizeUsername(value) {
    return cleanText(value).toLowerCase();
}

function normalizeRole(value) {
    return cleanText(value).toLowerCase() === 'admin' ? 'admin' : 'user';
}

function toBool(value, defaultValue = false) {
    if (value === undefined || value === null) {
        return defaultValue;
    }
    if (typeof value === 'boolean') {
        return value;
    }
    const text = String(value).trim().toLowerCase();
    if (['1', 'true', 'yes', 'y', 'on'].includes(text)) {
        return true;
    }
    if (['0', 'false', 'no', 'n', 'off'].includes(text)) {
        return false;
    }
    return defaultValue;
}

function toNumber(value, defaultValue = 0) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : defaultValue;
}

function parseJsonSafe(value, fallback) {
    if (!cleanText(value)) {
        return fallback;
    }
    try {
        return JSON.parse(value);
    } catch {
        return fallback;
    }
}

function buildToken(user) {
    return jwt.sign(
        {
            sub: Number(user.id),
            username: normalizeUsername(user.username),
            role: normalizeRole(user.role),
            name: cleanText(user.name),
        },
        jwtSecret,
        { expiresIn: '7d' },
    );
}

function hashLegacySha256(password) {
    return crypto.createHash('sha256').update(String(password || ''), 'utf8').digest('hex');
}

async function verifyPassword(password, storedHash) {
    const cleanHash = String(storedHash || '').trim();
    if (!cleanHash) {
        return { ok: false, upgradedHash: '' };
    }
    if (cleanHash.startsWith('$2')) {
        const ok = await bcrypt.compare(String(password || ''), cleanHash);
        return { ok, upgradedHash: '' };
    }
    const legacyOk = hashLegacySha256(password) === cleanHash;
    if (!legacyOk) {
        return { ok: false, upgradedHash: '' };
    }
    return { ok: true, upgradedHash: await bcrypt.hash(String(password || ''), 12) };
}

function getAuthUser(req) {
    const header = String(req.headers.authorization || '');
    if (!header.startsWith('Bearer ')) {
        return null;
    }
    const token = header.slice('Bearer '.length).trim();
    if (!token) {
        return null;
    }
    try {
        return jwt.verify(token, jwtSecret);
    } catch {
        return null;
    }
}

async function query(sql, params = []) {
    const [rows] = await pool.query(sql, params);
    return rows;
}

async function execute(sql, params = []) {
    const [result] = await pool.execute(sql, params);
    return result;
}

async function withTransaction(fn) {
    const connection = await pool.getConnection();
    try {
        await connection.beginTransaction();
        const result = await fn(connection);
        await connection.commit();
        return result;
    } catch (error) {
        await connection.rollback();
        throw error;
    } finally {
        connection.release();
    }
}

function requireAuth(req, res, next) {
    const authUser = getAuthUser(req);
    if (!authUser) {
        return res.status(401).json({ error: 'Authentication required.' });
    }
    req.authUser = authUser;
    return next();
}

function ensureImportSecret(req, res, next) {
    if (!importSecret) {
        return res.status(500).json({ error: 'IMPORT_SECRET is not configured.' });
    }
    const supplied = String(req.headers['x-import-secret'] || req.body.import_secret || '');
    if (supplied !== importSecret) {
        return res.status(403).json({ error: 'Invalid import secret.' });
    }
    return next();
}

function normalizeTaskPriority(value) {
    const priority = cleanText(value) || 'Medium';
    return ['Low', 'Medium', 'High', 'Critical'].includes(priority) ? priority : 'Medium';
}

function normalizeTaskStatus(value) {
    const status = cleanText(value) || 'Open';
    return ['Open', 'In Progress', 'Blocked', 'Done', 'Cancelled'].includes(status) ? status : 'Open';
}

function parseDateValue(value) {
    const text = cleanText(value);
    if (!text) {
        return null;
    }
    const formats = [
        /^(\d{4})-(\d{2})-(\d{2})$/,
        /^(\d{2})-(\d{2})-(\d{4})$/,
        /^(\d{2})\/(\d{2})\/(\d{4})$/,
        /^(\d{4})\/(\d{2})\/(\d{2})$/,
        /^(\d{2})\.(\d{2})\.(\d{4})$/,
    ];
    for (const format of formats) {
        const match = text.match(format);
        if (!match) {
            continue;
        }
        let year = 0;
        let month = 0;
        let day = 0;
        if (format === formats[0] || format === formats[3]) {
            year = Number(match[1]);
            month = Number(match[2]);
            day = Number(match[3]);
        } else {
            day = Number(match[1]);
            month = Number(match[2]);
            year = Number(match[3]);
        }
        const parsed = new Date(Date.UTC(year, month - 1, day));
        if (!Number.isNaN(parsed.getTime())) {
            return parsed;
        }
    }
    return null;
}

function canonicalDateText(value) {
    const parsed = parseDateValue(value);
    if (!parsed) {
        return cleanText(value);
    }
    const year = parsed.getUTCFullYear();
    const month = String(parsed.getUTCMonth() + 1).padStart(2, '0');
    const day = String(parsed.getUTCDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

function parseTimeValue(value) {
    const text = cleanText(value);
    if (!text) {
        return null;
    }
    const twelveHour = /^(0?[1-9]|1[0-2]):([0-5]\d)\s*([AP]M)$/i;
    const twentyFourHour = /^([01]?\d|2[0-3]):([0-5]\d)$/;
    if (twelveHour.test(text) || twentyFourHour.test(text)) {
        return text;
    }
    return null;
}

const ALLOWED_FOLLOWUP_STATUSES = new Set(['Pending', 'Done', 'Promise to Pay', 'No Response', 'Escalated']);
const ALLOWED_FOLLOWUP_CHANNELS = new Set(['Call', 'WhatsApp', 'Email']);

function validateRequiredFollowupFields(record) {
    const nextFollowupDate = cleanText(record?.next_followup_date);
    if (!nextFollowupDate) {
        throw new Error('Next follow-up date is required before saving.');
    }
    if (!parseDateValue(nextFollowupDate)) {
        throw new Error('Next follow-up date format is invalid.');
    }

    const nextFollowupTime = cleanText(record?.next_followup_time);
    if (!nextFollowupTime) {
        throw new Error('Next follow-up time is required before saving.');
    }
    if (!parseTimeValue(nextFollowupTime)) {
        throw new Error('Next follow-up time format is invalid.');
    }

    const status = cleanText(record?.status);
    if (!status) {
        throw new Error('Follow-up status is required before saving.');
    }
    if (!ALLOWED_FOLLOWUP_STATUSES.has(status)) {
        throw new Error('Follow-up status is invalid.');
    }

    const channelUsed = cleanText(record?.channel_used);
    if (!channelUsed) {
        throw new Error('Follow-up channel is required before saving.');
    }
    if (!ALLOWED_FOLLOWUP_CHANNELS.has(channelUsed)) {
        throw new Error('Follow-up channel is invalid.');
    }
}

function buildSyncKey(row, fallbackIndex = 0) {
    const partyName = cleanText(row?.party_name).toLowerCase();
    const invoiceNumber = cleanText(row?.invoice_number).toLowerCase();
    const invoiceDate = canonicalDateText(row?.invoice_date);
    const key = [partyName, invoiceNumber, invoiceDate].join('|').replace(/^\|+|\|+$/g, '');
    return key || `${partyName || 'row'}|${fallbackIndex}`;
}

function dedupeFollowupRows(rows) {
    const byIdentity = new Map();

    const rank = (row) => {
        const source = cleanText(row?.source_type).toLowerCase();
        if (source === 'manual') {
            return 2;
        }
        if (source === 'sync') {
            return 1;
        }
        return 0;
    };

    for (const row of rows || []) {
        const key = [
            cleanText(row?.company_name).toLowerCase(),
            cleanText(row?.party_name).toLowerCase(),
            cleanText(row?.invoice_number).toLowerCase(),
            canonicalDateText(row?.invoice_date),
            cleanText(row?.outstanding_type).toLowerCase(),
        ].join('|');

        const existing = byIdentity.get(key);
        if (!existing) {
            byIdentity.set(key, row);
            continue;
        }

        const currentRank = rank(row);
        const existingRank = rank(existing);
        if (currentRank > existingRank) {
            byIdentity.set(key, row);
            continue;
        }
        if (currentRank < existingRank) {
            continue;
        }

        const existingUpdated = Date.parse(cleanText(existing?.updated_at) || '1970-01-01T00:00:00Z') || 0;
        const rowUpdated = Date.parse(cleanText(row?.updated_at) || '1970-01-01T00:00:00Z') || 0;
        if (rowUpdated > existingUpdated) {
            byIdentity.set(key, row);
            continue;
        }

        if (Number(row?.id || 0) > Number(existing?.id || 0)) {
            byIdentity.set(key, row);
        }
    }

    return [...byIdentity.values()];
}

function shouldRollFollowupRemarks(nextFollowupDate) {
    const targetDate = parseDateValue(nextFollowupDate);
    if (!targetDate) {
        return false;
    }
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const target = new Date(targetDate.getUTCFullYear(), targetDate.getUTCMonth(), targetDate.getUTCDate());
    return target < today;
}

function prepareRemarkState(record) {
    const currentPreviousRemarks = cleanText(record?.payment_remarks);
    const currentFollowupRemarks = cleanText(record?.followup_remarks);
    if (shouldRollFollowupRemarks(record?.next_followup_date)) {
        return {
            currentPreviousRemarks,
            currentFollowupRemarks,
            nextPreviousRemarks: currentFollowupRemarks || currentPreviousRemarks,
            nextFollowupRemarks: '',
        };
    }
    return {
        currentPreviousRemarks,
        currentFollowupRemarks,
        nextPreviousRemarks: currentPreviousRemarks,
        nextFollowupRemarks: currentFollowupRemarks,
    };
}

function resolveEffectivePreviousRemarks(existingRow, record) {
    if (existingRow) {
        const currentPreviousRemarks = cleanText(existingRow?.payment_remarks);
        const currentFollowupRemarks = cleanText(existingRow?.followup_remarks);
        const targetDate = parseDateValue(existingRow?.next_followup_date);
        const now = new Date();
        const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
        const target = targetDate
            ? new Date(targetDate.getUTCFullYear(), targetDate.getUTCMonth(), targetDate.getUTCDate())
            : null;
        if (currentFollowupRemarks && target && target <= today) {
            return currentFollowupRemarks || currentPreviousRemarks;
        }
        return currentPreviousRemarks;
    }
    return cleanText(record?.payment_remarks);
}

function isFollowupDateToday(value) {
    const parsed = parseDateValue(value);
    if (!parsed) {
        return false;
    }
    const now = new Date();
    return parsed.getUTCFullYear() === now.getFullYear()
        && parsed.getUTCMonth() === now.getMonth()
        && parsed.getUTCDate() === now.getDate();
}

function matchesDueFilter(row) {
    const effectiveOverdueDays = resolveEffectiveOverdueDays(row?.due_date, row?.overdue_days);
    if (effectiveOverdueDays > 0) {
        return true;
    }

    const dueDate = parseDateValue(row?.due_date);
    if (dueDate) {
        const now = new Date();
        const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
        if (dueDate.getTime() < todayUtc) {
            return true;
        }
    }

    const nextFollowupDate = parseDateValue(row?.next_followup_date);
    if (nextFollowupDate) {
        const now = new Date();
        const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
        if (nextFollowupDate.getTime() <= todayUtc) {
            return true;
        }
    }

    return false;
}

async function rollDueFollowupRemarks() {
    const rows = await query(
        `SELECT id, payment_remarks, followup_remarks, next_followup_date
         FROM followups
         WHERE TRIM(COALESCE(followup_remarks, '')) <> ''
           AND TRIM(COALESCE(next_followup_date, '')) <> ''`,
    );
    for (const row of rows) {
        if (!shouldRollFollowupRemarks(row.next_followup_date)) {
            continue;
        }
        const state = prepareRemarkState(row);
        await execute(
            'UPDATE followups SET payment_remarks = ?, followup_remarks = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            [state.nextPreviousRemarks, state.nextFollowupRemarks, Number(row.id)],
        );
    }
}

function resolveEffectiveOverdueDays(dueDateValue, overdueDays) {
    const explicit = Math.max(parseInt(overdueDays || 0, 10) || 0, 0);
    const parsed = parseDateValue(dueDateValue);
    if (!parsed) {
        return explicit;
    }
    const now = new Date();
    const utcToday = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    const diffDays = Math.max(Math.floor((utcToday - parsed.getTime()) / 86400000), 0);
    return Math.max(explicit, diffDays);
}

function resolveEffectiveOverdueAmount(pendingAmount, overdueDays, dueDateValue) {
    const days = resolveEffectiveOverdueDays(dueDateValue, overdueDays);
    const pending = Math.max(toNumber(pendingAmount, 0), 0);
    return days > 1 && pending > 0 ? pending : 0;
}

function appendPartyScopeFiltersSql(baseSql, params, assignedParties = [], assignedPartyScopes = []) {
    let sql = baseSql;
    if (Array.isArray(assignedPartyScopes) && assignedPartyScopes.length) {
        const clauses = [];
        assignedPartyScopes.forEach((item) => {
            const company = cleanText(item?.[0]);
            const party = cleanText(item?.[1]);
            if (!party) {
                return;
            }
            if (company) {
                clauses.push('(TRIM(LOWER(company_name)) = TRIM(LOWER(?)) AND TRIM(LOWER(party_name)) = TRIM(LOWER(?)))');
                params.push(company, party);
            } else {
                clauses.push('(TRIM(LOWER(party_name)) = TRIM(LOWER(?)))');
                params.push(party);
            }
        });
        if (clauses.length) {
            sql += ` AND (${clauses.join(' OR ')})`;
        }
        return sql;
    }
    if (Array.isArray(assignedParties) && assignedParties.length) {
        const placeholders = assignedParties.map(() => '?').join(', ');
        sql += ` AND TRIM(LOWER(party_name)) IN (${placeholders})`;
        assignedParties.forEach((item) => params.push(cleanText(item).toLowerCase()));
    }
    return sql;
}

function mapCompany(row) {
    return { ...row, settings: parseJsonSafe(row.settings_json, {}) };
}

async function getUserById(userId) {
    const rows = await query(
        'SELECT id, name, username, phone_number, role, is_active, total_collection, collection_goal, assigned_parties, created_at, last_login_at FROM users WHERE id = ? LIMIT 1',
        [Number(userId)],
    );
    return rows[0] || null;
}

async function ensureSchemaCompatibility() {
    const rows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'users'
           AND column_name = 'phone_number'`,
    );
    const exists = Number(rows?.[0]?.col_count || 0) > 0;
    if (!exists) {
        await execute("ALTER TABLE users ADD COLUMN phone_number VARCHAR(64) NOT NULL DEFAULT '' AFTER username");
    }
    const sourceTypeRows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'followups'
           AND column_name = 'source_type'`,
    );
    if (Number(sourceTypeRows?.[0]?.col_count || 0) <= 0) {
        await execute("ALTER TABLE followups ADD COLUMN source_type VARCHAR(32) NOT NULL DEFAULT 'manual' AFTER status");
    }

    const lastSyncedAtRows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'followups'
           AND column_name = 'last_synced_at'`,
    );
    if (Number(lastSyncedAtRows?.[0]?.col_count || 0) <= 0) {
        await execute('ALTER TABLE followups ADD COLUMN last_synced_at TIMESTAMP NULL DEFAULT NULL AFTER source_type');
    }

    const syncBatchRows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'followups'
           AND column_name = 'sync_batch_id'`,
    );
    if (Number(syncBatchRows?.[0]?.col_count || 0) <= 0) {
        await execute("ALTER TABLE followups ADD COLUMN sync_batch_id VARCHAR(64) NOT NULL DEFAULT '' AFTER last_synced_at");
    }
    const companySyncTargetRows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'companies'
           AND column_name = 'last_sync_target'`,
    );
    if (Number(companySyncTargetRows?.[0]?.col_count || 0) <= 0) {
        await execute("ALTER TABLE companies ADD COLUMN last_sync_target VARCHAR(255) NOT NULL DEFAULT '' AFTER settings_json");
    }

    const companySyncUrlRows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'companies'
           AND column_name = 'last_sync_base_url'`,
    );
    if (Number(companySyncUrlRows?.[0]?.col_count || 0) <= 0) {
        await execute('ALTER TABLE companies ADD COLUMN last_sync_base_url TEXT NULL AFTER last_sync_target');
    }

    const companySyncAtRows = await query(
        `SELECT COUNT(*) AS col_count
         FROM information_schema.columns
         WHERE table_schema = DATABASE()
           AND table_name = 'companies'
           AND column_name = 'last_sync_at'`,
    );
    if (Number(companySyncAtRows?.[0]?.col_count || 0) <= 0) {
        await execute('ALTER TABLE companies ADD COLUMN last_sync_at TIMESTAMP NULL DEFAULT NULL AFTER last_sync_base_url');
    }
    await execute("UPDATE followups SET source_type = 'sync' WHERE source_type IS NULL OR TRIM(source_type) = ''");
    await execute(
        "UPDATE followups SET source_type = 'sync' WHERE source_type = 'manual' AND TRIM(COALESCE(followup_by, '')) = '' AND TRIM(COALESCE(followup_remarks, '')) = '' AND TRIM(COALESCE(next_followup_date, '')) = ''",
    );
    await execute(`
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
        )
    `);
}

async function logAdminEvent(actorUsername, action, entityType = '', entityKey = '', details = {}) {
    await execute(
        'INSERT INTO admin_audit_log (actor_username, action, entity_type, entity_key, details_json) VALUES (?, ?, ?, ?, ?)',
        [normalizeUsername(actorUsername), cleanText(action), cleanText(entityType), cleanText(entityKey), JSON.stringify(details || {})],
    );
}

async function syncUserTotalCollection(connection, followupBy) {
    const cleanName = cleanText(followupBy);
    if (!cleanName) {
        return;
    }
    const [rows] = await connection.query(
        'SELECT COALESCE(SUM(today_receipt), 0) AS total_collection FROM followup_history WHERE LOWER(followup_by) = LOWER(?)',
        [cleanName],
    );
    const total = toNumber(rows[0]?.total_collection, 0);
    await connection.execute(
        'UPDATE users SET total_collection = ? WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?)',
        [total, cleanName, cleanName],
    );
}

/**
 * Compute the total amount collected from receipt_vouchers for the given user.
 * assignedPartiesRaw is the JSON string from users.assigned_parties.
 * If empty / null the user sees all receipts (admin / unscoped user).
 * Returns { total, today } where today is today's receipts.
 */
async function calculateUserReceiptTotal(assignedPartiesRaw) {
    let entries = [];
    try { entries = JSON.parse(assignedPartiesRaw || '[]') || []; } catch { entries = []; }
    if (!Array.isArray(entries)) entries = [];

    // Build party scope pairs [[company, party], ...] matching appendPartyScopeFiltersSql
    const scopes = [];
    for (const item of entries) {
        if (!item) continue;
        const partyName = typeof item === 'string' ? cleanText(item) : cleanText(item.party_name || '');
        if (!partyName) continue;
        const companyName = typeof item === 'object' ? cleanText(item.company_name || '') : '';
        scopes.push([companyName, partyName]);
    }

    // If the user has an assigned list but none resolved to valid scopes, return zero.
    if (entries.length > 0 && scopes.length === 0) {
        return { total: 0, today: 0 };
    }

    let sql = 'SELECT COALESCE(SUM(amount), 0) AS total, COALESCE(SUM(CASE WHEN voucher_date = CURDATE() THEN amount ELSE 0 END), 0) AS today FROM receipt_vouchers WHERE 1=1';
    const params = [];
    sql = appendPartyScopeFiltersSql(sql, params, [], scopes);
    const rows = await query(sql, params);
    return { total: toNumber(rows[0]?.total, 0), today: toNumber(rows[0]?.today, 0) };
}

function resolveAssignedUserName(companyName, partyName, exactLookup, partyLookup) {
    const company = normalizeLookupText(companyName);
    const party = normalizeLookupText(partyName);
    const fullKey = `${company}||${party}`;
    if (fullKey !== '||' && exactLookup.has(fullKey)) {
        return exactLookup.get(fullKey) || '';
    }
    if (party && partyLookup.has(party)) {
        return partyLookup.get(party) || '';
    }
    return '';
}

async function buildAssignedUserLookup() {
    const rows = await query('SELECT name, username, assigned_parties FROM users WHERE is_active = 1');
    const exactLookup = new Map();
    const partyLookup = new Map();

    for (const row of rows) {
        const displayName = cleanText(row.name) || cleanText(row.username);
        if (!displayName) {
            continue;
        }
        const entries = parseJsonSafe(row.assigned_parties, []);
        if (!Array.isArray(entries)) {
            continue;
        }
        for (const item of entries) {
            if (!item) {
                continue;
            }
            const partyName = typeof item === 'string' ? cleanText(item) : cleanText(item.party_name || '');
            if (!partyName) {
                continue;
            }
            const companyName = typeof item === 'object' ? cleanText(item.company_name || '') : '';
            const partyKey = normalizeLookupText(partyName);
            const fullKey = `${normalizeLookupText(companyName)}||${partyKey}`;
            if (!exactLookup.has(fullKey)) {
                exactLookup.set(fullKey, displayName);
            }
            if (!partyLookup.has(partyKey)) {
                partyLookup.set(partyKey, displayName);
            }
        }
    }

    return { exactLookup, partyLookup };
}

async function resolveFollowupFilterTargets(identity) {
    const raw = cleanText(identity);
    if (!raw) {
        return new Set();
    }
    const normalized = normalizeLookupText(raw);
    const targets = new Set([normalized]);
    const rows = await query(
        'SELECT name, username FROM users WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?) LIMIT 1',
        [raw, raw],
    );
    const row = rows[0] || null;
    if (row) {
        targets.add(normalizeLookupText(row.name));
        targets.add(normalizeLookupText(row.username));
    }
    return targets;
}

async function resolveUserTargets(connection, identity) {
    const clean = cleanText(identity);
    if (!clean) {
        return [];
    }
    const targets = new Set([clean.toLowerCase()]);
    const [rows] = await connection.query(
        'SELECT name, username FROM users WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?) LIMIT 1',
        [clean, clean],
    );
    const row = rows[0];
    if (row) {
        [row.name, row.username].forEach((value) => {
            const text = cleanText(value).toLowerCase();
            if (text) {
                targets.add(text);
            }
        });
    }
    return [...targets];
}

async function pushTaskNotification(connection, recipient, message, taskId) {
    const cleanMessage = cleanText(message);
    if (!cleanMessage) {
        return;
    }
    const targets = await resolveUserTargets(connection, recipient);
    for (const target of targets) {
        await connection.execute(
            'INSERT INTO task_notifications (recipient_key, task_id, message) VALUES (?, ?, ?)',
            [target, Number(taskId), cleanMessage],
        );
    }
}

const methods = {
    async initialize() {
        return { ok: true };
    },
    async set_user_dashboard_state(payload) {
        const userId = Number(payload.user_id || 0);
        if (userId <= 0) {
            return { ok: true };
        }
        const key = `user_dashboard_state:${userId}`;
        const value = JSON.stringify({
            company_name: cleanText(payload.company_name) || 'All Companies',
            outstanding_type: cleanText(payload.outstanding_type) || 'Receivables',
            today_only: toBool(payload.today_only, false),
            due_only: toBool(payload.due_only, false),
            search_text: cleanText(payload.search_text),
        });
        await execute(
            'INSERT INTO app_state (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)',
            [key, value],
        );
        return { ok: true };
    },
    async get_companies() {
        const rows = await query('SELECT * FROM companies ORDER BY name');
        return rows.map(mapCompany);
    },
    async get_company(payload) {
        const rows = await query('SELECT * FROM companies WHERE name = ? LIMIT 1', [cleanText(payload.name)]);
        return rows[0] ? mapCompany(rows[0]) : null;
    },
    async save_company(payload) {
        const item = payload.company || payload.payload || payload;
        const companyName = cleanText(item.name);
        const existingRows = await query('SELECT * FROM companies WHERE name = ? LIMIT 1', [companyName]);
        const existing = existingRows[0] || {};
        const settingsJson = item.settings_json ?? JSON.stringify(item.settings || {});
        const lastSyncTarget = item.last_sync_target ?? existing.last_sync_target ?? '';
        const lastSyncBaseUrl = item.last_sync_base_url ?? existing.last_sync_base_url ?? '';
        const lastSyncAt = item.last_sync_at ?? existing.last_sync_at ?? null;
        await execute(
            `INSERT INTO companies (
            name,
            connection_string,
            custom_query,
            settings_json,
            last_sync_target,
            last_sync_base_url,
            last_sync_at
       )
       VALUES (?, ?, ?, ?, ?, ?, ?)
       ON DUPLICATE KEY UPDATE
         connection_string = VALUES(connection_string),
         custom_query = VALUES(custom_query),
         settings_json = VALUES(settings_json),
         last_sync_target = VALUES(last_sync_target),
         last_sync_base_url = VALUES(last_sync_base_url),
         last_sync_at = VALUES(last_sync_at)`,
            [companyName, cleanText(item.connection_string), item.custom_query || '', settingsJson, lastSyncTarget, lastSyncBaseUrl, lastSyncAt],
        );
        return { ok: true };
    },
    async delete_company(payload) {
        const name = cleanText(payload.name);
        await withTransaction(async (connection) => {
            await connection.execute('DELETE FROM followup_history WHERE company_name = ?', [name]);
            await connection.execute('DELETE FROM followups WHERE company_name = ?', [name]);
            await connection.execute('DELETE FROM companies WHERE name = ?', [name]);
        });
        return { ok: true };
    },
    async sync_party_data(payload) {
        const companyName = cleanText(payload.company_name);
        const rows = Array.isArray(payload.rows) ? payload.rows : [];
        const validRows = rows.filter((row) => cleanText(row?.party_name));
        const syncBatchId = `${Date.now()}`;

        // Fields whose values should be preserved from the existing DB row when the
        // incoming Tally value is blank — mirrors the SQLite DatabaseManager.sync_party_data
        // preserve_fields logic exactly.
        const PRESERVE_FIELDS = [
            'mobile_no', 'address', 'email', 'outstanding_type',
            'invoice_number', 'invoice_date', 'due_date', 'credit_period', 'salesperson',
        ];
        const STICKY_FIELDS = [
            'followup_by', 'payment_remarks', 'followup_remarks',
            'next_followup_date', 'next_followup_time', 'status',
        ];
        const IDENTITY_FIELDS = ['party_name', 'invoice_number', 'invoice_date'];

        await withTransaction(async (connection) => {
            const identityFull = (item) => [
                cleanText(item?.party_name).toLowerCase(),
                cleanText(item?.invoice_number).toLowerCase(),
                canonicalDateText(item?.invoice_date),
            ].join('|').replace(/^\|+|\|+$/g, '');
            const identityRelaxed = (item) => [
                cleanText(item?.party_name).toLowerCase(),
                cleanText(item?.invoice_number).toLowerCase(),
            ].join('|').replace(/^\|+|\|+$/g, '');

            const liveIdentityFull = new Set();
            const liveIdentityRelaxed = new Set();
            const liveParties = new Set();
            for (const row of validRows) {
                const fullKey = identityFull(row);
                if (fullKey) {
                    liveIdentityFull.add(fullKey);
                }
                const relaxedKey = identityRelaxed(row);
                if (relaxedKey) {
                    liveIdentityRelaxed.add(relaxedKey);
                }
                const partyKey = cleanText(row?.party_name).toLowerCase();
                if (partyKey) {
                    liveParties.add(partyKey);
                }
            }

            // Snapshot existing follow-up data before the DELETE so we can restore it
            // for rows that still exist after re-sync (same sync_key).
            const [existingRows] = await connection.query(
                `SELECT sync_key, source_type, ${[...new Set([...IDENTITY_FIELDS, ...PRESERVE_FIELDS, ...STICKY_FIELDS])].join(', ')} FROM followups WHERE company_name = ?`,
                [companyName],
            );
            const existingByKey = {};
            const existingByIdentityFull = {};
            const existingByIdentityRelaxed = {};
            for (const existingRow of existingRows) {
                const storedKey = cleanText(existingRow.sync_key);
                if (storedKey) {
                    existingByKey[storedKey] = existingRow;
                }
                // Also index by stable computed key so legacy sync_key formats still map.
                const stableKey = buildSyncKey(existingRow, 0);
                if (stableKey) {
                    existingByKey[stableKey] = existingRow;
                }
                const fullKey = identityFull(existingRow);
                if (fullKey) {
                    if (!existingByIdentityFull[fullKey]) {
                        existingByIdentityFull[fullKey] = [];
                    }
                    existingByIdentityFull[fullKey].push(existingRow);
                }
                const relaxedKey = identityRelaxed(existingRow);
                if (relaxedKey) {
                    if (!existingByIdentityRelaxed[relaxedKey]) {
                        existingByIdentityRelaxed[relaxedKey] = [];
                    }
                    existingByIdentityRelaxed[relaxedKey].push(existingRow);
                }
            }

            await connection.execute("DELETE FROM followups WHERE company_name = ? AND (source_type IS NULL OR source_type <> 'manual')", [companyName]);

            const usedKeys = {};

            for (let index = 0; index < validRows.length; index += 1) {
                const row = validRows[index] || {};
                const baseKey = buildSyncKey(row, index);
                const duplicateCount = Number(usedKeys[baseKey] || 0);
                usedKeys[baseKey] = duplicateCount + 1;
                const syncKey = duplicateCount ? `${baseKey}|dup-${duplicateCount}` : baseKey;
                const fullKey = identityFull(row);
                const relaxedKey = identityRelaxed(row);

                // Restore preserved field: use incoming value if non-empty, otherwise fall
                // back to the value from the previous row with the same sync_key.
                let prev = existingByKey[syncKey] || existingByKey[baseKey] || null;
                if (!prev && fullKey && Array.isArray(existingByIdentityFull[fullKey]) && existingByIdentityFull[fullKey].length) {
                    prev = existingByIdentityFull[fullKey].shift();
                }
                if (!prev && relaxedKey && Array.isArray(existingByIdentityRelaxed[relaxedKey]) && existingByIdentityRelaxed[relaxedKey].length) {
                    prev = existingByIdentityRelaxed[relaxedKey].shift();
                }
                prev = prev || {};
                const p = (incoming, field) => cleanText(incoming) || cleanText(prev[field] || '');
                const sticky = (incoming, field) => cleanText(prev[field]) || cleanText(incoming);

                await connection.execute(
                    `INSERT INTO followups (
             company_name, party_name, sync_key, followup_by, contact_person, mobile_no, address, email,
             outstanding_type, invoice_number, invoice_date, due_date, credit_period, salesperson,
             today_receipt, pending_amount, overdue_amount, overdue_days, other_contacts, payment_remarks,
                         followup_remarks, next_followup_date, next_followup_time, status, source_type, last_synced_at, sync_batch_id
                     ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
                     ON DUPLICATE KEY UPDATE
                         party_name = VALUES(party_name),
                         followup_by = VALUES(followup_by),
                         contact_person = VALUES(contact_person),
                         mobile_no = VALUES(mobile_no),
                         address = VALUES(address),
                         email = VALUES(email),
                         outstanding_type = VALUES(outstanding_type),
                         invoice_number = VALUES(invoice_number),
                         invoice_date = VALUES(invoice_date),
                         due_date = VALUES(due_date),
                         credit_period = VALUES(credit_period),
                         salesperson = VALUES(salesperson),
                         today_receipt = VALUES(today_receipt),
                         pending_amount = VALUES(pending_amount),
                         overdue_amount = VALUES(overdue_amount),
                         overdue_days = VALUES(overdue_days),
                         other_contacts = VALUES(other_contacts),
                         payment_remarks = VALUES(payment_remarks),
                         followup_remarks = VALUES(followup_remarks),
                         next_followup_date = VALUES(next_followup_date),
                         next_followup_time = VALUES(next_followup_time),
                         status = VALUES(status),
                         source_type = IF(source_type = 'manual', 'manual', VALUES(source_type)),
                         last_synced_at = CURRENT_TIMESTAMP,
                         sync_batch_id = VALUES(sync_batch_id),
                         updated_at = CURRENT_TIMESTAMP`,
                    [
                        companyName,
                        cleanText(row.party_name),
                        syncKey,
                        sticky(row.followup_by, 'followup_by'),
                        cleanText(row.contact_person),
                        p(row.mobile_no, 'mobile_no'),
                        p(row.address, 'address'),
                        p(row.email, 'email'),
                        p(row.outstanding_type, 'outstanding_type') || 'Receivables',
                        p(row.invoice_number, 'invoice_number'),
                        canonicalDateText(p(row.invoice_date, 'invoice_date')),
                        canonicalDateText(p(row.due_date, 'due_date')),
                        p(row.credit_period, 'credit_period'),
                        p(row.salesperson, 'salesperson'),
                        toNumber(row.today_receipt, 0),
                        toNumber(row.pending_amount, 0),
                        toNumber(row.overdue_amount, 0),
                        parseInt(row.overdue_days || 0, 10) || 0,
                        cleanText(row.other_contacts),
                        sticky(row.payment_remarks, 'payment_remarks'),
                        sticky(row.followup_remarks, 'followup_remarks'),
                        sticky(row.next_followup_date, 'next_followup_date'),
                        sticky(row.next_followup_time, 'next_followup_time'),
                        sticky(row.status, 'status') || 'Pending',
                        'sync',
                        syncBatchId,
                    ],
                );
            }

            const [manualRows] = await connection.query(
                `SELECT id, party_name, invoice_number, invoice_date, pending_amount, overdue_amount
                 FROM followups
                 WHERE company_name = ?
                   AND source_type = 'manual'
                   AND (pending_amount > 0 OR overdue_amount > 0)`,
                [companyName],
            );

            for (const manualRow of manualRows) {
                const manualFull = identityFull(manualRow);
                const manualRelaxed = identityRelaxed(manualRow);
                const manualParty = cleanText(manualRow.party_name).toLowerCase();
                const hasInvoiceIdentity = !!(cleanText(manualRow.invoice_number) || canonicalDateText(manualRow.invoice_date));

                let keepRow = false;
                if (manualFull && liveIdentityFull.has(manualFull)) {
                    keepRow = true;
                } else if (manualRelaxed && liveIdentityRelaxed.has(manualRelaxed)) {
                    keepRow = true;
                } else if (!hasInvoiceIdentity && manualParty && liveParties.has(manualParty)) {
                    keepRow = true;
                }

                if (keepRow) {
                    continue;
                }

                await connection.execute(
                    `UPDATE followups
                     SET pending_amount = 0,
                         overdue_amount = 0,
                         overdue_days = 0,
                         payment_remarks = CONCAT_WS(' | ', NULLIF(TRIM(COALESCE(payment_remarks, '')), ''), 'Auto-closed: not present in latest Tally sync'),
                         updated_at = CURRENT_TIMESTAMP
                     WHERE id = ?`,
                    [Number(manualRow.id)],
                );
            }
        });
        return validRows.length;
    },
    async get_dashboard_rows(payload) {
        await rollDueFollowupRemarks();
        let sql = 'SELECT * FROM followups WHERE 1=1';
        const params = [];
        const companyName = cleanText(payload.company_name);
        const todayOnly = toBool(payload.today_only, false);
        const dueOnly = toBool(payload.due_only, false);
        const searchText = cleanText(payload.search_text).toLowerCase();
        const outstandingType = cleanText(payload.outstanding_type);
        const assignedParties = Array.isArray(payload.assigned_parties) ? payload.assigned_parties : [];
        const assignedPartyScopes = Array.isArray(payload.assigned_party_scopes) ? payload.assigned_party_scopes : [];

        sql += " AND TRIM(COALESCE(sync_batch_id, '')) <> ''";
        sql += ` AND sync_batch_id = (
            SELECT MAX(f2.sync_batch_id)
            FROM followups f2
            WHERE TRIM(LOWER(f2.company_name)) = TRIM(LOWER(followups.company_name))
              AND TRIM(COALESCE(f2.sync_batch_id, '')) <> ''
        )`;

        if (companyName && companyName !== 'All Companies') {
            sql += ' AND TRIM(LOWER(company_name)) = TRIM(LOWER(?))';
            params.push(companyName);
        }
        sql += ' AND (pending_amount > 0 OR overdue_amount > 0)';
        if (outstandingType && outstandingType !== 'All Outstandings') {
            sql += ' AND outstanding_type = ?';
            params.push(outstandingType);
        }
        if (searchText) {
            const term = `%${searchText}%`;
            sql += ' AND (LOWER(company_name) LIKE ? OR LOWER(party_name) LIKE ? OR LOWER(invoice_number) LIKE ? OR LOWER(invoice_date) LIKE ? OR LOWER(due_date) LIKE ? OR LOWER(contact_person) LIKE ? OR LOWER(mobile_no) LIKE ? OR LOWER(address) LIKE ? OR LOWER(email) LIKE ?)';
            params.push(term, term, term, term, term, term, term, term, term);
        }
        if (assignedPartyScopes.length) {
            const clauses = [];
            assignedPartyScopes.forEach((item) => {
                const company = cleanText(item[0]);
                const party = cleanText(item[1]);
                if (!party) {
                    return;
                }
                if (company) {
                    clauses.push('(TRIM(LOWER(company_name)) = TRIM(LOWER(?)) AND TRIM(LOWER(party_name)) = TRIM(LOWER(?)))');
                    params.push(company, party);
                } else {
                    clauses.push('(TRIM(LOWER(party_name)) = TRIM(LOWER(?)))');
                    params.push(party);
                }
            });
            if (clauses.length) {
                sql += ` AND (${clauses.join(' OR ')})`;
            }
        } else if (assignedParties.length) {
            const placeholders = assignedParties.map(() => '?').join(', ');
            sql += ` AND TRIM(LOWER(party_name)) IN (${placeholders})`;
            assignedParties.forEach((item) => params.push(cleanText(item).toLowerCase()));
        }
        sql += ' ORDER BY pending_amount DESC, overdue_amount DESC, party_name';
        const rows = dedupeFollowupRows(await query(sql, params));
        const payloadRows = [];
        for (const row of rows) {
            if (todayOnly && !isFollowupDateToday(row.next_followup_date)) {
                continue;
            }
            if (dueOnly && !matchesDueFilter(row)) {
                continue;
            }
            payloadRows.push({
                ...row,
                overdue_days: resolveEffectiveOverdueDays(row.due_date, row.overdue_days),
                overdue_amount: resolveEffectiveOverdueAmount(row.pending_amount, row.overdue_days, row.due_date),
                remarks: cleanText(row.followup_remarks) || cleanText(row.payment_remarks),
            });
        }
        return payloadRows;
    },
    async get_summary(payload) {
        const rows = await methods.get_dashboard_rows(payload);
        const parties = new Set();
        let pending = 0;
        let overdue = 0;
        let todayFollowups = 0;
        rows.forEach((row) => {
            const party = cleanText(row.party_name).toLowerCase();
            if (party) {
                parties.add(party);
            }
            pending += toNumber(row.pending_amount, 0);
            overdue += toNumber(row.overdue_amount, 0);
            if (isFollowupDateToday(row.next_followup_date)) {
                todayFollowups += 1;
            }
        });
        return { parties: parties.size, total_rows: rows.length, pending, overdue, today_followups: todayFollowups };
    },
    async authenticate_user(payload) {
        const username = normalizeUsername(payload.username);
        const password = String(payload.password || '');
        if (!username || !password) {
            return null;
        }
        const rows = await query('SELECT * FROM users WHERE LOWER(username) = LOWER(?) AND is_active = 1 LIMIT 1', [username]);
        const user = rows[0];
        if (!user) {
            return null;
        }
        const verification = await verifyPassword(password, user.password_hash);
        if (!verification.ok) {
            return null;
        }
        if (verification.upgradedHash) {
            await execute('UPDATE users SET password_hash = ? WHERE id = ?', [verification.upgradedHash, Number(user.id)]);
        }
        await execute('UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?', [Number(user.id)]);
        const safeUser = await getUserById(user.id);
        return { token: buildToken(safeUser), user: safeUser };
    },
    async authenticate_admin(payload) {
        const result = await methods.authenticate_user(payload);
        if (!result || normalizeRole(result.user.role) !== 'admin') {
            return null;
        }
        return result;
    },
    async get_admin_users(payload) {
        let sql = 'SELECT id, name, username, phone_number, role, is_active, total_collection, collection_goal, assigned_parties, created_at, last_login_at FROM users WHERE 1=1';
        const params = [];
        const searchText = cleanText(payload.search_text).toLowerCase();
        if (searchText) {
            const term = `%${searchText}%`;
            sql += " AND (LOWER(name) LIKE ? OR LOWER(username) LIKE ? OR LOWER(COALESCE(phone_number, '')) LIKE ?)";
            params.push(term, term, term);
        }
        sql += ' ORDER BY role DESC, name, username';
        const rows = await query(sql, params);
        // Enrich each user with a live total_collection summed from receipt_vouchers
        // so the admin monitor always reflects actual collected payments.
        const enriched = await Promise.all(rows.map(async (row) => {
            const { total: totalCollection } = await calculateUserReceiptTotal(row.assigned_parties);
            if (row.id) {
                await execute('UPDATE users SET total_collection = ? WHERE id = ?', [totalCollection, Number(row.id)]);
            }
            return { ...row, total_collection: totalCollection };
        }));
        return enriched;
    },
    async get_followup_history(payload) {
        const rows = await query(
            'SELECT * FROM followup_history WHERE company_name = ? AND party_name = ? ORDER BY id DESC',
            [cleanText(payload.company_name), cleanText(payload.party_name)],
        );
        const syncKey = cleanText(payload.sync_key);
        const invoiceNumber = cleanText(payload.invoice_number).toLowerCase();
        const invoiceDate = canonicalDateText(payload.invoice_date);

        if (invoiceNumber || invoiceDate) {
            const invoiceRows = rows.filter((row) => {
                const rowInvoiceNumber = cleanText(row.invoice_number).toLowerCase();
                const rowInvoiceDate = canonicalDateText(row.invoice_date);
                if (invoiceNumber && rowInvoiceNumber !== invoiceNumber) {
                    return false;
                }
                if (invoiceDate && rowInvoiceDate !== invoiceDate) {
                    return false;
                }
                return true;
            });
            if (invoiceRows.length) {
                return invoiceRows;
            }
        }

        if (syncKey) {
            const syncRows = rows.filter((row) => cleanText(row.sync_key) === syncKey);
            if (syncRows.length) {
                return syncRows;
            }
        }

        return rows;
    },
    async save_followup(payload) {
        const companyName = cleanText(payload.company_name);
        const record = payload.record || payload.payload || payload;
        validateRequiredFollowupFields(record);
        const normalizedInvoiceDate = canonicalDateText(record.invoice_date);
        const normalizedDueDate = canonicalDateText(record.due_date);
        const syncKey = cleanText(record.sync_key) || buildSyncKey(record, 0);
        const targetId = Number(record.id || 0);
        await withTransaction(async (connection) => {
            if (!targetId) {
                await connection.execute(
                    "INSERT INTO followups (company_name, party_name, sync_key, invoice_number, invoice_date, source_type) VALUES (?, ?, ?, ?, ?, 'manual') ON DUPLICATE KEY UPDATE party_name = VALUES(party_name), invoice_number = VALUES(invoice_number), invoice_date = VALUES(invoice_date), source_type = 'manual'",
                    [companyName, cleanText(record.party_name), syncKey, cleanText(record.invoice_number), normalizedInvoiceDate],
                );
            }
            let existingRow = null;
            if (targetId) {
                const [rows] = await connection.query(
                    'SELECT payment_remarks, followup_remarks, next_followup_date FROM followups WHERE id = ? LIMIT 1',
                    [targetId],
                );
                existingRow = rows[0] || null;
            } else {
                const [rows] = await connection.query(
                    `SELECT payment_remarks, followup_remarks, next_followup_date
                     FROM followups
                     WHERE company_name = ? AND sync_key = ? AND invoice_number = ? AND invoice_date = ?
                     ORDER BY id DESC
                     LIMIT 1`,
                    [companyName, syncKey, cleanText(record.invoice_number), normalizedInvoiceDate],
                );
                existingRow = rows[0] || null;
            }
            const remarkState = {
                nextPreviousRemarks: resolveEffectivePreviousRemarks(existingRow, record),
                nextFollowupRemarks: cleanText(record.followup_remarks),
            };
            const baseParams = [
                cleanText(record.followup_by),
                cleanText(record.contact_person),
                cleanText(record.mobile_no),
                cleanText(record.address),
                cleanText(record.email),
                cleanText(record.outstanding_type) || 'Receivables',
                cleanText(record.invoice_number),
                normalizedInvoiceDate,
                normalizedDueDate,
                cleanText(record.credit_period),
                cleanText(record.salesperson),
                toNumber(record.today_receipt, 0),
                toNumber(record.pending_amount, 0),
                toNumber(record.overdue_amount, 0),
                parseInt(record.overdue_days || 0, 10) || 0,
                remarkState.nextPreviousRemarks,
                remarkState.nextFollowupRemarks,
                cleanText(record.next_followup_date),
                cleanText(record.next_followup_time),
                cleanText(record.status) || 'Pending',
            ];
            if (targetId) {
                await connection.execute(
                    `UPDATE followups SET
             followup_by=?, contact_person=?, mobile_no=?, address=?, email=?, outstanding_type=?, invoice_number=?, invoice_date=?, due_date=?,
             credit_period=?, salesperson=?, today_receipt=?, pending_amount=?, overdue_amount=?, overdue_days=?, payment_remarks=?,
             followup_remarks=?, next_followup_date=?, next_followup_time=?, status=?, source_type='manual', updated_at=CURRENT_TIMESTAMP
           WHERE id=?`,
                    [...baseParams, targetId],
                );
            } else {
                await connection.execute(
                    `UPDATE followups SET
             followup_by=?, contact_person=?, mobile_no=?, address=?, email=?, outstanding_type=?, invoice_number=?, invoice_date=?, due_date=?,
             credit_period=?, salesperson=?, today_receipt=?, pending_amount=?, overdue_amount=?, overdue_days=?, payment_remarks=?,
             followup_remarks=?, next_followup_date=?, next_followup_time=?, status=?, source_type='manual', updated_at=CURRENT_TIMESTAMP
           WHERE company_name=? AND sync_key=? AND invoice_number=? AND invoice_date=?`,
                    [...baseParams, companyName, syncKey, cleanText(record.invoice_number), normalizedInvoiceDate],
                );
            }
            await connection.execute(
                `INSERT INTO followup_history (
           company_name, party_name, sync_key, followup_by, contact_person, mobile_no, address, email,
           outstanding_type, invoice_number, invoice_date, due_date, credit_period, salesperson, today_receipt,
           payment_remarks, followup_remarks, next_followup_date, next_followup_time, channel_used, status
         ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
                [
                    companyName,
                    cleanText(record.party_name),
                    syncKey,
                    cleanText(record.followup_by),
                    cleanText(record.contact_person),
                    cleanText(record.mobile_no),
                    cleanText(record.address),
                    cleanText(record.email),
                    cleanText(record.outstanding_type) || 'Receivables',
                    cleanText(record.invoice_number),
                    normalizedInvoiceDate,
                    normalizedDueDate,
                    cleanText(record.credit_period),
                    cleanText(record.salesperson),
                    toNumber(record.today_receipt, 0),
                    remarkState.currentPreviousRemarks,
                    remarkState.currentFollowupRemarks,
                    cleanText(record.next_followup_date),
                    cleanText(record.next_followup_time),
                    cleanText(record.channel_used) || 'Manual',
                    cleanText(record.status) || 'Pending',
                ],
            );
            await syncUserTotalCollection(connection, cleanText(record.followup_by));
        });
        return { ok: true };
    },
    async sync_receipt_vouchers(payload) {
        const companyName = cleanText(payload.company_name);
        const rows = Array.isArray(payload.rows) ? payload.rows : [];
        await withTransaction(async (connection) => {
            await connection.execute('DELETE FROM receipt_vouchers WHERE TRIM(LOWER(company_name)) = TRIM(LOWER(?))', [companyName]);
            for (const row of rows) {
                await connection.execute(
                    `INSERT INTO receipt_vouchers (
                        company_name, party_name, voucher_type, voucher_number, voucher_date, amount, narration
                     ) VALUES (?, ?, ?, ?, ?, ?, ?)
                     ON DUPLICATE KEY UPDATE amount = VALUES(amount), narration = VALUES(narration), synced_at = CURRENT_TIMESTAMP`,
                    [
                        companyName,
                        cleanText(row.party_name),
                        cleanText(row.voucher_type),
                        cleanText(row.voucher_number),
                        cleanText(row.voucher_date),
                        toNumber(row.amount, 0),
                        cleanText(row.narration),
                    ],
                );
            }
        });
        return rows.length;
    },
    async get_payment_collections(payload) {
        let sql = `SELECT id, company_name, party_name, voucher_type, voucher_number, voucher_date,
                      amount, narration, synced_at
               FROM receipt_vouchers WHERE 1=1`;
        const params = [];
        const companyName = cleanText(payload.company_name);
        const searchText = cleanText(payload.search_text).toLowerCase();
        const followupBy = cleanText(payload.followup_by);
        const cleanFrom = cleanText(payload.from_date);
        const cleanTo = cleanText(payload.to_date);
        const assignedParties = Array.isArray(payload.assigned_parties) ? payload.assigned_parties : [];
        const assignedPartyScopes = Array.isArray(payload.assigned_party_scopes) ? payload.assigned_party_scopes : [];
        const limit = Number(payload.limit || 3000);

        if (cleanFrom && cleanTo) {
            sql += ' AND voucher_date >= ? AND voucher_date <= ?';
            params.push(cleanFrom, cleanTo);
        }
        if (companyName && companyName !== 'All Companies') {
            sql += ' AND TRIM(LOWER(company_name)) = TRIM(LOWER(?))';
            params.push(companyName);
        }
        if (searchText) {
            const term = `%${searchText}%`;
            sql += ' AND (LOWER(party_name) LIKE ? OR LOWER(voucher_number) LIKE ? OR LOWER(voucher_type) LIKE ? OR LOWER(narration) LIKE ? OR LOWER(company_name) LIKE ?)';
            params.push(term, term, term, term, term);
        }

        sql = appendPartyScopeFiltersSql(sql, params, assignedParties, assignedPartyScopes);
        sql += ' ORDER BY voucher_date DESC, id DESC LIMIT ?';
        params.push(limit);

        const rows = await query(sql, params);
        const { exactLookup, partyLookup } = await buildAssignedUserLookup();
        const followupTargets = followupBy && !['all users', 'all'].includes(followupBy.trim().toLowerCase())
            ? await resolveFollowupFilterTargets(followupBy)
            : new Set();
        const payloadRows = [];
        for (const row of rows) {
            const assignedName = resolveAssignedUserName(row.company_name, row.party_name, exactLookup, partyLookup);
            if (followupTargets.size > 0) {
                const assignedKey = normalizeLookupText(assignedName);
                if (!assignedKey || !followupTargets.has(assignedKey)) {
                    continue;
                }
            }
            if (searchText) {
                const combined = [
                    normalizeLookupText(row.party_name),
                    normalizeLookupText(row.voucher_number),
                    normalizeLookupText(row.voucher_type),
                    normalizeLookupText(row.narration),
                    normalizeLookupText(row.company_name),
                    normalizeLookupText(assignedName),
                ].join(' ');
                if (!combined.includes(normalizeLookupText(searchText))) {
                    continue;
                }
            }
            payloadRows.push({
                ...row,
                followup_by: assignedName,
                today_receipt: toNumber(row.amount, 0),
                invoice_number: cleanText(row.voucher_number),
                invoice_date: cleanText(row.voucher_date),
                followup_at: cleanText(row.voucher_date) ? `${cleanText(row.voucher_date)} 00:00:00` : '',
                status: 'Credited',
            });
        }
        return payloadRows;
    },
    async get_payment_collection_years(payload) {
        let sql = `SELECT DISTINCT SUBSTR(voucher_date, 1, 4) AS voucher_year
               FROM receipt_vouchers
               WHERE voucher_date REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'`;
        const params = [];
        const companyName = cleanText(payload.company_name);
        const assignedParties = Array.isArray(payload.assigned_parties) ? payload.assigned_parties : [];
        const assignedPartyScopes = Array.isArray(payload.assigned_party_scopes) ? payload.assigned_party_scopes : [];

        if (companyName && companyName !== 'All Companies') {
            sql += ' AND TRIM(LOWER(company_name)) = TRIM(LOWER(?))';
            params.push(companyName);
        }
        sql = appendPartyScopeFiltersSql(sql, params, assignedParties, assignedPartyScopes);
        sql += ' ORDER BY voucher_year DESC';

        const rows = await query(sql, params);
        return rows
            .map((row) => parseInt(cleanText(row.voucher_year), 10))
            .filter((year) => Number.isFinite(year));
    },
    async delete_followup_history_entry(payload) {
        const historyId = Number(payload.history_id || 0);
        await withTransaction(async (connection) => {
            const [rows] = await connection.query('SELECT followup_by FROM followup_history WHERE id = ?', [historyId]);
            const row = rows[0];
            await connection.execute('DELETE FROM followup_history WHERE id = ?', [historyId]);
            if (row) {
                await syncUserTotalCollection(connection, row.followup_by);
            }
        });
        return { ok: true };
    },
    async get_user_collection_metrics(payload) {
        const cleanUserId = Number(payload.user_id || 0);
        const cleanName = cleanText(payload.followup_by || payload.name);
        if (!cleanName && cleanUserId <= 0) {
            return { total_collection: 0, today_collection: 0, collection_goal: 0, delta: 0 };
        }
        const rows = cleanUserId > 0
            ? await query(
                `SELECT id, collection_goal, assigned_parties
       FROM users
       WHERE id = ?
       LIMIT 1`,
                [cleanUserId],
            )
            : await query(
                `SELECT id, collection_goal, assigned_parties
       FROM users
       WHERE LOWER(name) = LOWER(?) OR LOWER(username) = LOWER(?)
       ORDER BY id DESC
       LIMIT 1`,
                [cleanName, cleanName],
            );
        const row = rows[0] || {};
        const collectionGoal = toNumber(row.collection_goal, 0);
        const { total: totalCollection, today: todayCollection } = await calculateUserReceiptTotal(row.assigned_parties);
        // Persist the computed value so admin list stays in sync without a separate call.
        if (row.id) {
            await execute('UPDATE users SET total_collection = ? WHERE id = ?', [totalCollection, Number(row.id)]);
        }
        return { total_collection: totalCollection, today_collection: todayCollection, collection_goal: collectionGoal, delta: totalCollection - collectionGoal };
    },
    async create_user_by_admin(payload, authUser) {
        const item = payload.payload || payload;
        const name = cleanText(item.name);
        const username = normalizeUsername(item.username);
        const phoneNumber = cleanText(item.phone_number);
        const password = String(item.password || '');
        const role = normalizeRole(item.role);
        const isActive = toBool(item.is_active, true) ? 1 : 0;
        if (!name || !username || !password) {
            throw new Error('Name, username and password are required.');
        }
        if (!phoneNumber) {
            throw new Error('Phone number is required.');
        }
        const existing = await query('SELECT id FROM users WHERE LOWER(username) = LOWER(?) LIMIT 1', [username]);
        if (existing.length) {
            throw new Error('Username already exists.');
        }
        const hash = await bcrypt.hash(password, 12);
        const result = await execute(
            `INSERT INTO users (name, username, phone_number, password_hash, role, is_active, total_collection, collection_goal, last_login_at)
       VALUES (?, ?, ?, ?, ?, ?, 0, ?, CURRENT_TIMESTAMP)`,
            [name, username, phoneNumber, hash, role, isActive, toNumber(item.collection_goal, 0)],
        );
        const userId = Number(result.insertId);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'CREATE_USER', 'users', String(userId), {
            username,
            phone_number: phoneNumber,
            role,
            is_active: isActive,
        });
        return getUserById(userId);
    },
    async update_user_governance(payload, authUser) {
        const updates = [];
        const params = [];
        const details = {};
        if (payload.role !== undefined && payload.role !== null) {
            const role = normalizeRole(payload.role);
            updates.push('role = ?');
            params.push(role);
            details.role = role;
        }
        if (payload.is_active !== undefined && payload.is_active !== null) {
            const active = toBool(payload.is_active, true) ? 1 : 0;
            updates.push('is_active = ?');
            params.push(active);
            details.is_active = active;
        }
        if (payload.collection_goal !== undefined && payload.collection_goal !== null) {
            const goal = Math.max(toNumber(payload.collection_goal, 0), 0);
            updates.push('collection_goal = ?');
            params.push(goal);
            details.collection_goal = goal;
        }
        if (payload.phone_number !== undefined && payload.phone_number !== null) {
            const phone = cleanText(payload.phone_number);
            updates.push('phone_number = ?');
            params.push(phone);
            details.phone_number = phone;
        }
        if (!updates.length) {
            return { ok: true };
        }
        params.push(Number(payload.user_id));
        await execute(`UPDATE users SET ${updates.join(', ')} WHERE id = ?`, params);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'UPDATE_USER', 'users', String(payload.user_id), details);
        return { ok: true };
    },
    async reset_user_password(payload, authUser) {
        const password = String(payload.new_password || '');
        if (!password) {
            throw new Error('Password cannot be empty.');
        }
        const hash = await bcrypt.hash(password, 12);
        await execute('UPDATE users SET password_hash = ? WHERE id = ?', [hash, Number(payload.user_id)]);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'RESET_PASSWORD', 'users', String(payload.user_id), {});
        return { ok: true };
    },
    async delete_user_by_admin(payload, authUser) {
        const userId = Number(payload.user_id);
        const rows = await query('SELECT username, role FROM users WHERE id = ? LIMIT 1', [userId]);
        const row = rows[0];
        if (!row) {
            return { ok: true };
        }
        if (normalizeRole(row.role) === 'admin') {
            const counts = await query("SELECT COUNT(*) AS c FROM users WHERE role = 'admin'");
            if (toNumber(counts[0]?.c, 0) <= 1) {
                throw new Error('At least one admin user must exist.');
            }
        }
        await execute('DELETE FROM users WHERE id = ?', [userId]);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'DELETE_USER', 'users', String(userId), { username: row.username || '' });
        return { ok: true };
    },
    async get_admin_followups(payload) {
        await rollDueFollowupRemarks();
        let sql = 'SELECT * FROM followups WHERE 1=1';
        const params = [];
        const company = cleanText(payload.company_name);
        const followupBy = cleanText(payload.followup_by);
        const status = cleanText(payload.status);
        const outstandingType = cleanText(payload.outstanding_type);
        const todayOnly = toBool(payload.today_only, false);
        const searchText = cleanText(payload.search_text).toLowerCase();
        const limit = Number(payload.limit || 500);
        if (company && company !== 'All Companies') {
            sql += ' AND company_name = ?';
            params.push(company);
        }
        if (followupBy && followupBy !== 'All Users') {
            sql += ' AND LOWER(followup_by) = LOWER(?)';
            params.push(followupBy);
        }
        if (status && status !== 'All') {
            sql += ' AND status = ?';
            params.push(status);
        }
        if (outstandingType && outstandingType !== 'All Outstandings') {
            sql += ' AND outstanding_type = ?';
            params.push(outstandingType);
        }
        if (todayOnly) {
            const today = new Date();
            const yyyyMmDd = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
            const ddMmYyyy = `${String(today.getDate()).padStart(2, '0')}-${String(today.getMonth() + 1).padStart(2, '0')}-${today.getFullYear()}`;
            sql += " AND TRIM(COALESCE(next_followup_date, '')) IN (?, ?)";
            params.push(yyyyMmDd, ddMmYyyy);
        }
        if (searchText) {
            const term = `%${searchText}%`;
            sql += ' AND (LOWER(party_name) LIKE ? OR LOWER(invoice_number) LIKE ? OR LOWER(contact_person) LIKE ? OR LOWER(mobile_no) LIKE ? OR LOWER(followup_remarks) LIKE ? OR LOWER(payment_remarks) LIKE ?)';
            params.push(term, term, term, term, term, term);
        }
        sql += ' ORDER BY updated_at DESC, id DESC LIMIT ?';
        params.push(limit);
        const rows = dedupeFollowupRows(await query(sql, params));
        return rows.map((row) => ({ ...row, remarks: cleanText(row.followup_remarks) || cleanText(row.payment_remarks) }));
    },
    async get_admin_collections(payload) {
        const rows = await methods.get_payment_collections({
            company_name: payload.company_name,
            followup_by: payload.followup_by,
            search_text: payload.search_text,
            limit: Number(payload.limit || 1000),
            from_date: cleanText(payload.from_date),
            to_date: cleanText(payload.to_date),
            assigned_parties: Array.isArray(payload.assigned_parties) ? payload.assigned_parties : [],
            assigned_party_scopes: Array.isArray(payload.assigned_party_scopes) ? payload.assigned_party_scopes : [],
        });
        return rows.map((row) => ({
            ...row,
            remarks: cleanText(row.narration) || cleanText(row.remarks),
        }));
    },
    async save_task(payload, authUser) {
        const item = payload.task || payload.payload || payload;
        const title = cleanText(item.title);
        if (!title) {
            throw new Error('Task title is required.');
        }
        const description = cleanText(item.description);
        const assignedUser = cleanText(item.assigned_user);
        const companyName = cleanText(item.company_name);
        const partyName = cleanText(item.party_name);
        const dueDate = cleanText(item.due_date);
        const taskComment = cleanText(item.task_comment);
        const priority = normalizeTaskPriority(item.priority);
        const status = normalizeTaskStatus(item.status);
        const taskId = Number(item.id || 0);
        const actorKey = normalizeUsername(payload.actor_username || authUser?.username || '');
        return withTransaction(async (connection) => {
            let existingTask = null;
            if (taskId) {
                const [rows] = await connection.query('SELECT * FROM tasks WHERE id = ? LIMIT 1', [taskId]);
                existingTask = rows[0] || null;
            }
            let targetId = taskId;
            let action = 'UPDATE_TASK';
            if (targetId) {
                await connection.execute(
                    `UPDATE tasks
           SET title=?, description=?, assigned_user=?, company_name=?, party_name=?, due_date=?, priority=?, status=?, task_comment=?, updated_at=CURRENT_TIMESTAMP
           WHERE id=?`,
                    [title, description, assignedUser, companyName, partyName, dueDate, priority, status, taskComment, targetId],
                );
            } else {
                const [result] = await connection.execute(
                    `INSERT INTO tasks (title, description, assigned_user, company_name, party_name, due_date, priority, status, created_by, task_comment)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
                    [title, description, assignedUser, companyName, partyName, dueDate, priority, status, actorKey, taskComment],
                );
                targetId = Number(result.insertId);
                action = 'CREATE_TASK';
            }
            const [savedRows] = await connection.query('SELECT * FROM tasks WHERE id = ? LIMIT 1', [targetId]);
            const savedTask = savedRows[0] || null;
            if (action === 'CREATE_TASK' && assignedUser) {
                await pushTaskNotification(connection, assignedUser, `New task assigned by ${actorKey || 'system'}: ${title}`, targetId);
            } else if (existingTask) {
                if (cleanText(existingTask.assigned_user).toLowerCase() !== assignedUser.toLowerCase() && assignedUser) {
                    await pushTaskNotification(connection, assignedUser, `Task assigned by ${actorKey || 'system'}: ${title}`, targetId);
                }
                if (cleanText(existingTask.status) !== status) {
                    const noteSuffix = taskComment ? ` | note: ${taskComment}` : '';
                    if (cleanText(existingTask.created_by)) {
                        await pushTaskNotification(connection, existingTask.created_by, `Task status updated to ${status} by ${actorKey || 'system'}: ${title}${noteSuffix}`, targetId);
                    }
                    if (assignedUser) {
                        await pushTaskNotification(connection, assignedUser, `Task status changed to ${status}: ${title}${noteSuffix}`, targetId);
                    }
                }
            }
            await logAdminEvent(payload.actor_username || authUser?.username || '', action, 'tasks', String(targetId), {
                title,
                assigned_user: assignedUser,
                status,
                priority,
                task_comment: taskComment,
            });
            return savedTask;
        });
    },
    async get_task(payload) {
        const rows = await query('SELECT * FROM tasks WHERE id = ? LIMIT 1', [Number(payload.task_id || payload.id)]);
        return rows[0] || null;
    },
    async get_admin_tasks(payload) {
        let sql = 'SELECT * FROM tasks WHERE 1=1';
        const params = [];
        const assignee = cleanText(payload.assigned_user);
        const status = cleanText(payload.status);
        const priority = cleanText(payload.priority);
        const searchText = cleanText(payload.search_text).toLowerCase();
        const limit = Number(payload.limit || 1000);
        if (assignee && assignee !== 'All Users') {
            sql += ' AND LOWER(assigned_user) = LOWER(?)';
            params.push(assignee);
        }
        if (status && status !== 'All') {
            sql += ' AND status = ?';
            params.push(status);
        }
        if (priority && priority !== 'All') {
            sql += ' AND priority = ?';
            params.push(priority);
        }
        if (searchText) {
            const term = `%${searchText}%`;
            sql += ' AND (LOWER(title) LIKE ? OR LOWER(description) LIKE ? OR LOWER(company_name) LIKE ? OR LOWER(party_name) LIKE ?)';
            params.push(term, term, term, term);
        }
        sql += " ORDER BY CASE priority WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END DESC, due_date, updated_at DESC LIMIT ?";
        params.push(limit);
        return query(sql, params);
    },
    async get_user_tasks(payload) {
        const name = cleanText(payload.name);
        const username = cleanText(payload.username);
        if (!name && !username) {
            return [];
        }
        let sql = `SELECT * FROM tasks
               WHERE (LOWER(assigned_user) = LOWER(?) OR LOWER(assigned_user) = LOWER(?) OR LOWER(created_by) = LOWER(?))`;
        const params = [name, username, username];
        const status = cleanText(payload.status);
        const priority = cleanText(payload.priority);
        const searchText = cleanText(payload.search_text).toLowerCase();
        const limit = Number(payload.limit || 1000);
        if (status && status !== 'All') {
            sql += ' AND status = ?';
            params.push(status);
        }
        if (priority && priority !== 'All') {
            sql += ' AND priority = ?';
            params.push(priority);
        }
        if (searchText) {
            const term = `%${searchText}%`;
            sql += ' AND (LOWER(title) LIKE ? OR LOWER(description) LIKE ? OR LOWER(company_name) LIKE ? OR LOWER(party_name) LIKE ?)';
            params.push(term, term, term, term);
        }
        sql += " ORDER BY CASE priority WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END DESC, due_date, updated_at DESC LIMIT ?";
        params.push(limit);
        return query(sql, params);
    },
    async get_user_assignments(payload) {
        const name = cleanText(payload.name);
        const username = cleanText(payload.username);
        if (!name && !username) {
            return [];
        }
        return query(
            `SELECT * FROM tasks
       WHERE status IN ('Open', 'In Progress', 'Blocked')
         AND (LOWER(assigned_user) = LOWER(?) OR LOWER(assigned_user) = LOWER(?))
       ORDER BY updated_at DESC, id DESC
       LIMIT ?`,
            [name, username, Number(payload.limit || 100)],
        );
    },
    async get_task_notifications(payload) {
        const keys = [...new Set([cleanText(payload.name).toLowerCase(), cleanText(payload.username).toLowerCase()].filter(Boolean))];
        if (!keys.length) {
            return [];
        }
        const placeholders = keys.map(() => '?').join(',');
        const params = [...keys];
        let sql = `SELECT id, recipient_key, task_id, message, is_read, created_at
               FROM task_notifications
               WHERE LOWER(recipient_key) IN (${placeholders})`;
        if (toBool(payload.unread_only, false)) {
            sql += ' AND is_read = 0';
        }
        sql += ' ORDER BY id DESC LIMIT ?';
        params.push(Number(payload.limit || 100));
        return query(sql, params);
    },
    async mark_task_notifications_read(payload) {
        const keys = [...new Set([cleanText(payload.name).toLowerCase(), cleanText(payload.username).toLowerCase()].filter(Boolean))];
        if (!keys.length) {
            return 0;
        }
        const placeholders = keys.map(() => '?').join(',');
        const result = await execute(
            `UPDATE task_notifications SET is_read = 1 WHERE LOWER(recipient_key) IN (${placeholders}) AND is_read = 0`,
            keys,
        );
        return Number(result.affectedRows || 0);
    },
    async clear_task_notifications(payload) {
        const keys = [...new Set([cleanText(payload.name).toLowerCase(), cleanText(payload.username).toLowerCase()].filter(Boolean))];
        if (!keys.length) {
            return 0;
        }
        const placeholders = keys.map(() => '?').join(',');
        const result = await execute(`DELETE FROM task_notifications WHERE LOWER(recipient_key) IN (${placeholders})`, keys);
        return Number(result.affectedRows || 0);
    },
    async delete_task(payload, authUser) {
        await execute('DELETE FROM tasks WHERE id = ?', [Number(payload.task_id)]);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'DELETE_TASK', 'tasks', String(payload.task_id), {});
        return { ok: true };
    },
    async get_active_user_names() {
        const rows = await query(
            `SELECT name FROM users
       WHERE is_active = 1
       ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, name`,
        );
        const names = [];
        rows.forEach((row) => {
            const name = cleanText(row.name);
            if (name && !names.includes(name)) {
                names.push(name);
            }
        });
        return names;
    },
    async get_admin_overview() {
        const todayValue = new Date().toISOString().slice(0, 10);
        const monthStart = `${todayValue.slice(0, 8)}01`;
        const [usersTotalRow] = await query('SELECT COUNT(*) AS c FROM users');
        const [usersActiveRow] = await query('SELECT COUNT(*) AS c FROM users WHERE is_active = 1');
        const [companiesRow] = await query('SELECT COUNT(*) AS c FROM companies');
        const [openFollowupsRow] = await query('SELECT COUNT(*) AS c FROM followups WHERE pending_amount > 0');
        const [dueTodayRow] = await query("SELECT COUNT(*) AS c FROM followups WHERE TRIM(COALESCE(next_followup_date, '')) = ?", [todayValue]);
        const [collectionMonthRow] = await query('SELECT COALESCE(SUM(amount), 0) AS c FROM receipt_vouchers WHERE voucher_date >= ?', [monthStart]);
        const [tasksOpenRow] = await query("SELECT COUNT(*) AS c FROM tasks WHERE status IN ('Open', 'In Progress')");
        return {
            users_total: toNumber(usersTotalRow?.c, 0),
            users_active: toNumber(usersActiveRow?.c, 0),
            companies_total: toNumber(companiesRow?.c, 0),
            open_followups: toNumber(openFollowupsRow?.c, 0),
            due_today: toNumber(dueTodayRow?.c, 0),
            collection_month: toNumber(collectionMonthRow?.c, 0),
            tasks_open: toNumber(tasksOpenRow?.c, 0),
        };
    },
    async get_mailing_accounts(payload) {
        let sql = 'SELECT * FROM mailing_accounts WHERE 1=1';
        const params = [];
        if (toBool(payload.active_only, false)) {
            sql += ' AND is_active = 1';
        }
        sql += ' ORDER BY display_name';
        return query(sql, params);
    },
    async save_mailing_account(payload, authUser) {
        const item = payload.payload || payload;
        const accountId = Number(item.id || 0);
        const displayName = cleanText(item.display_name);
        const smtpHost = cleanText(item.smtp_host);
        const smtpUser = cleanText(item.smtp_user);
        const smtpPassword = String(item.smtp_password || '');
        const fromEmail = cleanText(item.from_email);
        const smtpPort = Number(item.smtp_port || 587);
        const isActive = toBool(item.is_active, true) ? 1 : 0;
        const defaultCc = cleanText(item.default_cc);
        const defaultBcc = cleanText(item.default_bcc);
        if (!displayName) {
            throw new Error('Mail account name is required.');
        }
        if (!smtpHost || !smtpUser || !smtpPassword || !fromEmail) {
            throw new Error('SMTP host, user, password, and from email are required.');
        }
        const existing = await query('SELECT id FROM mailing_accounts WHERE LOWER(display_name) = LOWER(?) LIMIT 1', [displayName]);
        const existingId = Number(existing[0]?.id || 0);
        if (accountId && existingId && existingId !== accountId) {
            throw new Error('Mail account name already exists.');
        }
        if (!accountId && existingId) {
            throw new Error('Mail account name already exists.');
        }
        let targetId = accountId;
        let action = 'UPDATE_MAIL_ACCOUNT';
        if (accountId) {
            await execute(
                `UPDATE mailing_accounts
         SET display_name=?, smtp_host=?, smtp_port=?, smtp_user=?, smtp_password=?, from_email=?,
             is_active=?, default_cc=?, default_bcc=?, updated_at=CURRENT_TIMESTAMP
         WHERE id=?`,
                [displayName, smtpHost, smtpPort, smtpUser, smtpPassword, fromEmail, isActive, defaultCc, defaultBcc, accountId],
            );
        } else {
            const result = await execute(
                `INSERT INTO mailing_accounts (display_name, smtp_host, smtp_port, smtp_user, smtp_password, from_email, is_active, default_cc, default_bcc)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
                [displayName, smtpHost, smtpPort, smtpUser, smtpPassword, fromEmail, isActive, defaultCc, defaultBcc],
            );
            targetId = Number(result.insertId);
            action = 'CREATE_MAIL_ACCOUNT';
        }
        await logAdminEvent(payload.actor_username || authUser?.username || '', action, 'mailing_accounts', String(targetId), {
            display_name: displayName,
            smtp_user: smtpUser,
            from_email: fromEmail,
            is_active: isActive,
        });
        const rows = await query('SELECT * FROM mailing_accounts WHERE id = ? LIMIT 1', [targetId]);
        return rows[0] || null;
    },
    async delete_mailing_account(payload, authUser) {
        const accountId = Number(payload.account_id || 0);
        await withTransaction(async (connection) => {
            await connection.execute('DELETE FROM user_mailing_accounts WHERE mailing_account_id = ?', [accountId]);
            await connection.execute('DELETE FROM mailing_accounts WHERE id = ?', [accountId]);
        });
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'DELETE_MAIL_ACCOUNT', 'mailing_accounts', String(accountId), {});
        return { ok: true };
    },
    async assign_mailing_account_to_user(payload, authUser) {
        await execute(
            'INSERT INTO user_mailing_accounts (user_id, mailing_account_id) VALUES (?, ?) ON DUPLICATE KEY UPDATE mailing_account_id = VALUES(mailing_account_id)',
            [Number(payload.user_id), Number(payload.account_id)],
        );
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'ASSIGN_MAIL_ACCOUNT', 'user_mailing_accounts', `${payload.user_id}:${payload.account_id}`, {});
        return { ok: true };
    },
    async unassign_mailing_account_from_user(payload, authUser) {
        await execute('DELETE FROM user_mailing_accounts WHERE user_id = ? AND mailing_account_id = ?', [Number(payload.user_id), Number(payload.account_id)]);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'UNASSIGN_MAIL_ACCOUNT', 'user_mailing_accounts', `${payload.user_id}:${payload.account_id}`, {});
        return { ok: true };
    },
    async get_user_mailing_accounts(payload) {
        return query(
            `SELECT m.*
       FROM mailing_accounts m
       INNER JOIN user_mailing_accounts uma ON uma.mailing_account_id = m.id
       WHERE uma.user_id = ? AND m.is_active = 1
       ORDER BY m.display_name`,
            [Number(payload.user_id)],
        );
    },
    async get_admin_audit_logs(payload) {
        const rows = await query(
            `SELECT id, actor_username, action, entity_type, entity_key, details_json, created_at
       FROM admin_audit_log
       ORDER BY id DESC
       LIMIT ?`,
            [Number(payload.limit || 500)],
        );
        return rows.map((row) => ({ ...row, details: parseJsonSafe(row.details_json, {}) }));
    },
    async get_user_assigned_parties(payload) {
        const rows = await query('SELECT assigned_parties FROM users WHERE id = ? LIMIT 1', [Number(payload.user_id)]);
        const entries = parseJsonSafe(rows[0]?.assigned_parties, []);
        const names = [];
        const seen = new Set();
        if (Array.isArray(entries)) {
            entries.forEach((item) => {
                const partyName = cleanText(item?.party_name || item);
                const key = partyName.toLowerCase();
                if (partyName && !seen.has(key)) {
                    seen.add(key);
                    names.push(partyName);
                }
            });
        }
        return names;
    },
    async get_user_assigned_party_scopes(payload) {
        const rows = await query('SELECT assigned_parties FROM users WHERE id = ? LIMIT 1', [Number(payload.user_id)]);
        const entries = parseJsonSafe(rows[0]?.assigned_parties, []);
        const scopes = [];
        const seen = new Set();
        if (Array.isArray(entries)) {
            entries.forEach((item) => {
                const companyName = cleanText(item?.company_name || '');
                const partyName = cleanText(item?.party_name || item);
                const key = `${companyName.toLowerCase()}::${partyName.toLowerCase()}`;
                if (partyName && !seen.has(key)) {
                    seen.add(key);
                    scopes.push([companyName, partyName]);
                }
            });
        }
        return scopes;
    },
    async set_user_assigned_parties(payload, authUser) {
        const userId = Number(payload.user_id);
        const parties = Array.isArray(payload.parties) ? payload.parties : [];
        await execute('UPDATE users SET assigned_parties = ? WHERE id = ?', [JSON.stringify(parties), userId]);
        await logAdminEvent(payload.actor_username || authUser?.username || '', 'SET_USER_PARTIES', 'users', String(userId), { assigned_parties_count: parties.length });
        return { ok: true };
    },
    async get_user_pending_amount(payload) {
        const userId = Number(payload.user_id || 0);
        if (userId <= 0) {
            return null;
        }
        const stateRows = await query('SELECT `value` FROM app_state WHERE `key` = ? LIMIT 1', [`user_dashboard_state:${userId}`]);
        const state = parseJsonSafe(stateRows[0]?.value, {});
        const scopes = await methods.get_user_assigned_party_scopes({ user_id: userId });
        if (!Array.isArray(scopes) || !scopes.length) {
            return null;
        }
        const summary = await methods.get_summary({
            company_name: cleanText(state.company_name) || cleanText(payload.company_name) || 'All Companies',
            outstanding_type: cleanText(state.outstanding_type) || cleanText(payload.outstanding_type) || 'Receivables',
            today_only: toBool(state.today_only, toBool(payload.today_only, false)),
            due_only: toBool(state.due_only, toBool(payload.due_only, false)),
            search_text: cleanText(state.search_text) || cleanText(payload.search_text),
            assigned_party_scopes: scopes,
        });
        return toNumber(summary.pending, 0);
    },
};

app.get('/health', async (_req, res) => {
    try {
        await query('SELECT 1 AS ok');
        res.json({ ok: true, database: true });
    } catch (error) {
        res.status(500).json({ ok: false, error: error.message });
    }
});

app.post('/api/auth/login', async (req, res) => {
    try {
        const result = await methods.authenticate_user(req.body || {});
        if (!result) {
            return res.status(401).json({ error: 'Invalid username/password or inactive user.' });
        }
        return res.json(result);
    } catch (error) {
        return res.status(500).json({ error: error.message });
    }
});

app.post('/api/auth/admin-login', async (req, res) => {
    try {
        const result = await methods.authenticate_admin(req.body || {});
        if (!result) {
            return res.status(401).json({ error: 'Invalid admin username/password or inactive admin.' });
        }
        return res.json(result);
    } catch (error) {
        return res.status(500).json({ error: error.message });
    }
});

app.get('/api/auth/me', requireAuth, async (req, res) => {
    try {
        const user = await getUserById(req.authUser.sub);
        if (!user) {
            return res.status(404).json({ error: 'User not found.' });
        }
        return res.json(user);
    } catch (error) {
        return res.status(500).json({ error: error.message });
    }
});

app.post('/api/storage/rpc', async (req, res) => {
    try {
        const authUser = getAuthUser(req);
        const method = cleanText(req.body.method);
        const payload = req.body.payload || {};
        const handler = methods[method];
        if (!handler) {
            return res.status(404).json({ ok: false, error: `Unsupported storage method: ${method}` });
        }
        const adminMethods = new Set([
            'create_user_by_admin',
            'update_user_governance',
            'reset_user_password',
            'delete_user_by_admin',
            'get_admin_followups',
            'get_admin_collections',
            'get_admin_tasks',
            'get_admin_overview',
            'save_mailing_account',
            'delete_mailing_account',
            'assign_mailing_account_to_user',
            'unassign_mailing_account_from_user',
            'get_admin_audit_logs',
            'set_user_assigned_parties'
        ]);
        const authMethods = new Set([
            'get_user_tasks',
            'get_user_assignments',
            'get_task_notifications',
            'mark_task_notifications_read',
            'clear_task_notifications',
            'save_task',
            'delete_task',
            'get_user_mailing_accounts',
            'get_user_collection_metrics',
            'get_user_pending_amount'
        ]);
        if (adminMethods.has(method) && (!authUser || normalizeRole(authUser.role) !== 'admin')) {
            return res.status(403).json({ ok: false, error: 'Admin access required.' });
        }
        if (authMethods.has(method) && !authUser) {
            return res.status(401).json({ ok: false, error: 'Authentication required.' });
        }
        const result = await handler(payload, authUser);
        return res.json({ ok: true, result });
    } catch (error) {
        return res.status(500).json({ ok: false, error: error.message });
    }
});

app.post('/api/setup/import', ensureImportSecret, async (req, res) => {
    const tables = req.body.tables || {};
    const tableOrder = [
        'companies',
        'users',
        'followups',
        'followup_history',
        'receipt_vouchers',
        'tasks',
        'task_notifications',
        'admin_audit_log',
        'mailing_accounts',
        'user_mailing_accounts',
        'app_state',
    ];
    try {
        await withTransaction(async (connection) => {
            await connection.query('SET FOREIGN_KEY_CHECKS = 0');
            for (const table of [...tableOrder].reverse()) {
                await connection.query(`DELETE FROM ${table}`);
            }
            for (const table of tableOrder) {
                const rows = Array.isArray(tables[table]) ? tables[table] : [];
                for (const row of rows) {
                    const columns = Object.keys(row);
                    if (!columns.length) {
                        continue;
                    }
                    const placeholders = columns.map(() => '?').join(', ');
                    const updateColumns = columns.filter((column) => column !== 'id').map((column) => `${column}=VALUES(${column})`).join(', ');
                    const sql = `INSERT INTO ${table} (${columns.join(', ')}) VALUES (${placeholders})${updateColumns ? ` ON DUPLICATE KEY UPDATE ${updateColumns}` : ''}`;
                    const values = columns.map((column) => {
                        const value = row[column];
                        if (value === undefined) {
                            return null;
                        }
                        if (typeof value === 'object' && value !== null) {
                            return JSON.stringify(value);
                        }
                        return value;
                    });
                    await connection.query(sql, values);
                }
            }
            await connection.query('SET FOREIGN_KEY_CHECKS = 1');
        });
        return res.json({ ok: true });
    } catch (error) {
        return res.status(500).json({ ok: false, error: error.message });
    }
});

app.use((error, _req, res, _next) => {
    return res.status(500).json({ error: error.message || 'Unexpected server error.' });
});

async function start() {
    if (!fs.existsSync(path.join(__dirname, 'schema.sql'))) {
        throw new Error('schema.sql is missing.');
    }
    await ensureSchemaCompatibility();
    await query('SELECT 1 AS ok');
    app.listen(port, () => {
        console.log(`Tally cloud API listening on port ${port}`);
    });
}

start().catch((error) => {
    console.error(error);
    process.exit(1);
});
