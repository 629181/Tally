import process from 'node:process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import bcrypt from 'bcryptjs';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
dotenv.config({ path: path.join(__dirname, '..', '.env') });

function readArg(name) {
    const index = process.argv.indexOf(`--${name}`);
    if (index === -1) {
        return '';
    }
    return String(process.argv[index + 1] || '').trim();
}

function fail(message) {
    console.error(message);
    process.exit(1);
}

const name = readArg('name');
const username = readArg('username').toLowerCase();
const password = readArg('password');

if (!name || !username || !password) {
    fail('Usage: npm run create-admin -- --name "Administrator" --username admin --password "StrongPassword"');
}

const pool = mysql.createPool({
    host: process.env.DB_HOST,
    port: Number(process.env.DB_PORT || 3306),
    database: process.env.DB_NAME,
    user: process.env.DB_USER,
    password: process.env.DB_PASSWORD,
    waitForConnections: true,
    connectionLimit: 2,
    queueLimit: 0,
    decimalNumbers: true,
    supportBigNumbers: true,
});

try {
    const [existing] = await pool.query('SELECT id FROM users WHERE LOWER(username) = LOWER(?) LIMIT 1', [username]);
    if (Array.isArray(existing) && existing.length) {
        fail(`User already exists: ${username}`);
    }

    const hash = await bcrypt.hash(password, 12);
    const [result] = await pool.execute(
        `INSERT INTO users (name, username, password_hash, role, is_active, total_collection, collection_goal)
         VALUES (?, ?, ?, 'admin', 1, 0, 0)`,
        [name, username, hash],
    );

    console.log(`Admin user created successfully. id=${result.insertId} username=${username}`);
} catch (error) {
    fail(error?.message || String(error));
} finally {
    await pool.end();
}
