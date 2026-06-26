# Tally Payment Follow-up Desktop App

This desktop software is built in Python with PyQt5 for retrieving TallyPrime outstanding data through the direct Tally port at localhost:9000 and managing payment follow-up reminders.

## Features
- Multi-company support
- Direct Tally localhost:9000 sync
- Outstanding and overdue dashboard
- Payment follow-up history
- Today follow-up view
- WhatsApp Web reminders
- Email reminders through SMTP
- CSV export
- Admin control center for users, followups, collections, tasks, and audit logs

## Run (Current Local Mode)
1. Install the dependencies from requirements.txt
2. Start TallyPrime and enable the server port
3. Launch the application from main.py

## Run Admin Software
1. Keep using the same database at data/payment_followup.db
2. Launch admin_main.py (or run run_admin.bat)
3. Login with an admin account

Default first-time admin credentials:

admin
admin@123

Important:
- Change the default admin password immediately from the admin panel (Users tab -> Reset Password).
- Admin software does not modify any TallyPrime company data. It only reads sync output and controls your local app users/workflow.

## Tally connection note
In company settings, use the direct Tally server endpoint.
Example:

http://localhost:9000

Keep TallyPrime open with the port enabled while syncing.

## Hostinger Deployment Plan (Cloud DB + App Updates)

Important architecture note:
- Do not connect desktop clients directly to Hostinger SQL from each user PC.
- Use a backend API hosted on Hostinger that talks to the cloud SQL database.
- Desktop app should call API over HTTPS. This is safer and easier to maintain.

### Step 1: Create Hostinger Cloud SQL Database
1. In Hostinger hPanel, create a MySQL database and user.
2. Save DB host, DB name, DB user, DB password.
3. Enable remote access only for your backend host (not for all IPs).

### Step 2: Host Backend API on Hostinger
1. Create backend endpoints for:
	- user/admin login
	- users list/create/update
	- followups list/create/update
	- tasks list/create/update
	- audit logs and reports
2. Move current local SQLite tables to MySQL tables with matching fields.
3. Add JWT/session auth in backend.
4. Keep DB credentials only on backend server (never inside desktop app UI or git).

### Step 3: Point Desktop App to Hosted Runtime Config
This project now supports runtime config and update metadata.

Files added:
- config/runtime_config.example.json
- deploy/update-manifest.example.json

Setup:
1. Copy config/runtime_config.example.json to config/runtime_config.json.
2. Update values:
	- app_version
	- update_manifest_url
	- api_base_url
3. Optionally override via environment variables:
	- TALLY_APP_VERSION
	- TALLY_DB_PATH
	- TALLY_UPDATE_MANIFEST_URL
	- TALLY_UPDATE_CHECK_ENABLED
	- TALLY_API_BASE_URL

Note:
- Today, app data storage is still SQLite through app/storage.py.
- api_base_url is now centrally configurable so API calls can be added without hardcoded URLs.

### Step 4: Add Auto-Update Delivery Through Hostinger
1. Build your Windows installer (.exe) for each release.
2. Run release guard before upload (prevents stale file upload with same version):
	- powershell -ExecutionPolicy Bypass -File .\deploy\prepare_hostinger_release.ps1 -ReleaseNotes "your notes"
	- This validates hash from build/installer, syncs deploy copy if needed, and writes deploy/update-manifest.json.
3. Upload installer to Hostinger, for example:
	- https://your-domain.com/tally/downloads/Tally-Setup-0.1.1.exe
4. Upload update manifest JSON:
	- https://your-domain.com/tally/update-manifest.json
5. Manifest format example is in deploy/update-manifest.example.json.
6. On startup, app now checks this URL and prompts user to download latest version.

### Step 5: Migrate Existing Local Data to Cloud SQL
1. Export SQLite data from data/payment_followup.db.
2. Transform to MySQL-compatible inserts.
3. Import into Hostinger MySQL.
4. Validate counts for users, followups, tasks, and history.

### Step 6: Move from Local DB to API in Phases
1. Phase A: Keep local SQLite and add API sync jobs.
2. Phase B: Shift authentication and admin management to API.
3. Phase C: Shift followups/tasks to API and keep local cache only for offline fallback.
4. Phase D: Disable write operations on local DB for production users.

## What Changed in Code
- Added runtime config loader: app/runtime_config.py
- Added startup update checker: app/update_service.py
- Integrated config + update checks in:
  - main.py
  - admin_main.py
  - ui/main_window.py

These changes let you:
- host one update manifest on Hostinger and notify all users of new versions
- configure app version, DB path, and API base URL without changing source code
