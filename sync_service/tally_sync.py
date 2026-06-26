"""
Tally Auto-Sync Service
=======================

Polls the TallyPrime XML API at a regular interval and pushes outstanding data
to the central backend API via the `sync_party_data` RPC call.

Every XML request, XML tag, parsing method, and field used here exactly mirrors
what the main OS Follow-Up application does when the user clicks "Sync".

Usage
-----
Run continuously (service mode):
    python tally_sync.py

Run once then exit (useful with Windows Scheduled Task):
    python tally_sync.py --once

Custom config path:
    python tally_sync.py --config "C:/path/to/sync_config.json"

Both modes combined:
    python tally_sync.py --once --config "D:/configs/my_config.json"
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

# ── Path bootstrap: allow importing from ../app without installing the package ──
_SCRIPT_DIR = Path(__file__).resolve().parent
_APP_DIR = _SCRIPT_DIR.parent / "app"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

try:
    from odbc_service import TallyODBCService  # type: ignore[import]
except ImportError as _err:
    print(
        f"ERROR: Cannot import TallyODBCService from {_APP_DIR}/odbc_service.py\n"
        f"  Make sure this script lives inside Tally/sync_service/ (next to Tally/app/).\n"
        f"  Details: {_err}",
        file=sys.stderr,
    )
    sys.exit(1)

# ── Default file paths ─────────────────────────────────────────────────────────
DEFAULT_CONFIG_PATH = _SCRIPT_DIR / "sync_config.json"
DEFAULT_LOG_PATH = _SCRIPT_DIR / "tally_sync.log"


# ══════════════════════════════════════════════════════════════════════════════
# Sync-key builder
# Mirrors DatabaseManager._build_sync_key() in Tally/app/storage.py exactly.
# This is the identity that links a row in the DB back to its Tally source after
# a full DELETE + re-INSERT sync cycle so that follow-up notes are preserved.
# ══════════════════════════════════════════════════════════════════════════════

def _build_sync_key(row: dict[str, Any], fallback_index: int = 0) -> str:
    party_name    = str(row.get("party_name",    "") or "").strip().lower()
    invoice_number = str(row.get("invoice_number", "") or "").strip().lower()
    invoice_date  = str(row.get("invoice_date",  "") or "").strip()
    remarks       = str(row.get("payment_remarks", "") or "").strip().lower()
    pending       = f"{float(row.get('pending_amount',  0) or 0):.2f}"
    overdue       = f"{float(row.get('overdue_amount',  0) or 0):.2f}"
    key = "|".join([party_name, invoice_number, invoice_date, remarks, pending, overdue]).strip("|")
    return key or f"{party_name or 'row'}|{fallback_index}"


# ══════════════════════════════════════════════════════════════════════════════
# Backend HTTP helper
# ══════════════════════════════════════════════════════════════════════════════

def _rpc(backend_url: str, method: str, payload: dict[str, Any], timeout: float | None = None) -> Any:
    """POST to /api/storage/rpc and return the result value (raises on error)."""
    url = f"{backend_url.rstrip('/')}/api/storage/rpc"
    body = json.dumps({"method": method, "payload": payload}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        open_kwargs: dict[str, float] = {}
        if timeout is not None and timeout > 0:
            open_kwargs["timeout"] = timeout
        with urllib.request.urlopen(req, **open_kwargs) as response:
            text = response.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="ignore")
        try:
            msg = json.loads(body_text).get("error") or body_text
        except Exception:
            msg = body_text or str(exc)
        raise RuntimeError(f"HTTP {exc.code}: {msg}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cannot reach backend at {url}: {exc.reason}") from exc

    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text

    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(str(data["error"]))
    if isinstance(data, dict) and "ok" in data:
        return data.get("result")
    return data


# ══════════════════════════════════════════════════════════════════════════════
# Single-company sync
# ══════════════════════════════════════════════════════════════════════════════

def sync_company(
    company: dict[str, Any],
    backend_url: str,
    svc: TallyODBCService,
    logger: logging.Logger,
) -> bool:
    """Fetch outstandings from TallyPrime for one company and push to backend.

    Returns True on success, False if Tally returned no rows or backend push
    failed (both outcomes are logged).
    """
    name              = str(company.get("name",              "") or "").strip()
    connection_string = str(company.get("connection_string", "") or "").strip() or None
    custom_query      = str(company.get("custom_query",      "") or "").strip() or None
    outstanding_type  = str(company.get("outstanding_type",  "") or "").strip() or None

    if not name:
        logger.warning("Skipping company entry with no 'name' field in config")
        return False

    logger.info("  → %s  [type=%s]", name, outstanding_type or "All")

    # ── Fetch from TallyPrime ──────────────────────────────────────────────
    # Uses the identical XML requests + parsers as the main app's Sync button:
    #  • Bills Receivable / Bills Payable outstanding report    (build_outstanding_report_request)
    #  • Payment Followup Collection (ledger data)              (build_xml_collection_request)
    #  • Contact probe for each CONTACT_NUMBER/NAME candidate   (build_contact_probe_request)
    #  • Multi-mobile TDL report (os_followup_contacts.tdl)     (build_multi_mobile_request)
    #  • Per-party ledger OBJECT fetch for detail               (build_ledger_detail_request)
    # All XML tags parsed:
    #   PARTYNAME, PARENT, CLOSINGBALANCE, VOUCHERNUMBER, DATE, BILLREF,
    #   REFERENCE, PHONENUMBER, LEDGERMOBILE, LEDGERCONTACT, MAILINGNAME,
    #   ADDRESS, EMAIL, BILLCREDITPERIOD, DEFAULTCREDITPERIOD, BILLCL,
    #   BILLDUE, BILLOVERDUE, BILLDATE, BILLPARTY, BILLFIXED,
    #   C1NAME/C1PHONE/C1DEPT/C1EMAIL … C5*, CONTACTTEXT, LEDMULTIADDRESSLIST,
    #   and every method in CONTACT_NUMBER_METHOD_CANDIDATES /
    #   CONTACT_NAME_METHOD_CANDIDATES via the probe loop.
    rows, message = svc._fetch_outstandings_via_http(
        name,
        connection_string,
        custom_query,
        outstanding_type,
    )

    if not rows:
        logger.warning("  ✗ %s — no rows from Tally: %s", name, message)
        return False

    # ── Stamp sync_key (same algorithm as DatabaseManager._build_sync_key) ──
    used_keys: dict[str, int] = {}
    for idx, row in enumerate(rows):
        row["company_name"] = name
        sk = _build_sync_key(row, idx)
        dup_count = used_keys.get(sk, 0)
        used_keys[sk] = dup_count + 1
        if dup_count:
            sk = f"{sk}|dup-{dup_count}"
        row["sync_key"] = sk

    # ── Push to backend ────────────────────────────────────────────────────
    try:
        count = _rpc(backend_url, "sync_party_data", {"company_name": name, "rows": rows})
        logger.info("  ✓ %s — %d rows pushed (%s returned by backend). %s",
                    name, len(rows), count, message)
        return True
    except Exception as exc:
        logger.error("  ✗ %s — backend push failed: %s", name, exc)
        return False


# ══════════════════════════════════════════════════════════════════════════════
# Main sync loop
# ══════════════════════════════════════════════════════════════════════════════

def run_sync(config: dict[str, Any], once: bool, logger: logging.Logger) -> None:
    backend_url: str = str(config.get("backend_url", "") or "").strip()
    if not backend_url:
        logger.error("'backend_url' is not set in sync_config.json — cannot push data.")
        sys.exit(1)

    interval: int = max(int(config.get("sync_interval_seconds", 300)), 30)
    companies: list[dict[str, Any]] = config.get("companies", [])

    if not companies:
        logger.warning("No companies defined in sync_config.json. Nothing to sync.")
        return

    svc = TallyODBCService()

    logger.info(
        "Tally Auto-Sync started | backend=%s | companies=%d | interval=%ds",
        backend_url, len(companies), interval,
    )

    while True:
        run_start = datetime.now()
        logger.info("══ Sync run @ %s ══", run_start.strftime("%Y-%m-%d %H:%M:%S"))

        ok_count = 0
        for company in companies:
            try:
                if sync_company(company, backend_url, svc, logger):
                    ok_count += 1
            except Exception as exc:
                logger.exception("Unexpected error syncing '%s': %s",
                                 company.get("name", "?"), exc)

        elapsed = (datetime.now() - run_start).total_seconds()
        logger.info(
            "══ Done: %d/%d companies synced in %.1fs ══",
            ok_count, len(companies), elapsed,
        )

        if once:
            break

        sleep_secs = max(interval - elapsed, 5.0)
        logger.info("Next sync in %.0f s  (Ctrl+C to stop)", sleep_secs)
        time.sleep(sleep_secs)


# ══════════════════════════════════════════════════════════════════════════════
# Logging setup
# ══════════════════════════════════════════════════════════════════════════════

def _setup_logging(log_path: str, level_name: str) -> logging.Logger:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logger = logging.getLogger("tally_sync")
    logger.setLevel(level)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-5s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler (stdout so NSSM / schtasks can capture it)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # Rotating file handler: max 5 MB, keep 3 backups
    if log_path:
        try:
            Path(log_path).parent.mkdir(parents=True, exist_ok=True)
            fh = RotatingFileHandler(
                log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            fh.setFormatter(fmt)
            logger.addHandler(fh)
        except Exception as exc:
            logger.warning("Could not open log file %s: %s", log_path, exc)

    return logger


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Tally Auto-Sync Service — pushes TallyPrime outstanding data to the central backend.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH),
        metavar="PATH",
        help=f"Path to sync_config.json (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single sync cycle then exit (for use with Windows Scheduled Task).",
    )
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.exists():
        print(
            f"ERROR: Config file not found: {config_path}\n"
            f"  Copy sync_config.example.json to sync_config.json, fill in your settings, then retry.",
            file=sys.stderr,
        )
        sys.exit(1)

    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)

    log_path  = str(config.get("log_file",  "") or DEFAULT_LOG_PATH)
    log_level = str(config.get("log_level", "INFO"))
    logger = _setup_logging(log_path, log_level)

    try:
        run_sync(config, once=args.once, logger=logger)
    except KeyboardInterrupt:
        logger.info("Interrupted by user. Tally Auto-Sync stopped.")


if __name__ == "__main__":
    main()
