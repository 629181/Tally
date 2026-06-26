# Ubuntu VPS Deploy

Use this when deploying the API to a Hostinger Ubuntu VPS.

## 1. Install base packages

```bash
sudo apt update
sudo apt install -y nginx mysql-server curl git
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
```

## 2. Copy the backend to the server

Place the Backend folder anywhere convenient, for example:

```bash
/opt/tally-cloud-api
```

## 3. Configure MySQL

```sql
CREATE DATABASE tally_followup CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'tallyuser'@'localhost' IDENTIFIED BY 'StrongPasswordHere';
GRANT ALL PRIVILEGES ON tally_followup.* TO 'tallyuser'@'localhost';
FLUSH PRIVILEGES;
```

Import schema:

```bash
mysql -u root -p tally_followup < /opt/tally-cloud-api/schema.sql
```

## 4. Configure the app

```bash
cd /opt/tally-cloud-api
cp .env.example .env
nano .env
npm install
```

## 5. Create the first admin user in one command

```bash
./create_admin.sh Administrator admin StrongPassword123
```

## 6. Start as systemd service

```bash
sudo bash ./install_api_service_ubuntu.sh /opt/tally-cloud-api
```

## 7. Verify

```bash
curl http://127.0.0.1:3000/health
sudo systemctl status tally-cloud-api
sudo journalctl -u tally-cloud-api -f
```

## 8. Optional Nginx reverse proxy

Example server block:

```nginx
server {
    server_name api.yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Then enable HTTPS with Certbot if you have a domain.
