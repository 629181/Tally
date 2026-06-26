Tally Cloud API

Quick deploy
1. Create a MySQL database.
2. Import [schema.sql](d:\My programmes\Backend\schema.sql).
3. Copy `.env.example` to `.env` and fill the values.
4. Run `npm install`.
5. Create the first admin user with `./create_admin.sh Administrator admin YourPassword`.
6. Start the API with `npm start`.

Ubuntu VPS deploy
1. See [ubuntu_deploy.md](d:\My programmes\Backend\ubuntu_deploy.md).
2. Install dependencies and Node.js.
3. Import [schema.sql](d:\My programmes\Backend\schema.sql).
4. Copy `.env.example` to `.env` and fill DB values.
5. Run `npm install`.
6. Create the admin user with `./create_admin.sh Administrator admin YourPassword`.
7. Install the systemd service with `sudo bash ./install_api_service_ubuntu.sh /opt/tally-cloud-api`.

Windows service deploy
1. Install NSSM.
2. Run `powershell -ExecutionPolicy Bypass -File .\install_api_service.ps1` as Administrator.
3. Start the service named `TallyCloudApi`.

Important endpoints
- GET /health
- POST /api/auth/login
- POST /api/auth/admin-login
- GET /api/auth/me
- POST /api/storage/rpc
- POST /api/setup/import

The desktop Tally app should use `api_base_url` pointing to this API base URL.
Do not expose DB credentials to the desktop app.
