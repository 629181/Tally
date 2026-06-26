"""Probe os_followup_custom_contacts.tdl v3 — test export reports."""
import urllib.request
from xml.sax.saxutils import escape
import xml.etree.ElementTree as ET

PORT = 9000
COMPANY = "Soraj Instruments & Control Enterprise ( 2024-25 )"
COMPANY_XML = escape(COMPANY)

def post(report_id, timeout=30):
    xml = f"""<ENVELOPE>
<HEADER><VERSION>1</VERSION><TALLYREQUEST>EXPORT</TALLYREQUEST>
<TYPE>Data</TYPE><ID>{report_id}</ID></HEADER>
<BODY><DESC><STATICVARIABLES>
<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
<SVCURRENTCOMPANY>{COMPANY_XML}</SVCURRENTCOMPANY>
</STATICVARIABLES></DESC></BODY></ENVELOPE>"""
    data = xml.strip().encode("utf-8")
    req = urllib.request.Request(f"http://localhost:{PORT}", data=data,
        headers={"Content-Type": "text/xml; charset=utf-8"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")

for label, rid in [
    ("Debtors report",  "OsFollowupDebtorContactRpt"),
    ("Creditors report","OsFollowupCreditorContactRpt"),
]:
    print("=" * 60)
    print(label, "->", rid)
    try:
        resp = post(rid)
        if "Unknown Request" in resp or "LINEERROR" in resp:
            print("NOT LOADED — load os_followup_custom_contacts.tdl in TallyPrime first")
            print(resp[:300])
            continue

        print(f"Size: {len(resp)} chars")
        out = f"d:\\My programmes\\Tally\\{rid}_response.xml"
        with open(out, "w", encoding="utf-8") as f:
            f.write(resp)
        print(f"Saved: {out}")

        root = ET.fromstring(resp)
        entries_with_data = []
        entries_empty = 0
        for entry in root.iter("ENTRY"):
            name = entry.findtext("LEDGERNAME", "").strip()
            text = entry.findtext("CONTACTTEXT", "").strip()
            if text:
                entries_with_data.append((name, text))
            else:
                entries_empty += 1

        print(f"  Entries with Other Contacts data : {len(entries_with_data)}")
        print(f"  Entries with no data (blank UDF) : {entries_empty}")
        if entries_with_data:
            print("\n  Sample entries with data:")
            for name, text in entries_with_data[:5]:
                print(f"    [{name}]")
                for line in text.splitlines():
                    print(f"      {line.strip()}")
        else:
            print("\n  (No contacts entered yet — fill the 'More Contacts' field in a ledger first)")
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
