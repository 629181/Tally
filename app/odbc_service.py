from __future__ import annotations

import re
import socket
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime
from typing import Any
from xml.sax.saxutils import escape


class DemoDataFactory:
    @staticmethod
    def sample_outstandings(company_name: str) -> list[dict[str, Any]]:
        return [
            {
                "company_name": company_name,
                "party_name": "Vaibhav Dodiya",
                "followup_by": "Vaibhav",
                "contact_person": "VJ Dodiya",
                "mobile_no": "9825233074",
                "email": "vaibhav@example.com",
                "invoice_number": "INV-001",
                "invoice_date": "2026-04-01",
                "salesperson": "VAIBHAV",
                "today_receipt": 8000.0,
                "pending_amount": 373341.0,
                "overdue_amount": 620191.0,
                "overdue_days": 12,
                "payment_remarks": "Regular payment expected.",
                "followup_remarks": "Customer asked for a callback.",
                "next_followup_date": "",
                "next_followup_time": "",
                "status": "Pending",
            },
            {
                "company_name": company_name,
                "party_name": "Apple Pvt Ltd",
                "followup_by": "Saumya",
                "contact_person": "Vaibhav",
                "mobile_no": "9825233074",
                "email": "accounts@apple-demo.in",
                "invoice_number": "INV-002",
                "invoice_date": "2026-04-02",
                "salesperson": "SAUMYA",
                "today_receipt": 0.0,
                "pending_amount": 478187.20,
                "overdue_amount": 244076.20,
                "overdue_days": 7,
                "payment_remarks": "Today clear payment expected.",
                "followup_remarks": "Spoke with accounts team.",
                "next_followup_date": "",
                "next_followup_time": "",
                "status": "Pending",
            },
            {
                "company_name": company_name,
                "party_name": "VIYAN SOFTWARE SOLUTIONS",
                "followup_by": "Viyan",
                "contact_person": "Vaibhav",
                "mobile_no": "9825233074",
                "email": "support@viyan-demo.in",
                "invoice_number": "INV-003",
                "invoice_date": "2026-04-03",
                "salesperson": "VIYAN",
                "today_receipt": 0.0,
                "pending_amount": 24189.24,
                "overdue_amount": 24189.24,
                "overdue_days": 4,
                "payment_remarks": "Not available today.",
                "followup_remarks": "Call again after 3 PM.",
                "next_followup_date": "",
                "next_followup_time": "",
                "status": "Pending",
            },
            {
                "company_name": company_name,
                "party_name": "Tallywebsolutions",
                "followup_by": "Viyan",
                "contact_person": "Vaibhav Dodiya",
                "mobile_no": "9825233074",
                "email": "billing@tallywebsolutions.in",
                "invoice_number": "INV-004",
                "invoice_date": "2026-04-04",
                "salesperson": "VIYAN",
                "today_receipt": 15000.0,
                "pending_amount": 122697.36,
                "overdue_amount": 214497.36,
                "overdue_days": 9,
                "payment_remarks": "Payment discussion scheduled.",
                "followup_remarks": "Call today evening.",
                "next_followup_date": "",
                "next_followup_time": "",
                "status": "Pending",
            },
            {
                "company_name": company_name,
                "party_name": "SAUMYA INFOTECH",
                "followup_by": "Viyan",
                "contact_person": "VAIBHAV DODIYA",
                "mobile_no": "9825233074",
                "email": "info@saumya-demo.in",
                "invoice_number": "INV-005",
                "invoice_date": "2026-04-05",
                "salesperson": "VIYAN",
                "today_receipt": 0.0,
                "pending_amount": 543011.0,
                "overdue_amount": 529861.0,
                "overdue_days": 15,
                "payment_remarks": "High-priority recovery.",
                "followup_remarks": "Call today for payment.",
                "next_followup_date": "",
                "next_followup_time": "",
                "status": "Pending",
            },
        ]


class TallyODBCService:
    DEFAULT_QUERY = "SELECT $Name, $ClosingBalance, $Parent FROM Ledger"
    DEFAULT_PORT = 9000
    DEFAULT_LEDGER_GROUPS = [
        "Sundry Debtors",
        "Sundry Creditors",
    ]
    EXCLUDED_PARENT_GROUPS = {
        "sales accounts",
        "purchase accounts",
        "duties & taxes",
        "direct expenses",
        "indirect expenses",
        "direct incomes",
        "indirect incomes",
        "bank accounts",
        "cash-in-hand",
        "capital account",
        "fixed assets",
        "investments",
    }
    EXCLUDED_LEDGER_NAME_FRAGMENTS = [
        "profit & loss",
        "profit and loss",
        "cgst",
        "sgst",
        "igst",
        "utgst",
        "cess",
        "round off",
    ]
    CONTACT_NUMBER_METHOD_CANDIDATES = [
        "PrimaryMobileNo",
        "LedgerMobile",
        "PhoneNumber",
        "MobileNo",
        "MobileNumber",
        "Phone",
        "PhoneNo",
        "LedgerPhone",
        "ContactNo",
        "PrimaryMobileNo1",
        "PrimaryMobileNo2",
        "PrimaryMobileNo3",
        "PrimaryMobileNo4",
        "PrimaryMobileNo5",
        "LedgerMobile1",
        "LedgerMobile2",
        "LedgerMobile3",
        "LedgerMobile4",
        "LedgerMobile5",
        "MobileNo1",
        "MobileNo2",
        "MobileNo3",
        "MobileNo4",
        "MobileNo5",
        "PhoneNumber1",
        "PhoneNumber2",
        "PhoneNumber3",
        "PhoneNumber4",
        "PhoneNumber5",
        "ContactNo1",
        "ContactNo2",
        "ContactNo3",
        "ContactNo4",
        "ContactNo5",
    ]
    CONTACT_NAME_METHOD_CANDIDATES = [
        "LedgerContact",
        "ContactPerson",
        "ContactName",
        "Contact",
        "LedgerContact1",
        "LedgerContact2",
        "LedgerContact3",
        "LedgerContact4",
        "LedgerContact5",
        "ContactPerson1",
        "ContactPerson2",
        "ContactPerson3",
        "ContactPerson4",
        "ContactPerson5",
        "ContactName1",
        "ContactName2",
        "ContactName3",
        "ContactName4",
        "ContactName5",
        "Contact1",
        "Contact2",
        "Contact3",
        "Contact4",
        "Contact5",
    ]
    CONTACT_METHOD_CANDIDATES = CONTACT_NUMBER_METHOD_CANDIDATES

    @classmethod
    def build_outstanding_report_request(cls, company_name: str, outstanding_type: str = "Receivables") -> str:
        safe_company = escape(company_name or "")
        report_name = "Bills Payable" if str(outstanding_type or "").strip().casefold().startswith("pay") else "Bills Receivable"
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>DATA</TYPE>
                <ID>{report_name}</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def build_company_list_request(cls) -> str:
        return """
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>COLLECTION</TYPE>
                <ID>List of Companies</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                    </STATICVARIABLES>
                    <TDL>
                        <TDLMESSAGE>
                            <COLLECTION NAME="List of Companies">
                                <TYPE>Company</TYPE>
                                <FETCH>Name,BasicCompanyName</FETCH>
                            </COLLECTION>
                        </TDLMESSAGE>
                    </TDL>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def build_xml_collection_request(cls, company_name: str, group_name: str = "Sundry Debtors") -> str:
        safe_company = escape(company_name or "")
        safe_group = escape(group_name or "Sundry Debtors")
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>DATA</TYPE>
                <ID>Payment Followup Report</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                    <TDL>
                        <TDLMESSAGE>
                            <REPORT NAME="Payment Followup Report">
                                <FORMS>Payment Followup Form</FORMS>
                            </REPORT>
                            <FORM NAME="Payment Followup Form">
                                <TOPPARTS>Payment Followup Part</TOPPARTS>
                            </FORM>
                            <PART NAME="Payment Followup Part">
                                <TOPLINES>Payment Followup Line</TOPLINES>
                                <REPEAT>Payment Followup Line : Payment Followup Collection</REPEAT>
                                <SCROLLED>Vertical</SCROLLED>
                            </PART>
                            <LINE NAME="Payment Followup Line">
                                <LEFTFIELDS>PartyNameFld,InvoiceNoFld,InvoiceDateFld,ParentFld,ClosingFld</LEFTFIELDS>
                            </LINE>
                            <FIELD NAME="PartyNameFld">
                                <SET>$Name</SET>
                                <XMLTAG>PARTYNAME</XMLTAG>
                            </FIELD>
                            <FIELD NAME="InvoiceNoFld">
                                <SET>$VoucherNumber</SET>
                                <XMLTAG>VOUCHERNUMBER</XMLTAG>
                            </FIELD>
                            <FIELD NAME="InvoiceDateFld">
                                <SET>$Date</SET>
                                <XMLTAG>DATE</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ParentFld">
                                <SET>$Parent</SET>
                                <XMLTAG>PARENT</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ClosingFld">
                                <SET>$ClosingBalance</SET>
                                <XMLTAG>CLOSINGBALANCE</XMLTAG>
                            </FIELD>
                            <COLLECTION NAME="Payment Followup Collection">
                                <TYPE>Ledger</TYPE>
                                <CHILDOF>{safe_group}</CHILDOF>
                                <BELONGSTO>Yes</BELONGSTO>
                                <FETCH>Name,Parent,ClosingBalance,VoucherNumber,Date,BillDate,Reference,BillRef,BillReference</FETCH>
                            </COLLECTION>
                        </TDLMESSAGE>
                    </TDL>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def build_billwise_collection_request(cls, company_name: str, group_name: str = "Sundry Debtors") -> str:
        safe_company = escape(company_name or "")
        safe_group = escape(group_name or "Sundry Debtors")
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>COLLECTION</TYPE>
                <ID>DebtorBillRows</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                    <TDL>
                        <TDLMESSAGE>
                            <COLLECTION NAME="DebtorBillRows">
                                <TYPE>Ledger</TYPE>
                                <CHILDOF>{safe_group}</CHILDOF>
                                <BELONGSTO>Yes</BELONGSTO>
                                <FETCH>Name,Parent,ClosingBalance,BillAllocations.*,BillwiseDetails.*</FETCH>
                                <WALK>BillAllocations</WALK>
                                <COMPUTE>PARTYNAME : $..Name</COMPUTE>
                                <COMPUTE>PARENT : $..Parent</COMPUTE>
                                <COMPUTE>BILLREF : $Name</COMPUTE>
                                <COMPUTE>DATE : $BillDate</COMPUTE>
                                <COMPUTE>AMOUNT : $$Abs:$Amount</COMPUTE>
                                <COMPUTE>OUTSTANDING : $$Abs:$OpeningBalance</COMPUTE>
                            </COLLECTION>
                        </TDLMESSAGE>
                    </TDL>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def build_multi_mobile_request(cls, company_name: str, group_name: str = "Sundry Debtors") -> str:
        """Call the pre-loaded TDL report (os_followup_contacts.tdl must be loaded in TallyPrime).
        Falls back gracefully if TDL not loaded — returns empty so sync continues."""
        safe_company = escape(company_name or "")
        # Debtor or Creditor report name from the TDL file
        is_creditor = "creditor" in str(group_name or "").lower()
        report_id = "OsFollowupCreditorContactRpt" if is_creditor else "OsFollowupDebtorContactRpt"
        return f"""<ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>Data</TYPE>
                <ID>{report_id}</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                </DESC>
            </BODY>
        </ENVELOPE>""".strip()

    @classmethod
    def parse_multi_mobile_map(cls, xml_text: str) -> dict[str, str]:
        """Parse OsFollowupDebtorContactRpt / OsFollowupCreditorContactRpt XML.

        Supports three ENTRY formats (newest first):
        1. C1NAME/C1PHONE/C1DEPT/C1EMAIL … C5*  — structured 5-slot format (current TDL)
        2. CONTACTTEXT                        — legacy free-text multi-line format (TDL v3)
        3. CONTACTNAME/CONTACTPHONE           — legacy single-contact format (old TDL)

        Returns {party_name -> 'Name   Phone   Department   Email'} line-wise (empty slots skipped).
        """
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return {}

        result: dict[str, list[str]] = {}

        for entry in root.iter("ENTRY"):
            ledger_name = ""
            contact_name = ""
            phone = ""
            contact_text = ""
            # slots[1..5] = {"name": ..., "phone": ..., "dept": ..., "email": ...}
            slots: dict[str, dict[str, str]] = {}

            for child in entry:
                tag = child.tag.upper()
                val = (child.text or "").strip()
                # always capture ledger name even if blank (handled below)
                if tag == "LEDGERNAME":
                    ledger_name = val
                    continue
                if not val:
                    continue
                if tag == "CONTACTNAME":
                    contact_name = val
                elif tag == "CONTACTPHONE":
                    digits = re.sub(r"[^\d+]", "", val)
                    if len(digits) >= 7:
                        phone = digits
                elif tag == "CONTACTTEXT":
                    contact_text = val
                else:
                    match = re.match(r"^C(\d)(NAME|PHONE|PHON|DEPT|EMAIL)$", tag)
                    if not match:
                        continue
                    slot, suffix = match.groups()
                    key_map = {
                        "NAME": "name",
                        "PHONE": "phone",
                        "PHON": "phone",
                        "DEPT": "dept",
                        "EMAIL": "email",
                    }
                    slots.setdefault(slot, {})[key_map[suffix]] = val

            if not ledger_name:
                continue

            result.setdefault(ledger_name, [])

            # Format 1: structured 5-slot (current)
            if slots:
                for slot_key in sorted(slots.keys()):
                    s = slots[slot_key]
                    name = s.get("name", "").strip()
                    ph = s.get("phone", "").strip()
                    dept = s.get("dept", "").strip()
                    email = s.get("email", "").strip()
                    if name or ph or dept or email:
                        line = "   ".join([name, ph, dept, email]).strip()
                        if line not in result[ledger_name]:
                            result[ledger_name].append(line)
                continue

            # Format 2: legacy CONTACTTEXT multi-line
            if contact_text:
                for raw_line in str(contact_text).splitlines():
                    line = raw_line.strip()
                    if line and line not in result[ledger_name]:
                        result[ledger_name].append(line)
                continue

            # Format 3: legacy CONTACTNAME / CONTACTPHONE
            entry_str = (
                f"{contact_name}   {phone}".strip()
                if (contact_name and phone)
                else (contact_name or phone)
            )
            if entry_str and entry_str not in result[ledger_name]:
                result[ledger_name].append(entry_str)

        return {k: "\n".join(v) for k, v in result.items() if v}

    def _fetch_multi_mobile_map(self, company_name: str, connection_value: str | None = None, group_name: str = "Sundry Debtors") -> dict[str, str]:
        try:
            xml_text = self._post_xml_request(
                self.build_multi_mobile_request(company_name, group_name),
                connection_value,
            )
            return self.parse_multi_mobile_map(xml_text)
        except Exception:
            return {}

    @classmethod
    def build_contact_probe_request(cls, company_name: str, method_name: str, group_name: str = "Sundry Debtors") -> str:
        safe_company = escape(company_name or "")
        safe_method = escape(method_name)
        safe_group = escape(group_name or "Sundry Debtors")
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>DATA</TYPE>
                <ID>Contact Probe</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                    <TDL>
                        <TDLMESSAGE>
                            <REPORT NAME="Contact Probe"><FORMS>Contact Probe</FORMS></REPORT>
                            <FORM NAME="Contact Probe"><TOPPARTS>Contact Probe</TOPPARTS></FORM>
                            <PART NAME="Contact Probe">
                                <TOPLINES>Contact Probe</TOPLINES>
                                <REPEAT>Contact Probe : Contact Probe Collection</REPEAT>
                            </PART>
                            <LINE NAME="Contact Probe"><LEFTFIELDS>PartyFld,ContactFld</LEFTFIELDS></LINE>
                            <FIELD NAME="PartyFld"><SET>$Name</SET><XMLTAG>PARTYNAME</XMLTAG></FIELD>
                            <FIELD NAME="ContactFld"><SET>${safe_method}</SET><XMLTAG>CONTACTVALUE</XMLTAG></FIELD>
                            <COLLECTION NAME="Contact Probe Collection">
                                <TYPE>Ledger</TYPE>
                                <CHILDOF>{safe_group}</CHILDOF>
                                <BELONGSTO>Yes</BELONGSTO>
                                <FETCH>Name,{safe_method}</FETCH>
                            </COLLECTION>
                        </TDLMESSAGE>
                    </TDL>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def build_ledger_detail_request(cls, company_name: str, party_name: str) -> str:
        safe_company = escape(company_name or "")
        safe_party = escape(party_name or "")
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>OBJECT</TYPE>
                <SUBTYPE>Ledger</SUBTYPE>
                <ID TYPE="Name">{safe_party}</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                    <FETCHLIST>
                        <FETCH>Name</FETCH>
                        <FETCH>Parent</FETCH>
                        <FETCH>MailingName</FETCH>
                        <FETCH>ContactPerson</FETCH>
                        <FETCH>Contact</FETCH>
                        <FETCH>ContactName</FETCH>
                        <FETCH>LedgerContact</FETCH>
                        <FETCH>Address</FETCH>
                        <FETCH>PhoneNumber</FETCH>
                        <FETCH>MobileNo</FETCH>
                        <FETCH>PrimaryMobileNo</FETCH>
                        <FETCH>LedgerMobile</FETCH>
                        <FETCH>Email</FETCH>
                        <FETCH>VoucherNumber</FETCH>
                        <FETCH>Date</FETCH>
                        <FETCH>BillDate</FETCH>
                        <FETCH>BillRef</FETCH>
                        <FETCH>BillReference</FETCH>
                        <FETCH>Reference</FETCH>
                        <FETCH>DefaultCreditPeriod</FETCH>
                        <FETCH>CreditPeriod</FETCH>
                        <FETCH>BillCreditPeriod</FETCH>
                        <FETCH>LedMultiAddressList.Name</FETCH>
                        <FETCH>LedMultiAddressList.MobilePhone</FETCH>
                        <FETCH>LedMultiAddressList.PhoneNumber</FETCH>
                        <FETCH>LedMultiAddressList.Phone</FETCH>
                    </FETCHLIST>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def build_company_profile_request(cls, company_name: str) -> str:
        safe_company = escape(company_name or "")
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>OBJECT</TYPE>
                <SUBTYPE>Company</SUBTYPE>
                <ID TYPE="Name">{safe_company}</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                    </STATICVARIABLES>
                    <FETCHLIST>
                        <FETCH>Name</FETCH>
                        <FETCH>MailingName</FETCH>
                        <FETCH>Address</FETCH>
                        <FETCH>Email</FETCH>
                        <FETCH>EmailID</FETCH>
                        <FETCH>Phone</FETCH>
                        <FETCH>PhoneNo</FETCH>
                        <FETCH>PhoneNumber</FETCH>
                        <FETCH>Telephone</FETCH>
                        <FETCH>TelephoneNo</FETCH>
                        <FETCH>MobileNo</FETCH>
                        <FETCH>PrimaryMobileNo</FETCH>
                        <FETCH>ContactNo</FETCH>
                    </FETCHLIST>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @staticmethod
    def _normalize_column(name: str) -> str:
        return str(name).replace("$", "").replace(" ", "_").strip().lower()

    @staticmethod
    def _safe_float(value: Any) -> float:
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        cleaned = re.sub(r"[^0-9.\-]", "", str(value))
        try:
            return float(cleaned) if cleaned else 0.0
        except ValueError:
            return 0.0

    @staticmethod
    def _split_display_values(value: str | None, numbers_only: bool = False) -> list[str]:
        raw = str(value or "").strip()
        if not raw:
            return []

        separator_pattern = r"[\r\n,;|/]+" if numbers_only else r"[\r\n,;|]+"
        parts = [item.strip() for item in re.split(separator_pattern, raw) if item.strip()]
        if not parts:
            parts = [raw]

        cleaned_values: list[str] = []
        for part in parts:
            cleaned = re.sub(r"[^0-9+,\- ]", "", part).strip() if numbers_only else part.strip(" ,")
            if cleaned and cleaned not in cleaned_values:
                cleaned_values.append(cleaned)
        return cleaned_values

    @classmethod
    def _clean_contact_value(cls, value: str | None) -> str:
        return "\n".join(cls._split_display_values(value, numbers_only=True))

    @classmethod
    def _clean_contact_name(cls, value: str | None) -> str:
        return "\n".join(cls._split_display_values(value, numbers_only=False))

    @classmethod
    def _merge_display_list(cls, existing: str | None, incoming: str | None, numbers_only: bool = False) -> str:
        values: list[str] = []
        for raw in (existing, incoming):
            for item in cls._split_display_values(raw, numbers_only=numbers_only):
                if item not in values:
                    values.append(item)
        return "\n".join(values)

    @staticmethod
    def _clean_address_value(value: str | None) -> str:
        if not value:
            return ""
        parts = [item.strip(" ,") for item in re.split(r"[\r\n]+", str(value)) if item.strip(" ,")]
        return ", ".join(parts)

    @staticmethod
    def _merge_text_values(existing: str | None, incoming: str | None) -> str:
        values: list[str] = []
        for raw in (existing, incoming):
            for item in str(raw or "").split(","):
                cleaned = item.strip()
                if cleaned and cleaned not in values:
                    values.append(cleaned)
        return ", ".join(values)

    @staticmethod
    def _normalize_tally_date(value: str | None) -> str:
        raw = str(value or "").strip()
        if not raw:
            return ""
        for fmt in ("%Y%m%d", "%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        digits = re.sub(r"[^0-9]", "", raw)
        if len(digits) == 8:
            try:
                return datetime.strptime(digits, "%Y%m%d").strftime("%Y-%m-%d")
            except ValueError:
                pass
        return raw

    @staticmethod
    def _format_tally_date(value: date | None) -> str:
        target = value or date.today()
        return target.strftime("%Y%m%d")

    @staticmethod
    def _calculate_overdue_days(due_date_value: str | None) -> int:
        normalized = TallyODBCService._normalize_tally_date(due_date_value)
        if not normalized:
            return 0
        try:
            due_date = datetime.strptime(normalized, "%Y-%m-%d").date()
        except ValueError:
            return 0
        return max((date.today() - due_date).days, 0)

    @staticmethod
    def _extract_overdue_days(value: Any) -> int:
        raw = str(value or "").strip()
        if not raw:
            return 0
        if "today" in raw.casefold():
            return 0
        match = re.search(r"(-?\d+)", raw)
        if match and ("day" in raw.casefold() or any(ch.isalpha() for ch in raw)):
            return max(int(match.group(1)), 0)
        return 0

    @staticmethod
    def _derive_overdue_amount(pending_amount: float | int, overdue_days: int) -> float:
        pending_value = abs(float(pending_amount or 0))
        return pending_value if int(overdue_days or 0) > 0 and pending_value > 0 else 0.0

    @classmethod
    def _resolve_overdue_fields(
        cls,
        pending_amount: float | int,
        due_date_value: str | None = None,
        overdue_days: int = 0,
        reported_overdue_amount: float | int = 0,
    ) -> tuple[int, float]:
        explicit_days = max(int(overdue_days or 0), 0)
        computed_days = cls._calculate_overdue_days(due_date_value)
        resolved_days = explicit_days if explicit_days > 0 else computed_days
        resolved_amount = cls._derive_overdue_amount(pending_amount, resolved_days)

        if resolved_days <= 0 and resolved_amount <= 0:
            return 0, 0.0
        return resolved_days, resolved_amount

    @classmethod
    def _should_include_ledger(cls, name: str, parent: str) -> bool:
        normalized_name = (name or "").strip().casefold()
        normalized_parent = (parent or "").strip().casefold()

        if not normalized_name:
            return False
        if normalized_parent in cls.EXCLUDED_PARENT_GROUPS:
            return False
        if any(fragment in normalized_name for fragment in cls.EXCLUDED_LEDGER_NAME_FRAGMENTS):
            return False
        return True

    @staticmethod
    def get_available_drivers() -> list[str]:
        try:
            import pyodbc

            return list(pyodbc.drivers())
        except Exception:
            return []

    @classmethod
    def build_default_connection_string(cls, port: int = DEFAULT_PORT) -> str:
        return f"http://localhost:{port}"

    @classmethod
    def _extract_port(cls, connection_value: str | None) -> int:
        raw = (connection_value or "").strip()
        if not raw:
            return cls.DEFAULT_PORT
        if raw.isdigit():
            return int(raw)
        match = re.search(r"(?i)port\s*=\s*(\d+)", raw)
        if match:
            return int(match.group(1))
        match = re.search(r":(\d+)", raw)
        if match:
            return int(match.group(1))
        return cls.DEFAULT_PORT

    @classmethod
    def _extract_base_url(cls, connection_value: str | None) -> str:
        raw = (connection_value or "").strip()
        if not raw:
            return f"http://localhost:{cls.DEFAULT_PORT}"

        if raw.lower().startswith("http://") or raw.lower().startswith("https://"):
            parsed = urllib.parse.urlparse(raw)
        elif raw.isdigit() or re.search(r"(?i)port\s*=\s*\d+", raw):
            return f"http://localhost:{cls._extract_port(raw)}"
        else:
            parsed = urllib.parse.urlparse(f"http://{raw}")

        host = parsed.hostname
        if not host:
            return f"http://localhost:{cls._extract_port(raw)}"

        port = parsed.port or cls._extract_port(raw)
        path = parsed.path or ""
        normalized = urllib.parse.urlunparse(
            (
                parsed.scheme or "http",
                f"{host}:{port}",
                path,
                "",
                parsed.query,
                "",
            )
        )
        return normalized.rstrip("/")

    @classmethod
    def get_connection_base_url(cls, connection_value: str | None) -> str:
        return cls._extract_base_url(connection_value)

    @classmethod
    def _describe_connection_target(cls, connection_value: str | None) -> str:
        base_url = cls._extract_base_url(connection_value)
        parsed = urllib.parse.urlparse(base_url)
        host = parsed.hostname or "localhost"
        port = parsed.port or cls._extract_port(connection_value)
        return f"{host}:{port}"

    @staticmethod
    def _looks_like_loopback(host: str) -> bool:
        token = str(host or "").strip().casefold()
        return token in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or token.startswith("127.")

    @classmethod
    def _host_resolves_to_this_machine(cls, host: str) -> bool:
        candidate = str(host or "").strip()
        if not candidate:
            return False
        if cls._looks_like_loopback(candidate):
            return True

        candidate_cf = candidate.casefold()
        try:
            local_names = {
                socket.gethostname().casefold(),
                socket.getfqdn().casefold(),
            }
            if candidate_cf in local_names:
                return True
        except Exception:
            pass

        try:
            local_ips = {"127.0.0.1", "::1", "0.0.0.0"}
            for name in {socket.gethostname(), socket.getfqdn()}:
                if not name:
                    continue
                try:
                    _, _, addresses = socket.gethostbyname_ex(name)
                    for address in addresses:
                        if address:
                            local_ips.add(address)
                except Exception:
                    continue
            try:
                localhost_name = socket.gethostname() or "localhost"
                for info in socket.getaddrinfo(localhost_name, None):
                    addr = info[4][0]
                    if addr:
                        local_ips.add(addr)
            except Exception:
                pass
            return candidate in local_ips
        except Exception:
            return False

    @classmethod
    def _candidate_base_urls(cls, connection_value: str | None) -> list[str]:
        primary = cls._extract_base_url(connection_value)
        parsed = urllib.parse.urlparse(primary)
        host = parsed.hostname or ""
        if cls._looks_like_loopback(host) or not cls._host_resolves_to_this_machine(host):
            return [primary]

        localhost_url = urllib.parse.urlunparse(
            (
                parsed.scheme or "http",
                f"localhost:{parsed.port or cls.DEFAULT_PORT}",
                parsed.path or "",
                "",
                parsed.query,
                "",
            )
        ).rstrip("/")
        if localhost_url == primary:
            return [primary]
        return [primary, localhost_url]

    @classmethod
    def _describe_base_url_target(cls, base_url: str) -> str:
        parsed = urllib.parse.urlparse(base_url)
        host = parsed.hostname or "localhost"
        port = parsed.port or cls.DEFAULT_PORT
        return f"{host}:{port}"

    @classmethod
    def describe_connection_target(cls, connection_value: str | None) -> str:
        return cls._describe_connection_target(connection_value)

    @staticmethod
    def _infer_outstanding_type(parent: str | None) -> str:
        normalized_parent = str(parent or "").strip().casefold()
        if "creditor" in normalized_parent or "payable" in normalized_parent:
            return "Payables"
        return "Receivables"

    @classmethod
    def _resolve_target_groups(cls, custom_query: str | None = None, outstanding_type: str | None = None) -> list[str]:
        raw = (custom_query or "").strip()
        normalized_type = str(outstanding_type or "").strip().casefold()
        default_groups = cls.DEFAULT_LEDGER_GROUPS.copy()
        if "receivable" in normalized_type:
            default_groups = ["Sundry Debtors"]
        elif "payable" in normalized_type:
            default_groups = ["Sundry Creditors"]

        if not raw or "<ENVELOPE" in raw.upper():
            return default_groups
        groups = [item.strip() for item in re.split(r"[,;|\n]+", raw) if item.strip()]
        return groups or default_groups

    def _post_xml_request(self, xml_request: str, connection_value: str | None = None, timeout: float | None = None) -> str:
        last_error: Exception | None = None
        urlopen_kwargs: dict[str, float] = {}
        if timeout is not None:
            urlopen_kwargs["timeout"] = timeout

        for base_url in self._candidate_base_urls(connection_value):
            request = urllib.request.Request(
                base_url,
                data=xml_request.encode("utf-8"),
                headers={"Content-Type": "text/xml; charset=utf-8"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, **urlopen_kwargs) as response:
                    return response.read().decode("utf-8", errors="ignore")
            except Exception as exc:
                last_error = exc
                continue

        if last_error:
            raise last_error
        raise RuntimeError("Failed to send XML request to Tally server.")

    @classmethod
    def parse_tally_xml_rows(cls, xml_text: str, company_name: str) -> list[dict[str, Any]]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        record_map: dict[tuple[str, str], dict[str, Any]] = {}

        def append_record(values: dict[str, str]) -> None:
            name = values.get("PARTYNAME") or values.get("NAME") or values.get("DSPDISPNAME")
            closing = (
                values.get("CLOSINGBALANCE")
                or values.get("OUTSTANDING")
                or values.get("OPENINGBALANCE")
                or values.get("AMOUNT")
                or values.get("CLOSINGBAL")
                or "0"
            )
            parent = values.get("PARENT") or "Sundry Debtors"
            mobile_no = cls._clean_contact_value(
                values.get("MOBILENO")
                or values.get("LEDGERMOBILE")
                or values.get("PRIMARYMOBILENO")
                or values.get("PHONENUMBER")
                or values.get("LEDGERPHONE")
                or values.get("CONTACTVALUE")
                or values.get("PHONE")
                or values.get("PHONE_NO")
            )
            address = cls._clean_address_value(
                values.get("ADDRESS")
                or values.get("MAILINGADDRESS")
                or values.get("ADDRESSVALUE")
                or ""
            )
            contact_person = cls._clean_contact_name(
                values.get("LEDGERCONTACT")
                or values.get("CONTACTPERSON")
                or values.get("CONTACTNAME")
                or values.get("CONTACT")
                or ""
            )
            email = values.get("EMAIL") or ""
            invoice_number = (
                values.get("VOUCHERNUMBER")
                or values.get("INVOICENUMBER")
                or values.get("BILLREF")
                or values.get("BILLREFERENCE")
                or values.get("REFERENCE")
                or values.get("REF")
                or ""
            )
            invoice_date = cls._normalize_tally_date(
                values.get("INVOICEDATE")
                or values.get("BILLDATE")
                or values.get("DATE")
                or ""
            )
            due_date = cls._normalize_tally_date(values.get("DUEDATE") or values.get("BILLDUE") or "")
            credit_period = (
                values.get("DEFAULTCREDITPERIOD")
                or values.get("CREDITPERIOD")
                or values.get("BILLCREDITPERIOD")
                or ""
            )
            overdue_days = cls._extract_overdue_days(values.get("OVERDUEDAYS") or values.get("BILLOVERDUE") or "")
            if str(invoice_number).strip().casefold() == str(name).strip().casefold():
                invoice_number = ""

            if not name:
                return
            if not cls._should_include_ledger(name, parent):
                return

            pending = abs(cls._safe_float(closing))
            resolved_overdue_days, resolved_overdue_amount = cls._resolve_overdue_fields(pending, due_date, overdue_days)
            marker = (
                str(name).strip().casefold(),
                str(parent).strip().casefold(),
                str(invoice_number).strip().casefold(),
                str(invoice_date).strip(),
            )
            existing = record_map.get(marker)
            if existing:
                existing["mobile_no"] = cls._merge_display_list(existing.get("mobile_no", ""), mobile_no, numbers_only=True)
                existing["address"] = existing.get("address") or address
                existing["email"] = existing.get("email") or email
                existing["contact_person"] = cls._merge_display_list(existing.get("contact_person", ""), contact_person)
                existing["invoice_number"] = cls._merge_text_values(existing.get("invoice_number", ""), invoice_number)
                existing["invoice_date"] = cls._merge_text_values(existing.get("invoice_date", ""), invoice_date)
                existing["due_date"] = cls._merge_text_values(existing.get("due_date", ""), due_date)
                existing["credit_period"] = existing.get("credit_period") or credit_period
                existing["pending_amount"] = max(float(existing.get("pending_amount", 0) or 0), pending)
                existing["overdue_amount"] = max(float(existing.get("overdue_amount", 0) or 0), resolved_overdue_amount)
                existing["overdue_days"] = max(int(existing.get("overdue_days", 0) or 0), resolved_overdue_days)
                return

            record_map[marker] = {
                "company_name": company_name,
                "party_name": name,
                "outstanding_type": cls._infer_outstanding_type(parent),
                "invoice_number": invoice_number,
                "invoice_date": invoice_date,
                "due_date": due_date,
                "credit_period": credit_period,
                "followup_by": "",
                "contact_person": contact_person,
                "mobile_no": mobile_no,
                "address": address,
                "email": email,
                "salesperson": "",
                "today_receipt": 0.0,
                "pending_amount": pending,
                "overdue_amount": resolved_overdue_amount,
                "overdue_days": resolved_overdue_days,
                "payment_remarks": f"Imported from Tally group: {parent}" if parent else "Imported from Tally server",
                "followup_remarks": "",
                "next_followup_date": "",
                "next_followup_time": "",
                "status": "Pending",
            }

        for node in root.iter():
            child_nodes = list(node)
            if not child_nodes:
                continue
            child_tags = [child.tag.upper().replace(" ", "") for child in child_nodes]
            if len(set(child_tags)) != len(child_tags):
                continue
            children = {tag: (child.text or "").strip() for tag, child in zip(child_tags, child_nodes)}
            if children:
                append_record(children)

        flat_values: dict[str, str] = {}
        for child in list(root):
            tag = child.tag.upper().replace(" ", "")
            value = (child.text or "").strip()
            if tag in {"PARTYNAME", "NAME", "DSPDISPNAME"} and flat_values:
                append_record(flat_values)
                flat_values = {}
            flat_values[tag] = value
        if flat_values:
            append_record(flat_values)

        return list(record_map.values())

    @classmethod
    def build_receipt_voucher_request(
        cls,
        company_name: str,
        voucher_type: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> str:
        safe_company = escape(company_name or "")
        safe_voucher_type = escape(voucher_type or "Receipt")
        from_value = cls._format_tally_date(from_date)
        to_value = cls._format_tally_date(to_date)
        return f"""
        <ENVELOPE>
            <HEADER>
                <VERSION>1</VERSION>
                <TALLYREQUEST>EXPORT</TALLYREQUEST>
                <TYPE>DATA</TYPE>
                <ID>Receipt Voucher Export</ID>
            </HEADER>
            <BODY>
                <DESC>
                    <STATICVARIABLES>
                        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
                        <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
                        <SVFROMDATE>{from_value}</SVFROMDATE>
                        <SVTODATE>{to_value}</SVTODATE>
                    </STATICVARIABLES>
                    <TDL>
                        <TDLMESSAGE>
                            <REPORT NAME="Receipt Voucher Export">
                                <FORMS>Receipt Voucher Export Form</FORMS>
                            </REPORT>
                            <FORM NAME="Receipt Voucher Export Form">
                                <TOPPARTS>Receipt Voucher Export Part</TOPPARTS>
                            </FORM>
                            <PART NAME="Receipt Voucher Export Part">
                                <TOPLINES>Receipt Voucher Export Line</TOPLINES>
                                <REPEAT>Receipt Voucher Export Line : Receipt Voucher Export Collection</REPEAT>
                                <SCROLLED>Vertical</SCROLLED>
                            </PART>
                            <LINE NAME="Receipt Voucher Export Line">
                                <LEFTFIELDS>ReceiptDateFld,ReceiptPartyFld,ReceiptTypeFld,ReceiptNumberFld,ReceiptAmountFld,ReceiptNarrationFld</LEFTFIELDS>
                            </LINE>
                            <FIELD NAME="ReceiptDateFld">
                                <SET>$Date</SET>
                                <XMLTAG>VOUCHERDATE</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ReceiptPartyFld">
                                <SET>$PartyLedgerName</SET>
                                <XMLTAG>PARTYNAME</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ReceiptTypeFld">
                                <SET>$VoucherTypeName</SET>
                                <XMLTAG>VOUCHERTYPE</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ReceiptNumberFld">
                                <SET>$VoucherNumber</SET>
                                <XMLTAG>VOUCHERNUMBER</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ReceiptAmountFld">
                                <SET>$$Abs:$Amount</SET>
                                <XMLTAG>AMOUNT</XMLTAG>
                            </FIELD>
                            <FIELD NAME="ReceiptNarrationFld">
                                <SET>$Narration</SET>
                                <XMLTAG>NARRATION</XMLTAG>
                            </FIELD>
                            <COLLECTION NAME="Receipt Voucher Export Collection">
                                <TYPE>Voucher</TYPE>
                                <CHILDOF>{safe_voucher_type}</CHILDOF>
                                <BELONGSTO>Yes</BELONGSTO>
                                <FETCH>Date,PartyLedgerName,VoucherTypeName,VoucherNumber,Amount,Narration</FETCH>
                            </COLLECTION>
                        </TDLMESSAGE>
                    </TDL>
                </DESC>
            </BODY>
        </ENVELOPE>
        """.strip()

    @classmethod
    def parse_receipt_voucher_rows(cls, xml_text: str, company_name: str) -> list[dict[str, Any]]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        payload: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        allowed_types = {"receipt", "receipt 1"}

        def append_record(values: dict[str, str]) -> None:
            party_name = (
                values.get("PARTYNAME")
                or values.get("PARTYLEDGERNAME")
                or values.get("LEDGERNAME")
                or values.get("PARTICULARS")
                or ""
            ).strip()
            voucher_type = (values.get("VOUCHERTYPE") or values.get("VOUCHERTYPENAME") or "").strip()
            voucher_number = (values.get("VOUCHERNUMBER") or values.get("NUMBER") or "").strip()
            voucher_date = cls._normalize_tally_date(values.get("VOUCHERDATE") or values.get("DATE") or "")
            narration = (values.get("NARRATION") or "").strip()
            amount = abs(cls._safe_float(values.get("AMOUNT") or values.get("COLLECTIONAMOUNT") or 0))

            if not party_name or not voucher_type or not voucher_number or not voucher_date or amount <= 0:
                return
            if voucher_type.strip().casefold() not in allowed_types:
                return

            key = (
                party_name.casefold(),
                voucher_type.casefold(),
                voucher_number.casefold(),
                voucher_date,
            )
            if key in payload:
                existing = payload[key]
                existing["amount"] = max(float(existing.get("amount", 0) or 0), amount)
                if not existing.get("narration"):
                    existing["narration"] = narration
                return

            payload[key] = {
                "company_name": company_name,
                "party_name": party_name,
                "voucher_type": voucher_type,
                "voucher_number": voucher_number,
                "voucher_date": voucher_date,
                "amount": amount,
                "narration": narration,
            }

        for node in root.iter():
            child_nodes = list(node)
            if not child_nodes:
                continue
            child_tags = [child.tag.upper().replace(" ", "") for child in child_nodes]
            if len(set(child_tags)) != len(child_tags):
                continue
            values = {tag: (child.text or "").strip() for tag, child in zip(child_tags, child_nodes)}
            if {"PARTYNAME", "VOUCHERNUMBER", "VOUCHERTYPE", "VOUCHERDATE", "AMOUNT"}.issubset(values):
                append_record(values)

        flat_values: dict[str, str] = {}
        for child in list(root):
            tag = child.tag.upper().replace(" ", "")
            value = (child.text or "").strip()
            if tag == "VOUCHERDATE" and flat_values:
                append_record(flat_values)
                flat_values = {}
            flat_values[tag] = value
        if flat_values:
            append_record(flat_values)

        return list(payload.values())

    @classmethod
    def parse_bills_report_xml_rows(cls, xml_text: str, company_name: str, outstanding_type: str) -> list[dict[str, Any]]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        rows: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        default_parent = "Sundry Creditors" if str(outstanding_type or "").strip().casefold().startswith("pay") else "Sundry Debtors"

        def finalize_current_row() -> None:
            nonlocal current
            if current is None:
                return
            resolved_days, resolved_amount = cls._resolve_overdue_fields(
                current.get("pending_amount", 0),
                current.get("due_date", ""),
                int(current.get("overdue_days", 0) or 0),
                float(current.get("overdue_amount", 0) or 0),
            )
            current["overdue_days"] = resolved_days
            current["overdue_amount"] = resolved_amount

        for child in list(root):
            tag = child.tag.upper().replace(" ", "")
            if tag == "BILLFIXED":
                if current and float(current.get("pending_amount", 0) or 0) > 0:
                    finalize_current_row()
                    rows.append(current)
                values = {node.tag.upper().replace(" ", ""): (node.text or "").strip() for node in list(child)}
                party_name = values.get("BILLPARTY") or values.get("PARTYNAME") or ""
                invoice_number = (
                    values.get("BILLREF")
                    or values.get("REF")
                    or values.get("REFERENCE")
                    or values.get("REFNO")
                    or values.get("REF_NO")
                    or values.get("BILLREFERENCE")
                    or values.get("VOUCHERNUMBER")
                    or ""
                )
                invoice_date = cls._normalize_tally_date(values.get("BILLDATE") or values.get("DATE") or "")
                if str(invoice_number).strip().casefold() == str(party_name).strip().casefold():
                    invoice_number = ""
                current = {
                    "company_name": company_name,
                    "party_name": party_name,
                    "outstanding_type": outstanding_type or cls._infer_outstanding_type(default_parent),
                    "invoice_number": invoice_number,
                    "invoice_date": invoice_date,
                    "due_date": "",
                    "credit_period": "",
                    "followup_by": "",
                    "contact_person": "",
                    "mobile_no": "",
                    "address": "",
                    "email": "",
                    "salesperson": "",
                    "today_receipt": 0.0,
                    "pending_amount": 0.0,
                    "overdue_amount": 0.0,
                    "overdue_days": 0,
                    "payment_remarks": f"Imported from Tally {outstanding_type or 'Outstandings'} report",
                    "followup_remarks": "",
                    "next_followup_date": "",
                    "next_followup_time": "",
                    "status": "Pending",
                }
            elif current is not None and tag == "BILLCL":
                amount = abs(cls._safe_float((child.text or "").strip()))
                current["pending_amount"] = amount
                current["overdue_amount"] = 0.0
                finalize_current_row()
            elif current is not None and tag == "BILLDUE":
                due_date = cls._normalize_tally_date((child.text or "").strip())
                if due_date:
                    current["due_date"] = due_date
                    current["payment_remarks"] = f"Imported from Tally {outstanding_type or 'Outstandings'} report. Due on {due_date}."
                finalize_current_row()
            elif current is not None and tag == "BILLOVERDUE":
                raw_value = (child.text or "").strip()
                overdue_days = cls._extract_overdue_days(raw_value)
                if overdue_days or "today" in raw_value.casefold() or "day" in raw_value.casefold():
                    current["overdue_days"] = overdue_days
                else:
                    overdue_value = cls._safe_float(raw_value)
                    if overdue_value:
                        current["overdue_amount"] = abs(overdue_value)
                finalize_current_row()

        if current and float(current.get("pending_amount", 0) or 0) > 0:
            finalize_current_row()
            rows.append(current)
        return rows

    @classmethod
    def parse_company_names(cls, xml_text: str) -> list[str]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        names: list[str] = []
        seen_keys: set[str] = set()

        def append_name(value: str | None) -> None:
            candidate = str(value or "").strip()
            if not candidate:
                return
            key = candidate.casefold()
            if key in seen_keys:
                return
            seen_keys.add(key)
            names.append(candidate)

        for company_node in root.iter():
            tag = company_node.tag.upper().replace(" ", "")
            if tag != "COMPANY":
                continue
            # Prefer the NAME attribute (most common in TallyPrime responses)
            candidate = (company_node.attrib.get("NAME") or "").strip()
            if not candidate:
                # Fall back to NAME / BASICCOMPANYNAME / COMPANYNAME child elements
                for child in company_node:
                    child_tag = child.tag.upper().replace(" ", "")
                    if child_tag in {"NAME", "BASICCOMPANYNAME", "COMPANYNAME"}:
                        candidate = (child.text or "").strip()
                        if candidate:
                            break
            append_name(candidate)

        # Some Tally builds wrap company rows in alternate tags under DATA/COLLECTION.
        # Parse only collection-scoped rows to avoid unrelated NAME values elsewhere.
        for collection_node in root.iter():
            if collection_node.tag.upper().replace(" ", "") != "COLLECTION":
                continue
            for row_node in collection_node:
                row_tag = row_node.tag.upper().replace(" ", "")
                if "COMPANY" not in row_tag and "NAME" not in row_node.attrib:
                    continue

                candidate = (row_node.attrib.get("NAME") or "").strip()
                if not candidate:
                    for child in row_node:
                        child_tag = child.tag.upper().replace(" ", "")
                        if child_tag in {"NAME", "BASICCOMPANYNAME", "COMPANYNAME"}:
                            candidate = (child.text or "").strip()
                            if candidate:
                                break
                append_name(candidate)

        return names

    @classmethod
    def parse_company_profile(cls, xml_text: str) -> dict[str, str]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return {}

        profile: dict[str, str] = {"mailing_name": "", "address": "", "email": "", "contact_no": ""}
        address_lines: list[str] = []
        contact_numbers: list[str] = []
        company_attr_name = ""
        company_name_value = ""
        mailing_name_value = ""

        for node in root.iter():
            tag = node.tag.upper().replace(" ", "")
            if tag == "COMPANY" and not company_attr_name:
                company_attr_name = (node.attrib.get("NAME") or "").strip()

        def _strip_year_suffix(value: str) -> str:
            cleaned = re.sub(r"\s*\(\s*\d{4}\s*-\s*\d{2}\s*\)\s*$", "", str(value or "").strip())
            return cleaned.strip()

        def _looks_like_currency_name(value: str) -> bool:
            token = str(value or "").strip()
            return bool(re.fullmatch(r"[A-Z]{2,5}", token))

        for node in root.iter():
            tag = node.tag.upper().replace(" ", "")
            value = (node.text or "").strip()
            if not value:
                continue
            if tag == "MAILINGNAME" and not mailing_name_value:
                mailing_name_value = value
            elif tag == "NAME" and not company_name_value:
                company_name_value = value
            elif tag in {"ADDRESS", "MAILINGADDRESS"}:
                address_lines.append(value)
            elif tag in {"EMAIL", "EMAILID"}:
                if not profile.get("email"):
                    profile["email"] = value
            elif tag in {"PHONE", "PHONENO", "PHONENUMBER", "TELEPHONE", "TELEPHONENO", "MOBILENO", "PRIMARYMOBILENO", "CONTACTNO"}:
                cleaned_number = cls._clean_contact_value(value)
                if cleaned_number:
                    contact_numbers.extend(cls._split_display_values(cleaned_number, numbers_only=True))

        # In many Tally builds, Company.MailingName resolves to base currency (e.g., INR),
        # so prefer company identity tags that reliably represent the company name.
        candidate_from_company_tag = _strip_year_suffix(company_attr_name) or _strip_year_suffix(company_name_value)
        if candidate_from_company_tag:
            profile["mailing_name"] = candidate_from_company_tag
        elif mailing_name_value and not _looks_like_currency_name(mailing_name_value):
            profile["mailing_name"] = mailing_name_value
        else:
            for node in root.iter():
                tag = node.tag.upper().replace(" ", "")
                value = (node.text or "").strip()
                if tag in {"COMPANYNAME", "BASICCOMPANYNAME", "NAME"} and value:
                    cleaned = _strip_year_suffix(value)
                    if cleaned:
                        profile["mailing_name"] = cleaned
                        break

        profile["address"] = cls._clean_address_value("\n".join(address_lines))
        if contact_numbers:
            deduped_numbers: list[str] = []
            for number in contact_numbers:
                if number not in deduped_numbers:
                    deduped_numbers.append(number)
            profile["contact_no"] = "\n".join(deduped_numbers)
        return profile if (profile.get("mailing_name") or profile.get("address") or profile.get("email") or profile.get("contact_no")) else {}

    @classmethod
    def _parse_probe_value_map(cls, xml_text: str, numbers_only: bool = True) -> dict[str, str]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return {}

        result: dict[str, str] = {}
        current_name = ""
        for child in list(root):
            tag = child.tag.upper().replace(" ", "")
            value = (child.text or "").strip()
            if tag in {"PARTYNAME", "NAME", "DSPDISPNAME"}:
                current_name = value
            elif tag in {"CONTACTVALUE", "MOBILENO", "LEDGERMOBILE", "PRIMARYMOBILENO", "PHONENUMBER", "LEDGERPHONE", "CONTACTPERSON", "LEDGERCONTACT", "CONTACTNAME", "CONTACT"} and current_name and value:
                cleaned_value = cls._clean_contact_value(value) if numbers_only else cls._clean_contact_name(value)
                result[current_name] = cls._merge_display_list(result.get(current_name, ""), cleaned_value, numbers_only=numbers_only)
        return result

    @classmethod
    def parse_contact_map(cls, xml_text: str) -> dict[str, str]:
        return cls._parse_probe_value_map(xml_text, numbers_only=True)

    @classmethod
    def parse_contact_name_map(cls, xml_text: str) -> dict[str, str]:
        return cls._parse_probe_value_map(xml_text, numbers_only=False)

    @classmethod
    def parse_ledger_detail(cls, xml_text: str) -> dict[str, str]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return {}

        result: dict[str, str] = {}
        address_lines: list[str] = []
        multi_contact_entries: list[str] = []

        # Parse LEDMULTIADDRESSLIST sub-nodes (List of Mobile Nos in TallyPrime)
        try:
            for ledger_node in root.iter():
                ltag = ledger_node.tag.upper().replace(" ", "").replace("-", "")
                if ltag not in {"LEDMULTIADDRESSLIST", "LEDGERMULTIADDRESSLIST", "MULTIADDRESSLIST"}:
                    continue
                contact_name = ""
                phone = ""
                for child in ledger_node:
                    ctag = child.tag.upper().replace(" ", "").replace("-", "")
                    val = (child.text or "").strip()
                    if not val:
                        continue
                    if ctag == "NAME":
                        contact_name = val
                    elif ctag in {"MOBILEPHONE", "PHONENUMBER", "PHONE", "MOBILENO", "MOBILE"}:
                        digits = re.sub(r"[^\d+]", "", val)
                        if len(digits) >= 7:
                            phone = digits
                if contact_name or phone:
                    entry = f"{contact_name}  {phone}".strip() if (contact_name and phone) else (contact_name or phone)
                    if entry not in multi_contact_entries:
                        multi_contact_entries.append(entry)
        except Exception:
            pass

        for node in root.iter():
            tag = node.tag.upper().replace(" ", "")
            value = (node.text or "").strip()
            if tag == "ADDRESS" and value:
                address_lines.append(value)
            elif tag in {"EMAIL", "EMAILID"} and value and not result.get("email"):
                result["email"] = value
            elif tag in {"MOBILENO", "LEDGERMOBILE", "PRIMARYMOBILENO", "PHONENUMBER", "LEDGERPHONE", "PHONE", "PHONE_NO"} and value:
                result["mobile_no"] = cls._merge_display_list(result.get("mobile_no", ""), value, numbers_only=True)
            elif tag in {"LEDGERCONTACT", "CONTACTPERSON", "CONTACTNAME", "CONTACT"} and value:
                result["contact_person"] = cls._merge_display_list(result.get("contact_person", ""), cls._clean_contact_name(value))
            elif tag in {"DEFAULTCREDITPERIOD", "CREDITPERIOD", "BILLCREDITPERIOD"} and value and not result.get("credit_period"):
                result["credit_period"] = value
            elif tag in {"VOUCHERNUMBER", "INVOICENUMBER", "BILLREF", "BILLREFERENCE", "REFERENCE", "REF"} and value and not result.get("invoice_number"):
                result["invoice_number"] = value
            elif tag in {"DATE", "INVOICEDATE", "BILLDATE"} and value and not result.get("invoice_date"):
                result["invoice_date"] = cls._normalize_tally_date(value)

        result["address"] = cls._clean_address_value("\n".join(address_lines))
        if multi_contact_entries:
            result["other_contacts"] = "\n".join(multi_contact_entries)
        return result

    @classmethod
    def _probe_http_server(cls, connection_value: str | None = None) -> tuple[bool, str]:
        target = cls._describe_connection_target(connection_value)
        candidates = cls._candidate_base_urls(connection_value)
        attempted_targets = [cls._describe_base_url_target(url) for url in candidates]
        last_error: Exception | None = None
        for idx, base_url in enumerate(candidates):
            current_target = attempted_targets[idx]
            try:
                with urllib.request.urlopen(base_url) as response:
                    text = response.read(300).decode("utf-8", errors="ignore")
                if "TallyPrime Server is Running" in text or "Tally Server is Running" in text:
                    if idx == 0:
                        return True, f"Tally server is reachable on {current_target}."
                    return True, f"Tally server is reachable on {current_target} (auto-switched from {target})."
                return False, f"Endpoint {current_target} responded, but it does not appear to be a Tally server."
            except Exception as exc:
                last_error = exc
                continue

        attempt_text = " or ".join(attempted_targets) if attempted_targets else target
        return False, (
            f"Could not reach Tally on {attempt_text}. "
            "Make sure Tally is open and TallyPrime's HTTP/XML port is enabled on 9000. "
            f"Details: {last_error}"
        )

    def fetch_company_names(self, connection_value: str | None = None) -> tuple[list[str], str]:
        target = self._describe_connection_target(connection_value)
        try:
            xml_text = self._post_xml_request(self.build_company_list_request(), connection_value)
            names = self.parse_company_names(xml_text)
            if names:
                return names, f"Loaded {len(names)} company name(s) from the Tally server on {target}."
            ok, message = self._probe_http_server(connection_value)
            if ok:
                return [], f"{message} No companies were returned by the export request."
            return [], message
        except Exception as exc:
            ok, message = self._probe_http_server(connection_value)
            if ok:
                return [], f"{message} Company list fetch failed: {exc}"
            return [], message

    def fetch_company_profile(self, company_name: str, connection_value: str | None = None) -> tuple[dict[str, str], str]:
        target_company = str(company_name or "").strip()
        if not target_company:
            return {}, "Company name is required to fetch mailing details."

        try:
            xml_text = self._post_xml_request(self.build_company_profile_request(target_company), connection_value)
            profile = self.parse_company_profile(xml_text)
            if profile:
                return profile, "Company mailing details loaded from Tally."
            return {}, "Company profile request succeeded but mailing details were empty."
        except Exception as exc:
            return {}, f"Could not fetch company mailing details from Tally: {exc}"

    def _fetch_contact_map_via_http(self, company_name: str, connection_value: str | None = None, group_name: str = "Sundry Debtors") -> dict[str, str]:
        merged: dict[str, str] = {}
        for method_name in self.CONTACT_NUMBER_METHOD_CANDIDATES:
            try:
                xml_text = self._post_xml_request(
                    self.build_contact_probe_request(company_name, method_name, group_name),
                    connection_value,
                )
                result = self.parse_contact_map(xml_text)
                for party_name, mobile_no in result.items():
                    merged[party_name] = self._merge_display_list(merged.get(party_name, ""), mobile_no, numbers_only=True)
            except Exception:
                continue
        return merged

    def _fetch_contact_name_map_via_http(self, company_name: str, connection_value: str | None = None, group_name: str = "Sundry Debtors") -> dict[str, str]:
        merged: dict[str, str] = {}
        for method_name in self.CONTACT_NAME_METHOD_CANDIDATES:
            try:
                xml_text = self._post_xml_request(
                    self.build_contact_probe_request(company_name, method_name, group_name),
                    connection_value,
                )
                result = self.parse_contact_name_map(xml_text)
                for party_name, contact_name in result.items():
                    merged[party_name] = self._merge_display_list(merged.get(party_name, ""), contact_name)
            except Exception:
                continue
        return merged

    def _fetch_party_detail_via_http(self, company_name: str, party_name: str, connection_value: str | None = None) -> dict[str, str]:
        if not str(party_name or "").strip():
            return {}
        try:
            xml_text = self._post_xml_request(
                self.build_ledger_detail_request(company_name, party_name),
                connection_value,
            )
            return self.parse_ledger_detail(xml_text)
        except Exception:
            return {}

    def _fetch_outstandings_via_http(
        self,
        company_name: str,
        connection_value: str | None = None,
        custom_query: str | None = None,
        outstanding_type: str | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        raw_custom = (custom_query or "").strip()
        row_map: dict[tuple[str, str, str, str, str, str, str], dict[str, Any]] = {}
        groups_with_rows: list[str] = []

        def _normalized_party_map(source: dict[str, str], numbers_only: bool = False) -> dict[str, str]:
            merged: dict[str, str] = {}
            for party_name, value in source.items():
                key = str(party_name or "").strip().casefold()
                if not key:
                    continue
                merged[key] = self._merge_display_list(merged.get(key, ""), value, numbers_only=numbers_only)
            return merged

        def _row_key(row: dict[str, Any]) -> tuple[str, str, str, str, str, str, str]:
            pending_amount = abs(float(row.get("pending_amount", 0) or 0))
            return (
                str(company_name or "").strip().casefold(),
                str(row.get("outstanding_type", "") or "").strip().casefold(),
                str(row.get("party_name", "") or "").strip().casefold(),
                str(row.get("invoice_number", "") or "").strip().casefold(),
                str(row.get("invoice_date", "") or "").strip(),
                str(row.get("due_date", "") or "").strip(),
                f"{pending_amount:.2f}",
            )

        def _upsert_row(row: dict[str, Any]) -> None:
            key = _row_key(row)
            existing = row_map.get(key)
            if not existing:
                row_map[key] = row
                return

            existing["mobile_no"] = self._merge_display_list(existing.get("mobile_no", ""), row.get("mobile_no", ""), numbers_only=True)
            existing["contact_person"] = self._merge_display_list(existing.get("contact_person", ""), row.get("contact_person", ""))
            existing["other_contacts"] = self._merge_display_list(existing.get("other_contacts", ""), row.get("other_contacts", ""))
            existing["address"] = existing.get("address") or row.get("address", "")
            existing["email"] = existing.get("email") or row.get("email", "")
            existing["credit_period"] = existing.get("credit_period") or row.get("credit_period", "")
            existing["invoice_number"] = self._merge_text_values(existing.get("invoice_number", ""), row.get("invoice_number", ""))
            existing["invoice_date"] = self._merge_text_values(existing.get("invoice_date", ""), row.get("invoice_date", ""))
            existing["due_date"] = self._merge_text_values(existing.get("due_date", ""), row.get("due_date", ""))
            existing["pending_amount"] = max(float(existing.get("pending_amount", 0) or 0), float(row.get("pending_amount", 0) or 0))
            existing["overdue_amount"] = max(float(existing.get("overdue_amount", 0) or 0), float(row.get("overdue_amount", 0) or 0))
            existing["overdue_days"] = max(int(existing.get("overdue_days", 0) or 0), int(row.get("overdue_days", 0) or 0))

        try:
            if raw_custom and "<ENVELOPE" in raw_custom.upper():
                xml_batches = [("Custom XML", self._post_xml_request(raw_custom, connection_value))]
                for group_name, xml_text in xml_batches:
                    rows = self.parse_tally_xml_rows(xml_text, company_name)
                    if not rows:
                        continue
                    groups_with_rows.append(group_name)
                    for row in rows:
                        _upsert_row(row)
            else:
                requested_types = ["Receivables", "Payables"] if str(outstanding_type or "").strip() in {"", "All Outstandings"} else [str(outstanding_type)]
                for current_type in requested_types:
                    group_name = "Sundry Creditors" if current_type == "Payables" else "Sundry Debtors"
                    report_xml = self._post_xml_request(
                        self.build_outstanding_report_request(company_name, current_type),
                        connection_value,
                    )
                    rows = self.parse_bills_report_xml_rows(report_xml, company_name, current_type)

                    collection_xml = self._post_xml_request(
                        self.build_xml_collection_request(company_name, group_name),
                        connection_value,
                    )
                    collection_rows = [
                        row
                        for row in self.parse_tally_xml_rows(collection_xml, company_name)
                        if str(row.get("outstanding_type", "")).strip() == current_type
                    ]

                    if not rows and not collection_rows:
                        continue

                    groups_with_rows.append(current_type)
                    contact_map = _normalized_party_map(self._fetch_contact_map_via_http(company_name, connection_value, group_name), numbers_only=True)
                    contact_name_map = _normalized_party_map(self._fetch_contact_name_map_via_http(company_name, connection_value, group_name))
                    multi_mobile_map = _normalized_party_map(self._fetch_multi_mobile_map(company_name, connection_value, group_name))
                    detail_cache: dict[str, dict[str, str]] = {}

                    for row in rows:
                        party_name = row.get("party_name", "")
                        normalized_party_name = str(party_name or "").strip().casefold()
                        row["mobile_no"] = self._merge_display_list(row.get("mobile_no", ""), contact_map.get(normalized_party_name, ""), numbers_only=True)
                        row["contact_person"] = self._merge_display_list(row.get("contact_person", ""), contact_name_map.get(normalized_party_name, ""))

                        details = detail_cache.get(normalized_party_name)
                        if details is None:
                            details = self._fetch_party_detail_via_http(company_name, party_name, connection_value)
                            detail_cache[normalized_party_name] = details

                        if details.get("mobile_no"):
                            row["mobile_no"] = self._merge_display_list(row.get("mobile_no", ""), details.get("mobile_no", ""), numbers_only=True)
                        if details.get("contact_person"):
                            row["contact_person"] = self._merge_display_list(row.get("contact_person", ""), details.get("contact_person", ""))
                        for field in ("email", "address", "credit_period"):
                            if details.get(field):
                                row[field] = details[field]
                        # Prefer structured TDL map (supports name/number/department/email); merge OBJECT fallback.
                        row["other_contacts"] = self._merge_display_list(
                            multi_mobile_map.get(normalized_party_name, ""),
                            details.get("other_contacts", ""),
                        )
                        _upsert_row(row)

                    # Avoid financial double-counting: when report rows exist, trust Bills report as source of truth.
                    # COLLECTION rows are only used as a fallback when the report returned no bill rows.
                    if not rows:
                        for row in collection_rows:
                            party_name = str(row.get("party_name", "") or "").strip()
                            if not party_name:
                                continue

                            normalized_party_name = party_name.casefold()

                            row["mobile_no"] = self._merge_display_list(row.get("mobile_no", ""), contact_map.get(normalized_party_name, ""), numbers_only=True)
                            row["contact_person"] = self._merge_display_list(row.get("contact_person", ""), contact_name_map.get(normalized_party_name, ""))

                            details = detail_cache.get(normalized_party_name)
                            if details is None:
                                details = self._fetch_party_detail_via_http(company_name, party_name, connection_value)
                                detail_cache[normalized_party_name] = details

                            if details.get("mobile_no"):
                                row["mobile_no"] = self._merge_display_list(row.get("mobile_no", ""), details.get("mobile_no", ""), numbers_only=True)
                            if details.get("contact_person"):
                                row["contact_person"] = self._merge_display_list(row.get("contact_person", ""), details.get("contact_person", ""))
                            for field in ("email", "address", "credit_period"):
                                if details.get(field):
                                    row[field] = details[field]
                            row["other_contacts"] = self._merge_display_list(
                                multi_mobile_map.get(normalized_party_name, ""),
                                details.get("other_contacts", ""),
                            )
                            _upsert_row(row)

            rows = list(row_map.values())
            if rows:
                scope = ", ".join(groups_with_rows) if groups_with_rows else "outstandings"
                target = self._describe_connection_target(connection_value)
                return rows, f"Imported {len(rows)} rows directly from the Tally server on {target} across {scope}."

            ok, message = self._probe_http_server(connection_value)
            if ok:
                return [], f"{message} Live Tally export returned no ledger rows."
            return [], message
        except Exception as exc:
            ok, message = self._probe_http_server(connection_value)
            if ok:
                return [], f"{message} Direct Tally XML fetch failed: {exc}"
            return [], message

    def test_connection(
        self,
        connection_string: str | None = None,
        custom_query: str | None = None,
    ) -> tuple[bool, str]:
        ok, message = self._probe_http_server(connection_string)
        if ok:
            return True, f"{message} Direct Tally port mode is active."
        return False, message

    def fetch_outstandings(
        self,
        company_name: str,
        connection_string: str | None = None,
        custom_query: str | None = None,
        demo_fallback: bool = False,
        outstanding_type: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        rows, message = self._fetch_outstandings_via_http(company_name, connection_string, custom_query, outstanding_type)
        if rows:
            return rows, message
        if demo_fallback:
            return DemoDataFactory.sample_outstandings(company_name), f"{message} Demo data loaded."
        return [], message

    def fetch_receipt_vouchers(
        self,
        company_name: str,
        connection_string: str | None = None,
        voucher_types: tuple[str, ...] = ("Receipt", "Receipt 1"),
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        fiscal_year_start = date(date.today().year if date.today().month >= 4 else date.today().year - 1, 4, 1)
        target_from = from_date or fiscal_year_start
        target_to = to_date or date.today()
        warnings: list[str] = []
        rows: list[dict[str, Any]] = []
        successful_request = False

        for voucher_type in voucher_types:
            try:
                xml_text = self._post_xml_request(
                    self.build_receipt_voucher_request(company_name, voucher_type, target_from, target_to),
                    connection_string,
                )
                successful_request = True
                rows.extend(self.parse_receipt_voucher_rows(xml_text, company_name))
            except Exception as exc:
                warnings.append(f"{voucher_type}: {exc}")

        if not successful_request:
            warning = "; ".join(warnings) if warnings else "Unable to fetch receipt vouchers from TallyPrime."
            return None, warning

        deduped: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for row in rows:
            key = (
                str(row.get("party_name", "")).strip().casefold(),
                str(row.get("voucher_type", "")).strip().casefold(),
                str(row.get("voucher_number", "")).strip().casefold(),
                str(row.get("voucher_date", "")).strip(),
            )
            if key not in deduped:
                deduped[key] = row
                continue
            existing = deduped[key]
            existing["amount"] = max(float(existing.get("amount", 0) or 0), float(row.get("amount", 0) or 0))
            if not existing.get("narration"):
                existing["narration"] = row.get("narration", "")

        warning = "; ".join(warnings) if warnings else None
        return list(deduped.values()), warning


