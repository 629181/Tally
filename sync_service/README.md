# Tally Auto-Sync Service

Automatically polls TallyPrime and pushes outstanding data to the central
backend every few minutes, so all users always see up-to-date data without
clicking the Sync button manually.

---

## How it works

```
TallyPrime (localhost:9000)  ──XML──▶  tally_sync.py  ──HTTP POST──▶  Backend API
                                          (this machine)                (central server)
```

The service uses the **exact same XML requests and parsers** as the main
OS Follow-Up application:

| XML request built                        | Data fetched                                    |
|------------------------------------------|-------------------------------------------------|
| `build_outstanding_report_request`       | Bills Receivable / Bills Payable report         |
| `build_xml_collection_request`           | Ledger collection (party + invoice fields)      |
| `build_contact_probe_request` (×30+)     | Mobile numbers via every known TDL method name  |
| `build_multi_mobile_request`             | Multi-contact TDL report (os_followup_contacts) |
| `build_ledger_detail_request` (per party)| Full ledger OBJECT — email, address, credit period |

XML tags handled: `PARTYNAME`, `PARENT`, `CLOSINGBALANCE`, `VOUCHERNUMBER`,
`DATE`, `BILLREF`, `REFERENCE`, `PHONENUMBER`, `LEDGERMOBILE`, `LEDGERCONTACT`,
`MAILINGNAME`, `ADDRESS`, `EMAIL`, `BILLCREDITPERIOD`, `DEFAULTCREDITPERIOD`,
`BILLCL`, `BILLDUE`, `BILLOVERDUE`, `BILLFIXED`, `BILLDATE`, `BILLPARTY`,
`C1NAME/C1PHONE/C1DEPT/C1EMAIL` … `C5*` (structured TDL contacts),
`CONTACTTEXT` (legacy TDL), `LEDMULTIADDRESSLIST` (List of Mobile Nos), and
all methods in `CONTACT_NUMBER_METHOD_CANDIDATES` / `CONTACT_NAME_METHOD_CANDIDATES`.

After fetching, the service computes a `sync_key` for every row using the same
algorithm as `DatabaseManager._build_sync_key()` and calls the backend's
`sync_party_data` RPC. The backend **preserves** all user-entered follow-up
data (remarks, next follow-up date/time, assigned user, etc.) for rows that
are still present after the sync.

---

## Prerequisites

- **Python 3.8+** on the machine running TallyPrime
- **TallyPrime** running with HTTP port enabled (default 9000)
- Central **Node.js + MySQL backend** running and reachable from this machine
- The `Tally/app/` directory next to `Tally/sync_service/` (standard repo layout)

No additional Python packages are required — the service uses the standard
library only (`urllib`, `json`, `logging`, etc.).

---

## Setup

### 1. Create your config file

```
cd Tally\sync_service
copy sync_config.example.json sync_config.json
```

Open `sync_config.json` and fill in:

| Field                    | Description                                                  |
|--------------------------|--------------------------------------------------------------|
| `backend_url`            | URL of your backend, e.g. `http://192.168.1.50:3000`         |
| `sync_interval_seconds`  | How often to sync (seconds). Minimum 30, recommended 300.    |
| `companies[].name`       | Company name **exactly** as shown in TallyPrime.             |
| `companies[].connection_string` | Tally HTTP URL, e.g. `http://localhost:9000`. Leave blank for default. |
| `companies[].custom_query` | Comma-separated group names, or blank for standard behaviour. |
| `companies[].outstanding_type` | `Receivables`, `Payables`, or blank (= both).          |

### 2. Test manually

Double-click `run_sync_now.bat` (or run from a terminal):

```bat
run_sync_now.bat
```

Check the console output and `tally_sync.log` to verify data is pushed
successfully.

### 3. Install as a Windows Scheduled Task

Right-click `install_task.bat` → **Run as administrator**.

This registers a Windows Scheduled Task named `TallyAutoSync` that runs
`tally_sync.py --once` every **5 minutes** as the SYSTEM account.

- To trigger it immediately: `schtasks /run /tn TallyAutoSync`
- To view it: open **Task Scheduler** → `TallyAutoSync`
- To remove it: run `uninstall_task.bat`

### 4. Configure all user machines

Update `runtime_config.json` on every user machine to point to your backend:

```json
{
    "api_base_url": "http://192.168.1.50:3000"
}
```

With `api_base_url` set, the app uses the central MySQL database instead of
a local SQLite file — all users see the same data.

---

## Running as a continuous process (alternative to Scheduled Task)

Instead of the scheduled task you can run the service as a persistent process:

```bash
python tally_sync.py
```

It will loop forever, sleeping between cycles.  To run it as a proper Windows
service, use [NSSM](https://nssm.cc):

```bat
nssm install TallyAutoSync "python" "D:\My programmes\Tally\sync_service\tally_sync.py"
nssm set TallyAutoSync AppDirectory "D:\My programmes\Tally\sync_service"
nssm start TallyAutoSync
```

---

## Files

| File                       | Description                                         |
|----------------------------|-----------------------------------------------------|
| `tally_sync.py`            | Main sync script                                    |
| `sync_config.json`         | Your live config (create from example; not in git)  |
| `sync_config.example.json` | Config template                                     |
| `install_task.bat`         | Installs Windows Scheduled Task (run as Admin)      |
| `uninstall_task.bat`       | Removes the Scheduled Task                          |
| `run_sync_now.bat`         | One-shot manual sync for testing                    |
| `tally_sync.log`           | Rolling log file (auto-created; max 5 MB × 3 files) |

---

## Troubleshooting

| Symptom | Check |
|---------|-------|
| `Cannot import TallyODBCService` | Make sure `tally_sync.py` is in `Tally/sync_service/` next to `Tally/app/` |
| `Cannot reach backend` | Verify `backend_url` in config; check firewall; try `curl http://SERVER:3000` |
| `no rows from Tally` | Make sure TallyPrime is open, company is loaded, HTTP port 9000 is enabled |
| `backend push failed: HTTP 401` | Backend requires auth — check server logs; `sync_party_data` should not require auth |
| Scheduled task not running | Open Task Scheduler, check the Last Run Result for `TallyAutoSync` |
| Old data still showing | Check that `api_base_url` is set in `runtime_config.json` on user machines |
