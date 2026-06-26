import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from app.storage import DatabaseManager
from app.odbc_service import DemoDataFactory, TallyODBCService
from app.reminder_service import ReminderService
from app.runtime_config import load_runtime_config
from ui.followup_dialog import FollowUpDialog
from ui.main_window import MainWindow


class RepositoryTests(unittest.TestCase):
    def test_db_initializes_and_sync_payload_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            rows = DemoDataFactory.sample_outstandings("Demo Company")
            self.assertGreaterEqual(len(rows), 3)
            self.assertTrue(any(row["party_name"] for row in rows))

    def test_default_odbc_template_uses_localhost_9000(self):
        cs = TallyODBCService.build_default_connection_string()
        self.assertIn("localhost", cs.lower())
        self.assertIn("9000", cs)

    def test_connection_target_helpers_expose_base_url_and_host_port(self):
        self.assertEqual(
            TallyODBCService.get_connection_base_url("http://192.168.1.5:9000/tally"),
            "http://192.168.1.5:9000/tally",
        )
        self.assertEqual(
            TallyODBCService.describe_connection_target("http://192.168.1.5:9000/tally"),
            "192.168.1.5:9000",
        )

    def test_connection_target_helpers_accept_plain_ip_and_host_without_scheme(self):
        self.assertEqual(
            TallyODBCService.get_connection_base_url("192.168.1.5"),
            "http://192.168.1.5:9000",
        )
        self.assertEqual(
            TallyODBCService.describe_connection_target("192.168.1.5"),
            "192.168.1.5:9000",
        )
        self.assertEqual(
            TallyODBCService.get_connection_base_url("tally-pc:9100"),
            "http://tally-pc:9100",
        )

    def test_runtime_config_disables_startup_sync_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = load_runtime_config(Path(tmp), app_name="OS Follow-Up")
        self.assertFalse(config.startup_sync_enabled)

    def test_outstanding_group_mapping_uses_receivables_and_payables(self):
        self.assertEqual(TallyODBCService._resolve_target_groups(None, "Receivables"), ["Sundry Debtors"])
        self.assertEqual(TallyODBCService._resolve_target_groups(None, "Payables"), ["Sundry Creditors"])

    def test_collection_request_can_target_other_group(self):
        xml = TallyODBCService.build_xml_collection_request("My Co", "Sales Accounts")
        self.assertIn("<CHILDOF>Sales Accounts</CHILDOF>", xml)

    def test_xml_parser_extracts_ledger_row(self):
        xml_text = """
        <ENVELOPE>
            <BODY>
                <DATA>
                    <COLLECTION>
                        <LEDGER>
                            <NAME>ABC Traders</NAME>
                            <PARENT>Sundry Debtors</PARENT>
                            <CLOSINGBALANCE>-12500.00</CLOSINGBALANCE>
                        </LEDGER>
                    </COLLECTION>
                </DATA>
            </BODY>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["party_name"], "ABC Traders")
        self.assertEqual(rows[0]["pending_amount"], 12500.0)

    def test_xml_parser_extracts_flat_tally_sequence(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <PARTYNAME>Test Customer A</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE></CLOSINGBALANCE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["party_name"], "ABC")
        self.assertEqual(rows[0]["pending_amount"], 618.0)
        self.assertEqual(rows[1]["party_name"], "Test Customer A")
        self.assertEqual(rows[1]["pending_amount"], 0.0)

    def test_parser_filters_zero_outstanding_rows_for_ledger_view(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <PARTYNAME>Zero Party</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>0.00</CLOSINGBALANCE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        visible = [row for row in rows if float(row.get("pending_amount", 0) or 0) > 0]
        self.assertEqual(len(visible), 1)
        self.assertEqual(visible[0]["party_name"], "ABC")

    def test_sync_replaces_old_demo_rows_for_real_company(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data("TDL Testing Co.", DemoDataFactory.sample_outstandings("TDL Testing Co."))
            db.sync_party_data(
                "TDL Testing Co.",
                [{
                    "party_name": "ABC",
                    "pending_amount": 618.0,
                    "overdue_amount": 618.0,
                    "today_receipt": 0.0,
                    "payment_remarks": "Imported from live Tally",
                    "followup_remarks": "",
                }],
            )
            rows = db.get_dashboard_rows(company_name="TDL Testing Co.")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["party_name"], "ABC")

    def test_save_company_preserves_last_sync_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.save_company(
                {
                    "name": "Target Co",
                    "connection_string": "http://localhost:9000",
                    "custom_query": "",
                    "settings": {"demo_mode": False},
                    "last_sync_target": "127.0.0.1:9000",
                    "last_sync_base_url": "http://localhost:9000",
                    "last_sync_at": "2026-05-30 10:15:00",
                }
            )
            db.save_company(
                {
                    "name": "Target Co",
                    "connection_string": "http://192.168.1.25:9000",
                    "custom_query": "Sundry Debtors",
                    "settings": {"demo_mode": True},
                }
            )
            company = db.get_company("Target Co")
            self.assertEqual(company["last_sync_target"], "127.0.0.1:9000")
            self.assertEqual(company["last_sync_base_url"], "http://localhost:9000")
            self.assertEqual(company["last_sync_at"], "2026-05-30 10:15:00")

    def test_xml_parser_reads_contact_number(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <PHONENUMBER>9876543210</PHONENUMBER>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["mobile_no"], "9876543210")

    def test_xml_parser_reads_ledger_mobile_number(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <LEDGERMOBILE>9830469233</LEDGERMOBILE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["mobile_no"], "9830469233")

    def test_xml_parser_reads_address(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <ADDRESS>Line 1, Surat</ADDRESS>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["address"], "Line 1, Surat")

    def test_xml_parser_prefers_ledger_contact_for_contact_person(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <MAILINGNAME>Xyz</MAILINGNAME>
            <LEDGERCONTACT>FYFYFYF</LEDGERCONTACT>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["contact_person"], "FYFYFYF")

    def test_xml_parser_reads_invoice_number_and_date(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC Traders</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>12500.00</CLOSINGBALANCE>
            <VOUCHERNUMBER>INV-101</VOUCHERNUMBER>
            <DATE>20260417</DATE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["invoice_number"], "INV-101")
        self.assertEqual(rows[0]["invoice_date"], "2026-04-17")

    def test_parse_ledger_detail_prefers_ledger_contact(self):
        xml_text = """
        <ENVELOPE>
            <LEDGER>
                <MAILINGNAME>Xyz</MAILINGNAME>
                <LEDGERCONTACT>FYFYFYF</LEDGERCONTACT>
                <EMAIL>somenathdana1980@gmail.com</EMAIL>
            </LEDGER>
        </ENVELOPE>
        """
        details = TallyODBCService.parse_ledger_detail(xml_text)
        self.assertEqual(details["contact_person"], "FYFYFYF")

    def test_parse_ledger_detail_does_not_fallback_to_mailing_name(self):
        xml_text = """
        <ENVELOPE>
            <LEDGER>
                <MAILINGNAME>Xyz Mailing Name</MAILINGNAME>
            </LEDGER>
        </ENVELOPE>
        """
        details = TallyODBCService.parse_ledger_detail(xml_text)
        self.assertEqual(details.get("contact_person", ""), "")

    def test_parse_ledger_detail_collects_multiple_contacts_and_mobile_numbers(self):
        xml_text = """
        <ENVELOPE>
            <LEDGER>
                <LEDGERCONTACT>Alice</LEDGERCONTACT>
                <LEDGERCONTACT>Bob</LEDGERCONTACT>
                <LEDGERMOBILE>9876543210</LEDGERMOBILE>
                <LEDGERMOBILE>9123456789</LEDGERMOBILE>
            </LEDGER>
        </ENVELOPE>
        """
        details = TallyODBCService.parse_ledger_detail(xml_text)
        self.assertEqual(details.get("contact_person", ""), "Alice\nBob")
        self.assertEqual(details.get("mobile_no", ""), "9876543210\n9123456789")

    def test_parse_ledger_detail_reads_credit_period(self):
        xml_text = """
        <ENVELOPE>
            <LEDGER>
                <BILLCREDITPERIOD>45 Days</BILLCREDITPERIOD>
            </LEDGER>
        </ENVELOPE>
        """
        details = TallyODBCService.parse_ledger_detail(xml_text)
        self.assertEqual(details.get("credit_period", ""), "45 Days")

    def test_parse_receipt_voucher_rows_extracts_receipt_rows(self):
        xml_text = """
        <ENVELOPE>
            <BODY>
                <DATA>
                    <COLLECTION>
                        <LINE>
                            <VOUCHERDATE>20260511</VOUCHERDATE>
                            <PARTYNAME>Graphite India Ltd.</PARTYNAME>
                            <VOUCHERTYPE>Receipt 1</VOUCHERTYPE>
                            <VOUCHERNUMBER>SIMR1/002/26-27</VOUCHERNUMBER>
                            <AMOUNT>2936.30</AMOUNT>
                            <NARRATION>NEFT</NARRATION>
                        </LINE>
                    </COLLECTION>
                </DATA>
            </BODY>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_receipt_voucher_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["party_name"], "Graphite India Ltd.")
        self.assertEqual(rows[0]["voucher_type"], "Receipt 1")
        self.assertEqual(rows[0]["voucher_number"], "SIMR1/002/26-27")
        self.assertEqual(rows[0]["voucher_date"], "2026-05-11")
        self.assertEqual(rows[0]["amount"], 2936.30)

    def test_receipt_vouchers_drive_collection_metrics_and_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            user = db.create_user_by_admin(
                {
                    "name": "Collector",
                    "username": "collector",
                    "phone_number": "9999999999",
                    "password": "secret",
                    "role": "user",
                    "collection_goal": 10000,
                }
            )
            db.set_user_assigned_parties(
                int(user.get("id", 0) or 0),
                [{"company_name": "My Co", "party_name": "Graphite India Ltd."}],
            )

            today_value = date.today().strftime("%Y-%m-%d")
            db.sync_receipt_vouchers(
                "My Co",
                [
                    {
                        "party_name": "Graphite India Ltd.",
                        "voucher_type": "Receipt 1",
                        "voucher_number": "SIMR1/002/26-27",
                        "voucher_date": today_value,
                        "amount": 2936.30,
                        "narration": "NEFT",
                    },
                    {
                        "party_name": "Other Party",
                        "voucher_type": "Receipt",
                        "voucher_number": "RCPT/001",
                        "voucher_date": today_value,
                        "amount": 7000.00,
                        "narration": "Cash",
                    },
                ],
            )

            rows = db.get_payment_collections(
                company_name="My Co",
                assigned_party_scopes=[("My Co", "Graphite India Ltd.")],
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["party_name"], "Graphite India Ltd.")
            self.assertEqual(rows[0]["followup_by"], "Collector")

            metrics = db.get_user_collection_metrics("collector")
            self.assertAlmostEqual(metrics["total_collection"], 2936.30)
            self.assertAlmostEqual(metrics["today_collection"], 2936.30)
            self.assertAlmostEqual(metrics["collection_goal"], 10000.0)
            self.assertAlmostEqual(metrics["delta"], -7063.70, places=2)

    def test_parse_multi_mobile_map_reads_department_and_email_slots(self):
        xml_text = """
        <ENVELOPE>
            <CONTACTS>
                <ENTRY>
                    <LEDGERNAME>ABC Traders</LEDGERNAME>
                    <C1NAME>Ravi Das</C1NAME>
                    <C1PHONE>9876543210</C1PHONE>
                    <C1DEPT>Accounts</C1DEPT>
                    <C1EMAIL>ravi.accounts@example.com</C1EMAIL>
                    <C2NAME>Mina Roy</C2NAME>
                    <C2PHONE>9123456789</C2PHONE>
                    <C2DEPT>Dispatch</C2DEPT>
                    <C2EMAIL>mina.dispatch@example.com</C2EMAIL>
                </ENTRY>
            </CONTACTS>
        </ENVELOPE>
        """
        mapped = TallyODBCService.parse_multi_mobile_map(xml_text)
        self.assertIn("ABC Traders", mapped)
        self.assertEqual(
            mapped["ABC Traders"],
            "Ravi Das   9876543210   Accounts   ravi.accounts@example.com\n"
            "Mina Roy   9123456789   Dispatch   mina.dispatch@example.com",
        )

    def test_xml_parser_reads_billwise_outstanding_amount(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC Traders</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <BILLREF>INV-201</BILLREF>
            <DATE>20260418</DATE>
            <OUTSTANDING>-9876.50</OUTSTANDING>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["invoice_number"], "INV-201")
        self.assertEqual(rows[0]["invoice_date"], "2026-04-18")
        self.assertEqual(rows[0]["pending_amount"], 9876.5)

    def test_bills_receivable_report_parser_reads_invoice_rows(self):
        xml_text = """
        <ENVELOPE>
            <BILLFIXED>
                <BILLDATE>1-Apr-2099</BILLDATE>
                <BILLREF>2</BILLREF>
                <BILLPARTY>ABC</BILLPARTY>
            </BILLFIXED>
            <BILLCL>-118.00</BILLCL>
            <BILLDUE>1-May-2099</BILLDUE>
            <BILLOVERDUE></BILLOVERDUE>
            <BILLFIXED>
                <BILLDATE>1-Apr-2099</BILLDATE>
                <BILLREF>INV-01</BILLREF>
                <BILLPARTY>ABC</BILLPARTY>
            </BILLFIXED>
            <BILLCL>-500.00</BILLCL>
            <BILLDUE>1-May-2099</BILLDUE>
            <BILLOVERDUE></BILLOVERDUE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_bills_report_xml_rows(xml_text, "My Co", "Receivables")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["party_name"], "ABC")
        self.assertEqual(rows[0]["invoice_number"], "2")
        self.assertEqual(rows[1]["invoice_number"], "INV-01")
        self.assertEqual(rows[0]["invoice_date"], "2099-04-01")
        self.assertEqual(rows[0]["due_date"], "2099-05-01")
        self.assertEqual(rows[0]["overdue_days"], 0)
        self.assertEqual(rows[0]["overdue_amount"], 0.0)
        self.assertEqual(rows[1]["pending_amount"], 500.0)

    def test_sync_party_data_preserves_overdue_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-04-01",
                    "due_date": "2026-05-01",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "overdue_days": 17,
                }],
            )
            rows = db.get_dashboard_rows(company_name="Invoice Co")
            self.assertEqual(rows[0]["due_date"], "2026-05-01")
            self.assertEqual(rows[0]["overdue_days"], 17)

    def test_bills_report_parser_reads_explicit_overdue_days(self):
        xml_text = """
        <ENVELOPE>
            <BILLFIXED>
                <BILLDATE>1-Apr-2099</BILLDATE>
                <BILLREF>INV-99</BILLREF>
                <BILLPARTY>ABC</BILLPARTY>
            </BILLFIXED>
            <BILLCL>-500.00</BILLCL>
            <BILLDUE>1-May-2099</BILLDUE>
            <BILLOVERDUE>12 Days</BILLOVERDUE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_bills_report_xml_rows(xml_text, "My Co", "Receivables")
        self.assertEqual(rows[0]["due_date"], "2099-05-01")
        self.assertEqual(rows[0]["overdue_days"], 12)
        self.assertEqual(rows[0]["overdue_amount"], 500.0)

    def test_sync_party_data_allows_overdue_days_to_reset_to_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-04-01",
                    "due_date": "2026-05-01",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "overdue_days": 12,
                }],
            )
            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-04-01",
                    "due_date": "2026-05-01",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "overdue_days": 0,
                }],
            )
            rows = db.get_dashboard_rows(company_name="Invoice Co")
            self.assertEqual(rows[0]["overdue_days"], 0)

    def test_overdue_resolution_prefers_explicit_tally_days(self):
        days, amount = TallyODBCService._resolve_overdue_fields(
            pending_amount=500,
            due_date_value="2025-05-01",
            overdue_days=12,
            reported_overdue_amount=0,
        )
        self.assertEqual(days, 12)
        self.assertEqual(amount, 500.0)

    def test_sync_party_data_clears_old_contact_name_when_tally_contact_is_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-04-01",
                    "pending_amount": 100,
                    "contact_person": "Old Mailing Name",
                }],
            )
            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-04-01",
                    "pending_amount": 100,
                    "contact_person": "",
                }],
            )
            rows = db.get_dashboard_rows(company_name="Invoice Co")
            self.assertEqual(rows[0]["contact_person"], "")

    def test_main_window_sort_helper_orders_rows(self):
        rows = [
            {"party_name": "Beta", "invoice_date": "2026-04-01", "due_date": "2026-04-05", "pending_amount": 150},
            {"party_name": "Alpha", "invoice_date": "2026-04-03", "due_date": "2026-04-07", "pending_amount": 300},
            {"party_name": "Gamma", "invoice_date": "2026-03-28", "due_date": "2026-04-02", "pending_amount": 50},
        ]

        alphabetical = MainWindow._sort_rows(rows, "Alphabetically")
        newest = MainWindow._sort_rows(rows, "Date - Newest First")
        oldest = MainWindow._sort_rows(rows, "Date - Oldest First")
        amount = MainWindow._sort_rows(rows, "Amount - Highest First")

        self.assertEqual([row["party_name"] for row in alphabetical], ["Alpha", "Beta", "Gamma"])
        self.assertEqual(newest[0]["invoice_date"], "2026-04-03")
        self.assertEqual(oldest[0]["invoice_date"], "2026-03-28")
        self.assertEqual(amount[0]["pending_amount"], 300)

    def test_xml_parser_ignores_party_name_as_billref(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC Traders</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <BILLREF>ABC Traders</BILLREF>
            <OUTSTANDING>100.00</OUTSTANDING>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(rows[0]["invoice_number"], "")
        self.assertEqual(rows[0]["pending_amount"], 100.0)

    def test_bills_report_parser_uses_reference_fallback_for_invoice_number(self):
        xml_text = """
        <ENVELOPE>
            <BILLFIXED>
                <BILLDATE>18-Apr-26</BILLDATE>
                <REFERENCE>REF-778</REFERENCE>
                <VOUCHERNUMBER>VN-11</VOUCHERNUMBER>
                <BILLPARTY>Vendor X</BILLPARTY>
            </BILLFIXED>
            <BILLCL>-250.00</BILLCL>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_bills_report_xml_rows(xml_text, "My Co", "Payables")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["invoice_number"], "REF-778")
        self.assertEqual(rows[0]["invoice_date"], "2026-04-18")

    def test_parse_company_names_reads_available_companies(self):
        xml_text = """
        <ENVELOPE>
            <BODY>
                <DATA>
                    <COLLECTION>
                        <COMPANY NAME="Alpha &amp; Co.">
                            <NAME>Alpha &amp; Co.</NAME>
                        </COMPANY>
                        <COMPANY NAME="Beta Traders">
                            <NAME>Beta Traders</NAME>
                        </COMPANY>
                    </COLLECTION>
                </DATA>
            </BODY>
        </ENVELOPE>
        """
        names = TallyODBCService.parse_company_names(xml_text)
        self.assertEqual(names, ["Alpha & Co.", "Beta Traders"])

    def test_parse_company_names_reads_collection_wrapped_rows(self):
        xml_text = """
        <ENVELOPE>
            <BODY>
                <DATA>
                    <COLLECTION>
                        <COMPANY.LIST>
                            <BASICCOMPANYNAME>Gamma Industries</BASICCOMPANYNAME>
                        </COMPANY.LIST>
                        <COMPANY.LIST>
                            <COMPANYNAME>Delta Associates</COMPANYNAME>
                        </COMPANY.LIST>
                    </COLLECTION>
                </DATA>
            </BODY>
        </ENVELOPE>
        """
        names = TallyODBCService.parse_company_names(xml_text)
        self.assertEqual(names, ["Gamma Industries", "Delta Associates"])

    def test_parse_company_profile_reads_mailing_name_and_address(self):
        xml_text = """
        <ENVELOPE>
            <BODY>
                <DATA>
                    <COMPANY>
                        <MAILINGNAME>Soraj Instruments &amp; Control Enterprise</MAILINGNAME>
                        <ADDRESS.LIST TYPE="String">
                            <ADDRESS>Shed-B1, Durgapur Industrial Park</ADDRESS>
                            <ADDRESS>(The WBSIDCL), Phase-I</ADDRESS>
                        </ADDRESS.LIST>
                    </COMPANY>
                </DATA>
            </BODY>
        </ENVELOPE>
        """
        profile = TallyODBCService.parse_company_profile(xml_text)
        self.assertEqual(profile.get("mailing_name"), "Soraj Instruments & Control Enterprise")
        self.assertEqual(profile.get("address"), "Shed-B1, Durgapur Industrial Park, (The WBSIDCL), Phase-I")

        def test_parse_company_profile_ignores_currency_like_mailing_name(self):
                xml_text = """
                <ENVELOPE>
                    <BODY>
                        <DATA>
                            <TALLYMESSAGE>
                                <COMPANY NAME="Soraj Instruments &amp; Control Enterprise ( 2024-25 )">
                                    <ADDRESS.LIST TYPE="String">
                                        <ADDRESS>Shed-B1, Durgapur Industrial Park</ADDRESS>
                                        <ADDRESS>Durgapur-713212, West Bengal</ADDRESS>
                                    </ADDRESS.LIST>
                                    <NAME TYPE="String">Soraj Instruments &amp; Control Enterprise ( 2024-25 )</NAME>
                                    <MAILINGNAME TYPE="String">INR</MAILINGNAME>
                                </COMPANY>
                            </TALLYMESSAGE>
                        </DATA>
                    </BODY>
                </ENVELOPE>
                """
                profile = TallyODBCService.parse_company_profile(xml_text)
                self.assertEqual(profile.get("mailing_name"), "Soraj Instruments & Control Enterprise")
                self.assertEqual(profile.get("address"), "Shed-B1, Durgapur Industrial Park, Durgapur-713212, West Bengal")

    def test_parser_excludes_default_accounting_ledgers(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <PARTYNAME>Sales@18%</PARTYNAME>
            <PARENT>Sales Accounts</PARENT>
            <CLOSINGBALANCE>600.00</CLOSINGBALANCE>
            <PARTYNAME>CGST</PARTYNAME>
            <PARENT>Duties &amp; Taxes</PARENT>
            <CLOSINGBALANCE>9.00</CLOSINGBALANCE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["party_name"], "ABC")

    def test_parser_keeps_custom_party_subgroup_ledgers(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>Retail Customer B</PARTYNAME>
            <PARENT>Retail Customers</PARENT>
            <CLOSINGBALANCE>1200.00</CLOSINGBALANCE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["party_name"], "Retail Customer B")

    def test_parser_keeps_multiple_invoice_rows_for_same_party(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <VOUCHERNUMBER>INV-001</VOUCHERNUMBER>
            <DATE>20260401</DATE>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>100.00</CLOSINGBALANCE>
            <PARTYNAME>ABC</PARTYNAME>
            <VOUCHERNUMBER>INV-002</VOUCHERNUMBER>
            <DATE>20260402</DATE>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>200.00</CLOSINGBALANCE>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["invoice_number"], "INV-001")
        self.assertEqual(rows[1]["invoice_number"], "INV-002")

    def test_parser_merges_duplicate_blank_party_rows(self):
        xml_text = """
        <ENVELOPE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <CLOSINGBALANCE>618.00</CLOSINGBALANCE>
            <PARTYNAME>ABC</PARTYNAME>
            <PARENT>Sundry Debtors</PARENT>
            <OUTSTANDING>0.00</OUTSTANDING>
        </ENVELOPE>
        """
        rows = TallyODBCService.parse_tally_xml_rows(xml_text, "My Co")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["party_name"], "ABC")
        self.assertEqual(rows[0]["pending_amount"], 618.0)

    def test_delete_company_removes_related_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.save_company({"name": "Delete Me", "connection_string": "9000", "custom_query": "", "settings": {}})
            db.sync_party_data("Delete Me", [{"party_name": "ABC", "pending_amount": 10, "overdue_amount": 10, "address": "Surat"}])
            rows = db.get_dashboard_rows(company_name="Delete Me")
            self.assertEqual(rows[0]["address"], "Surat")
            db.delete_company("Delete Me")
            self.assertIsNone(db.get_company("Delete Me"))
            self.assertEqual(len(db.get_dashboard_rows(company_name="Delete Me")), 0)

    def test_save_followup_persists_invoice_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data("Invoice Co", [{"party_name": "ABC", "pending_amount": 10, "overdue_amount": 10}])
            db.save_followup(
                "Invoice Co",
                {
                    "party_name": "ABC",
                    "invoice_number": "INV-22",
                    "invoice_date": "2026-04-17",
                    "pending_amount": 10,
                    "overdue_amount": 10,
                },
            )
            rows = db.get_dashboard_rows(company_name="Invoice Co")
            self.assertEqual(rows[0]["invoice_number"], "INV-22")
            self.assertEqual(rows[0]["invoice_date"], "2026-04-17")

    def test_sync_party_data_keeps_multiple_invoice_rows_for_same_party(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [
                    {"party_name": "ABC", "invoice_number": "INV-001", "invoice_date": "2026-04-01", "pending_amount": 100, "overdue_amount": 100},
                    {"party_name": "ABC", "invoice_number": "INV-002", "invoice_date": "2026-04-02", "pending_amount": 200, "overdue_amount": 200},
                ],
            )
            rows = db.get_dashboard_rows(company_name="Invoice Co")
            self.assertEqual(len(rows), 2)
            self.assertEqual({row["invoice_number"] for row in rows}, {"INV-001", "INV-002"})

    def test_dashboard_rows_can_filter_payables_and_receivables(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [
                    {"party_name": "Cust A", "pending_amount": 100, "overdue_amount": 100, "outstanding_type": "Receivables"},
                    {"party_name": "Vendor B", "pending_amount": 200, "overdue_amount": 200, "outstanding_type": "Payables"},
                    {"party_name": "Zero Party", "pending_amount": 0, "overdue_amount": 0, "outstanding_type": "Receivables"},
                ],
            )
            receivables = db.get_dashboard_rows(company_name="Invoice Co", outstanding_type="Receivables")
            payables = db.get_dashboard_rows(company_name="Invoice Co", outstanding_type="Payables")
            self.assertEqual(len(receivables), 1)
            self.assertEqual(len(payables), 1)
            self.assertEqual(receivables[0]["party_name"], "Cust A")
            self.assertEqual(payables[0]["party_name"], "Vendor B")

    def test_dashboard_rows_search_can_match_company_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Searchable Company",
                [
                    {"party_name": "Cust A", "pending_amount": 100, "overdue_amount": 100, "outstanding_type": "Receivables"},
                    {"party_name": "Cust B", "pending_amount": 200, "overdue_amount": 200, "outstanding_type": "Receivables"},
                ],
            )
            rows = db.get_dashboard_rows(company_name="All Companies", search_text="searchable company")
            self.assertEqual(len(rows), 2)

    def test_summary_respects_search_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [
                    {"party_name": "ABC Pvt Ltd", "pending_amount": 100, "overdue_amount": 100, "outstanding_type": "Receivables"},
                    {"party_name": "XYZ Pvt Ltd", "pending_amount": 300, "overdue_amount": 300, "outstanding_type": "Receivables"},
                ],
            )
            summary = db.get_summary(company_name="All Companies", outstanding_type="Receivables", search_text="ABC Pvt Ltd")
            self.assertEqual(summary["parties"], 1)
            self.assertEqual(summary["pending"], 100.0)

    def test_save_followup_updates_only_selected_invoice_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [
                    {"party_name": "ABC", "invoice_number": "INV-001", "invoice_date": "2026-04-01", "pending_amount": 100, "overdue_amount": 100},
                    {"party_name": "ABC", "invoice_number": "INV-002", "invoice_date": "2026-04-02", "pending_amount": 200, "overdue_amount": 200},
                ],
            )
            rows = db.get_dashboard_rows(company_name="Invoice Co")
            first = next(row for row in rows if row["invoice_number"] == "INV-001")
            first["followup_remarks"] = "Called for invoice 1"
            first["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            first["next_followup_time"] = "10:30 AM"
            first["status"] = "Pending"
            first["channel_used"] = "Call"
            db.save_followup("Invoice Co", first)
            refreshed = db.get_dashboard_rows(company_name="Invoice Co")
            invoice1 = next(row for row in refreshed if row["invoice_number"] == "INV-001")
            invoice2 = next(row for row in refreshed if row["invoice_number"] == "INV-002")
            self.assertEqual(invoice1["followup_remarks"], "Called for invoice 1")
            self.assertEqual(invoice2["followup_remarks"], "")

    def test_initialize_upgrades_legacy_sync_key_schema_to_per_invoice_uniqueness(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            import sqlite3

            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE followups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company_name TEXT NOT NULL,
                    party_name TEXT NOT NULL,
                    sync_key TEXT NOT NULL DEFAULT '',
                    followup_by TEXT DEFAULT '',
                    contact_person TEXT DEFAULT '',
                    mobile_no TEXT DEFAULT '',
                    address TEXT DEFAULT '',
                    email TEXT DEFAULT '',
                    outstanding_type TEXT DEFAULT 'Receivables',
                    invoice_number TEXT DEFAULT '',
                    invoice_date TEXT DEFAULT '',
                    due_date TEXT DEFAULT '',
                    credit_period TEXT DEFAULT '',
                    salesperson TEXT DEFAULT '',
                    today_receipt REAL DEFAULT 0,
                    pending_amount REAL DEFAULT 0,
                    overdue_amount REAL DEFAULT 0,
                    payment_remarks TEXT DEFAULT '',
                    followup_remarks TEXT DEFAULT '',
                    next_followup_date TEXT DEFAULT '',
                    next_followup_time TEXT DEFAULT '',
                    status TEXT DEFAULT 'Pending',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(company_name, sync_key)
                )
                """
            )
            conn.commit()
            conn.close()

            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [
                    {"party_name": "ABC", "invoice_number": "INV-001", "invoice_date": "2026-04-01", "pending_amount": 100, "overdue_amount": 100},
                    {"party_name": "ABC", "invoice_number": "INV-002", "invoice_date": "2026-04-02", "pending_amount": 200, "overdue_amount": 200},
                ],
            )

            rows = db.get_dashboard_rows(company_name="Invoice Co")
            first = next(row for row in rows if row["invoice_number"] == "INV-001")
            first["followup_remarks"] = "Called for invoice 1"
            first["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            first["next_followup_time"] = "10:30 AM"
            first["status"] = "Pending"
            first["channel_used"] = "Call"
            db.save_followup("Invoice Co", first)

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")
            invoice1 = next(row for row in refreshed if row["invoice_number"] == "INV-001")
            invoice2 = next(row for row in refreshed if row["invoice_number"] == "INV-002")
            self.assertEqual(invoice1["followup_remarks"], "Called for invoice 1")
            self.assertEqual(invoice2["followup_remarks"], "")

    def test_dashboard_today_filter_matches_mixed_date_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            today = date.today()
            tomorrow = today + timedelta(days=1)

            db.sync_party_data(
                "Invoice Co",
                [
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-001",
                        "pending_amount": 100,
                        "overdue_amount": 100,
                        "next_followup_date": today.strftime("%Y-%m-%d"),
                    },
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-002",
                        "pending_amount": 200,
                        "overdue_amount": 200,
                        "next_followup_date": today.strftime("%d-%m-%Y"),
                    },
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-003",
                        "pending_amount": 300,
                        "overdue_amount": 300,
                        "next_followup_date": tomorrow.strftime("%d/%m/%Y"),
                    },
                ],
            )

            today_rows = db.get_dashboard_rows(company_name="Invoice Co", today_only=True)
            self.assertEqual({row["invoice_number"] for row in today_rows}, {"INV-001", "INV-002"})

    def test_dashboard_due_filter_matches_mixed_date_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            today = date.today()
            yesterday = today - timedelta(days=1)
            tomorrow = today + timedelta(days=1)

            db.sync_party_data(
                "Invoice Co",
                [
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-010",
                        "pending_amount": 100,
                        "overdue_amount": 100,
                        "overdue_days": 0,
                        "due_date": yesterday.strftime("%d-%m-%Y"),
                    },
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-011",
                        "pending_amount": 200,
                        "overdue_amount": 200,
                        "overdue_days": 0,
                        "due_date": tomorrow.strftime("%Y/%m/%d"),
                    },
                ],
            )

            due_rows = db.get_dashboard_rows(company_name="Invoice Co", due_only=True)
            self.assertEqual({row["invoice_number"] for row in due_rows}, {"INV-010"})

    def test_summary_today_followups_counts_mixed_date_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            today = date.today()

            db.sync_party_data(
                "Invoice Co",
                [
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-100",
                        "pending_amount": 100,
                        "overdue_amount": 100,
                        "next_followup_date": today.strftime("%Y-%m-%d"),
                    },
                    {
                        "party_name": "XYZ",
                        "invoice_number": "INV-101",
                        "pending_amount": 200,
                        "overdue_amount": 200,
                        "next_followup_date": today.strftime("%d/%m/%Y"),
                    },
                ],
            )

            summary = db.get_summary(company_name="Invoice Co")
            self.assertEqual(summary["today_followups"], 2)

    def test_save_followup_keeps_newly_entered_remarks_in_followup_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data("Invoice Co", [{"party_name": "ABC", "pending_amount": 100, "overdue_amount": 100, "payment_remarks": "Imported from Tally"}])
            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "Customer asked to call next Monday"
            row["next_followup_date"] = date.today().strftime("%d-%m-%Y")
            row["next_followup_time"] = "11:15 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")[0]
            history = db.get_followup_history("Invoice Co", "ABC")
            self.assertEqual(refreshed["payment_remarks"], "Imported from Tally")
            self.assertEqual(refreshed["followup_remarks"], "Customer asked to call next Monday")
            self.assertTrue(history)
            self.assertEqual(history[0]["followup_remarks"], "Customer asked to call next Monday")

    def test_save_followup_uses_stored_due_remarks_as_previous_when_reopened_next_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [{"party_name": "ABC", "pending_amount": 100, "overdue_amount": 100, "payment_remarks": "Imported from Tally"}],
            )

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "Pending remark from yesterday"
            row["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            row["next_followup_time"] = "11:15 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            with closing(db.connect()) as conn:
                conn.execute(
                    "UPDATE followups SET next_followup_date = ? WHERE company_name = ? AND party_name = ?",
                    ((date.today() - timedelta(days=1)).strftime("%d-%m-%Y"), "Invoice Co", "ABC"),
                )
                conn.commit()

            stale_payload = dict(row)
            stale_payload["payment_remarks"] = "Imported from Tally"
            stale_payload["followup_remarks"] = "Fresh remark after reopening"
            stale_payload["next_followup_date"] = (date.today() + timedelta(days=2)).strftime("%d-%m-%Y")
            stale_payload["next_followup_time"] = "03:30 PM"
            db.save_followup("Invoice Co", stale_payload)

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")[0]
            history = db.get_followup_history("Invoice Co", "ABC")
            self.assertEqual(refreshed["payment_remarks"], "Pending remark from yesterday")
            self.assertEqual(refreshed["followup_remarks"], "Fresh remark after reopening")
            self.assertTrue(history)
            self.assertEqual(history[0]["payment_remarks"], "Pending remark from yesterday")
            self.assertEqual(history[0]["followup_remarks"], "Fresh remark after reopening")

    def test_save_followup_on_due_date_keeps_new_remark_in_followup_and_old_remark_in_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [{"party_name": "ABC", "pending_amount": 100, "overdue_amount": 100, "payment_remarks": "Imported from Tally"}],
            )

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "Pending remark from previous cycle"
            row["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            row["next_followup_time"] = "11:15 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            with closing(db.connect()) as conn:
                conn.execute(
                    "UPDATE followups SET next_followup_date = ? WHERE company_name = ? AND party_name = ?",
                    (date.today().strftime("%d-%m-%Y"), "Invoice Co", "ABC"),
                )
                conn.commit()

            due_row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            due_row["followup_remarks"] = "Fresh remark entered on due date"
            due_row["next_followup_date"] = (date.today() + timedelta(days=2)).strftime("%d-%m-%Y")
            due_row["next_followup_time"] = "03:30 PM"
            due_row["status"] = "Pending"
            due_row["channel_used"] = "Call"
            db.save_followup("Invoice Co", due_row)

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")[0]
            history = db.get_followup_history("Invoice Co", "ABC")
            self.assertEqual(refreshed["payment_remarks"], "Pending remark from previous cycle")
            self.assertEqual(refreshed["followup_remarks"], "Fresh remark entered on due date")
            self.assertTrue(history)
            self.assertEqual(history[0]["payment_remarks"], "Pending remark from previous cycle")
            self.assertEqual(history[0]["followup_remarks"], "Fresh remark entered on due date")

    def test_get_followup_history_prefers_invoice_identity_when_sync_key_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            first = {
                "party_name": "ABC",
                "invoice_number": "INV-001",
                "invoice_date": "2026-05-10",
                "pending_amount": 100,
                "overdue_amount": 100,
            }
            second = {
                "party_name": "ABC",
                "invoice_number": "INV-002",
                "invoice_date": "2026-05-11",
                "pending_amount": 200,
                "overdue_amount": 200,
            }
            db.sync_party_data("Invoice Co", [first, second])

            rows = db.get_dashboard_rows(company_name="Invoice Co")
            first_row = next(row for row in rows if row.get("invoice_number") == "INV-001")
            second_row = next(row for row in rows if row.get("invoice_number") == "INV-002")

            first_row["followup_remarks"] = "History for invoice one"
            first_row["next_followup_date"] = date.today().strftime("%d-%m-%Y")
            first_row["status"] = "Pending"
            db.save_followup("Invoice Co", first_row)

            second_row["followup_remarks"] = "History for invoice two"
            second_row["next_followup_date"] = date.today().strftime("%d-%m-%Y")
            second_row["status"] = "Pending"
            db.save_followup("Invoice Co", second_row)

            history = db.get_followup_history(
                "Invoice Co",
                "ABC",
                "legacy-sync-key",
                "INV-001",
                "2026-05-10",
            )

            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]["invoice_number"], "INV-001")
            self.assertEqual(history[0]["followup_remarks"], "History for invoice one")

    def test_sync_party_data_preserves_same_day_followup_remarks_against_imported_previous_remarks(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-05-10",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "payment_remarks": "Imported from Tally Receivables report",
                }],
            )

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "abcd"
            row["next_followup_date"] = date.today().strftime("%d-%m-%Y")
            row["next_followup_time"] = "08:25 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            # Simulate app restart + startup sync: incoming Tally row carries imported remarks again.
            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-05-10",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "payment_remarks": "Imported from Tally Receivables report. Due on 2026-05-10.",
                }],
            )

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")[0]
            self.assertEqual(refreshed["payment_remarks"], "Imported from Tally Receivables report")
            self.assertEqual(refreshed["followup_remarks"], "abcd")

    def test_get_dashboard_rows_rolls_due_followup_remarks_after_date_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-05-10",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "payment_remarks": "Imported from Tally Receivables report",
                }],
            )

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "Carry forward to previous remarks"
            row["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            row["next_followup_time"] = "10:30 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            # Simulate calendar rollover: this follow-up becomes due without another save.
            yesterday = (date.today() - timedelta(days=1)).strftime("%d-%m-%Y")
            with closing(db.connect()) as conn:
                conn.execute(
                    """
                    UPDATE followups
                    SET next_followup_date = ?
                    WHERE company_name = ? AND party_name = ?
                    """,
                    (yesterday, "Invoice Co", "ABC"),
                )
                conn.commit()

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")[0]
            self.assertEqual(refreshed["payment_remarks"], "Carry forward to previous remarks")
            self.assertEqual(refreshed["followup_remarks"], "")

    def test_sync_party_data_preserves_state_for_legacy_unstable_sync_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()

            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-05-10",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "payment_remarks": "Imported from Tally Receivables report.",
                }],
            )

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "carry me"
            row["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            row["next_followup_time"] = "10:30 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            # Simulate a legacy stored sync_key from older builds.
            with closing(db.connect()) as conn:
                conn.execute(
                    "UPDATE followups SET sync_key = ? WHERE company_name = ? AND party_name = ?",
                    ("abc|inv-001|2026-05-10|imported|100.00|100.00", "Invoice Co", "ABC"),
                )
                conn.commit()

            db.sync_party_data(
                "Invoice Co",
                [{
                    "party_name": "ABC",
                    "invoice_number": "INV-001",
                    "invoice_date": "2026-05-10",
                    "pending_amount": 100,
                    "overdue_amount": 100,
                    "payment_remarks": "Imported from Tally Receivables report. Due on 2026-05-10.",
                }],
            )

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")[0]
            self.assertEqual(refreshed["followup_remarks"], "carry me")

    def test_get_admin_followups_rolls_due_followup_remarks(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.sync_party_data("Invoice Co", [{"party_name": "ABC", "pending_amount": 100, "overdue_amount": 100}])

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "Due follow-up note"
            row["next_followup_date"] = date.today().strftime("%d-%m-%Y")
            row["next_followup_time"] = "10:00 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            admin_rows = db.get_admin_followups(company_name="Invoice Co")
            self.assertTrue(admin_rows)
            self.assertEqual(admin_rows[0]["payment_remarks"], "")
            self.assertEqual(admin_rows[0]["followup_remarks"], "Due follow-up note")

    def test_database_manager_registers_and_authenticates_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            created = db.create_user_by_admin({"name": "Soumya", "username": "soumya_admin", "password": "secret123"})
            self.assertEqual(created["name"], "Soumya")
            logged_in = db.authenticate_user("soumya_admin", "secret123")
            self.assertIsNotNone(logged_in)
            self.assertEqual(logged_in["username"], "soumya_admin")
            self.assertEqual(db.get_current_user()["username"], "soumya_admin")

    def test_database_manager_authenticates_user_by_username_and_password_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.create_user_by_admin({"name": "Soumya", "username": "soumya_admin", "password": "secret123"})

            logged_in = db.authenticate_user("soumya_admin", "secret123")

            self.assertIsNotNone(logged_in)
            self.assertEqual(logged_in["name"], "Soumya")

    def test_database_manager_tracks_total_collection_by_followup_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            db = DatabaseManager(db_path)
            db.initialize()
            db.create_user_by_admin({"name": "Soumya", "username": "soumya_admin", "password": "secret123"})
            db.authenticate_user("soumya_admin", "secret123")
            db.sync_party_data("Invoice Co", [{"party_name": "ABC", "pending_amount": 100, "overdue_amount": 100}])
            row = db.get_dashboard_rows(company_name="Invoice Co")[0]

            first_save = dict(row)
            first_save["followup_by"] = "Soumya"
            first_save["today_receipt"] = 125
            db.save_followup("Invoice Co", first_save)

            second_save = dict(db.get_dashboard_rows(company_name="Invoice Co")[0])
            second_save["followup_by"] = "Soumya"
            second_save["today_receipt"] = 75
            db.save_followup("Invoice Co", second_save)

            self.assertEqual(db.get_total_collection_for_user("Soumya"), 200.0)
            current_user = db.get_current_user()
            self.assertIsNotNone(current_user)
            self.assertEqual(float(current_user.get("total_collection", 0) or 0), 200.0)

    def test_initialize_migrates_legacy_users_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "followups.db"
            import sqlite3

            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT NOT NULL UNIQUE,
                    email TEXT NOT NULL UNIQUE,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    last_login_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()
            conn.close()

            db = DatabaseManager(db_path)
            db.initialize()
            created = db.create_user_by_admin({"name": "Legacy User", "username": "legacy_admin", "password": "pass123"})
            self.assertEqual(created["username"], "legacy_admin")

    def test_main_window_resolves_followup_by_from_logged_in_user(self):
        self.assertEqual(
            MainWindow._resolve_followup_by_value({"followup_by": ""}, {"name": "Soumya"}),
            "Soumya",
        )
        self.assertEqual(
            MainWindow._resolve_followup_by_value({"followup_by": "Existing User"}, {"name": "Soumya"}),
            "Existing User",
        )

    def test_main_window_hides_overdue_amount_until_due_date_is_exceeded(self):
        self.assertEqual(
            MainWindow._display_overdue_amount({"pending_amount": 500, "overdue_amount": 500, "overdue_days": 0, "due_date": "2999-01-01"}),
            "",
        )
        self.assertEqual(
            MainWindow._display_overdue_amount({"pending_amount": 500, "overdue_amount": 500, "overdue_days": 1, "due_date": "2999-01-01"}),
            "",
        )
        self.assertEqual(
            MainWindow._display_overdue_amount({"pending_amount": 500, "overdue_amount": 123, "overdue_days": 2, "due_date": "2999-01-01"}),
            "500.00",
        )
        self.assertEqual(
            MainWindow._display_overdue_amount({"pending_amount": 500, "overdue_amount": 0, "overdue_days": 0, "due_date": "2000-01-01"}),
            "500.00",
        )

    def test_main_window_groups_repeated_party_rows_for_display(self):
        grouped = MainWindow._prepare_grouped_rows(
            [
                {"party_name": "ABC", "company_name": "Main Co", "invoice_number": "INV-001", "contact_person": "Soumya", "mobile_no": "9830469233"},
                {"party_name": "ABC", "company_name": "Main Co", "invoice_number": "INV-002", "contact_person": "Soumya", "mobile_no": "9830469233"},
                {"party_name": "XYZ", "company_name": "Main Co", "invoice_number": "INV-003", "contact_person": "Other", "mobile_no": "9999999999"},
            ]
        )

        self.assertEqual(grouped[0]["_display_sr_no"], 1)
        self.assertEqual(grouped[0]["_display_party_name"], "ABC")
        self.assertEqual(grouped[0]["_display_company_name"], "Main Co")
        self.assertEqual(grouped[0]["_display_contact_person"], "Soumya")
        self.assertEqual(grouped[0]["_display_mobile_no"], "9830469233")
        self.assertEqual(grouped[1]["_display_sr_no"], "")
        self.assertEqual(grouped[1]["_display_party_name"], "")
        self.assertEqual(grouped[1]["_display_company_name"], "")
        self.assertEqual(grouped[1]["_display_contact_person"], "")
        self.assertEqual(grouped[1]["_display_mobile_no"], "")
        self.assertEqual(grouped[2]["_display_sr_no"], 2)
        self.assertEqual(grouped[2]["_display_party_name"], "XYZ")
        self.assertEqual(grouped[2]["_display_contact_person"], "Other")

    def test_main_window_displays_only_primary_contact_value(self):
        self.assertEqual(MainWindow._display_primary_text("Soumya\nSvs\nBnfgxnxgfn"), "Soumya")
        self.assertEqual(MainWindow._display_primary_text("9830469233\n6764747776"), "9830469233")

    def test_main_window_previous_remarks_uses_due_roll_display_logic(self):
        tomorrow = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
        today = date.today().strftime("%d-%m-%Y")

        self.assertEqual(
            MainWindow._display_previous_remarks(
                {
                    "payment_remarks": "Imported from Tally",
                    "followup_remarks": "Called customer, promised payment Monday",
                    "next_followup_date": tomorrow,
                }
            ),
            "Imported from Tally",
        )
        self.assertEqual(
            MainWindow._display_current_followup_remarks(
                {
                    "payment_remarks": "Imported from Tally",
                    "followup_remarks": "Called customer, promised payment Monday",
                    "next_followup_date": tomorrow,
                }
            ),
            "Called customer, promised payment Monday",
        )

        self.assertEqual(
            MainWindow._display_previous_remarks(
                {
                    "payment_remarks": "Imported from Tally",
                    "followup_remarks": "Called customer, promised payment Monday",
                    "next_followup_date": today,
                }
            ),
            "Imported from Tally",
        )
        self.assertEqual(
            MainWindow._display_current_followup_remarks(
                {
                    "payment_remarks": "Imported from Tally",
                    "followup_remarks": "Called customer, promised payment Monday",
                    "next_followup_date": today,
                }
            ),
            "Called customer, promised payment Monday",
        )

    def test_main_window_builds_search_suggestions_from_companies_and_parties(self):
        suggestions = MainWindow._build_search_suggestions(
            ["TDL Testing Co.", "Another Company", "TDL Testing Co."],
            [
                {"party_name": "ABC Traders"},
                {"party_name": "Beta Supplies"},
                {"party_name": "ABC Traders"},
            ],
        )
        self.assertEqual(suggestions, ["ABC Traders", "Another Company", "Beta Supplies", "TDL Testing Co."])

    def test_main_window_calculates_party_totals_for_followup(self):
        totals = MainWindow._calculate_party_totals(
            [
                {"company_name": "Main Co", "party_name": "ABC", "pending_amount": 100, "overdue_amount": 40},
                {"company_name": "Main Co", "party_name": "ABC", "pending_amount": 200, "overdue_amount": 60},
                {"company_name": "Main Co", "party_name": "XYZ", "pending_amount": 300, "overdue_amount": 70},
            ],
            {"company_name": "Main Co", "party_name": "ABC"},
        )
        self.assertEqual(totals["pending_amount"], 300.0)
        self.assertEqual(totals["overdue_amount"], 100.0)

    def test_main_window_table_does_not_show_company_column(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        table = MainWindow._make_table(MainWindow.__new__(MainWindow))
        headers = [table.horizontalHeaderItem(index).text() for index in range(table.columnCount())]
        self.assertNotIn("Company", headers)
        table.deleteLater()

    def test_open_selected_followup_creates_independent_window(self):
        import os
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QApplication, QMainWindow

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])

        row = {
            "party_name": "ABC",
            "company_name": "Main Co",
            "invoice_number": "INV-1",
            "pending_amount": 100,
            "overdue_amount": 100,
            "outstanding_type": "Receivables",
            "sync_key": "abc-1",
        }

        class FakeDB:
            def get_company(self, _name):
                return {"settings": {}}

            def get_followup_history(self, *_args, **_kwargs):
                return []

            def get_dashboard_rows(self, *_args, **_kwargs):
                return [dict(row)]

        window = QMainWindow()
        window.current_user = {"name": "Soumya"}
        window.db = FakeDB()
        window.reminders = ReminderService()
        window.followup_windows = []
        window._selected_row_data = lambda from_today=False: dict(row)
        window._resolve_followup_by_value = lambda item, current_user=None: str(item.get("followup_by", "") or "Soumya")
        window._calculate_party_totals = lambda rows, target: MainWindow._calculate_party_totals(rows, target)
        window._save_followup_from_dialog = lambda *_args, **_kwargs: None
        window._release_followup_window = lambda *_args, **_kwargs: None

        MainWindow.open_selected_followup(window)

        self.assertEqual(len(window.followup_windows), 1)
        dialog = window.followup_windows[0]
        self.assertIsNone(dialog.parentWidget())
        self.assertTrue(bool(dialog.windowFlags() & Qt.Window))
        dialog.close()
        window.close()

    def test_followup_dialog_extracts_up_to_five_contact_rows(self):
        rows = FollowUpDialog._extract_contact_rows(
            "Soumya\nSvs\nBnfgxnxgfn",
            "9830469233\n6764747776\n4573635657\n1111111111\n2222222222\n3333333333",
        )
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0], ("Soumya", "9830469233"))
        self.assertEqual(rows[1], ("Svs", "6764747776"))
        self.assertEqual(rows[2], ("Bnfgxnxgfn", "4573635657"))
        self.assertEqual(rows[4], ("", "2222222222"))

    def test_followup_dialog_scroll_and_date_picker_helpers_exist(self):
        self.assertTrue(hasattr(FollowUpDialog, "_open_calendar_popup"))

    def test_followup_dialog_keeps_only_allowed_fields_editable(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        dialog = FollowUpDialog(
            {
                "party_name": "ABC",
                "company_name": "Main Co",
                "followup_by": "Soumya",
                "contact_person": "Ajoy Sarkar",
                "mobile_no": "9800871505",
                "email": "test@example.com",
                "invoice_number": "INV-1",
                "invoice_date": "2026-04-19",
                "credit_period": "30 Days",
                "today_receipt": 0,
                "pending_amount": 100,
                "overdue_amount": 100,
                "overdue_days": 5,
                "payment_remarks": "Imported",
            },
            [],
            ReminderService(),
            {},
            current_user={"name": "Soumya"},
            party_rows=[
                {"party_name": "ABC", "invoice_number": "INV-1", "invoice_date": "2026-04-19", "overdue_amount": 100, "overdue_days": 5, "payment_remarks": "Imported"},
                {"party_name": "ABC", "invoice_number": "INV-2", "invoice_date": "2026-04-20", "overdue_amount": 200, "overdue_days": 8, "payment_remarks": "Imported second"},
            ],
        )
        self.assertTrue(dialog.followup_by.isReadOnly())
        self.assertTrue(dialog.contact_person.isReadOnly())
        self.assertTrue(dialog.mobile_no.isReadOnly())
        self.assertTrue(dialog.email.isReadOnly())
        self.assertTrue(dialog.invoice_number.isReadOnly())
        self.assertTrue(dialog.invoice_date.isReadOnly())
        self.assertTrue(dialog.credit_period.isReadOnly())
        self.assertFalse(dialog.today_receipt.isReadOnly())
        self.assertTrue(dialog.pending_amount.isReadOnly())
        self.assertTrue(dialog.overdue_amount.isReadOnly())
        self.assertTrue(dialog.payment_remarks.isReadOnly())
        self.assertFalse(dialog.followup_remarks.isReadOnly())
        self.assertTrue(dialog.next_date.isEnabled())
        self.assertTrue(dialog.next_time.isEnabled())
        self.assertTrue(dialog.channel.isEnabled())
        self.assertTrue(dialog.status.isEnabled())
        self.assertEqual(dialog.due_bills_table.rowCount(), 2)
        dialog.due_bills_table.selectRow(1)
        dialog._sync_selected_due_bill(1, 0)
        self.assertEqual(dialog.invoice_number.text(), "INV-2")
        self.assertEqual(dialog.overdue_amount.text(), "200")
        dialog.close()

    def test_followup_dialog_uses_highlight_theme(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        dialog = FollowUpDialog(
            {
                "party_name": "ABC",
                "company_name": "Main Co",
                "pending_amount": 100,
                "overdue_amount": 100,
                "followup_by": "Soumya",
            },
            [],
            ReminderService(),
            {},
            current_user={"name": "Soumya"},
        )
        self.assertEqual(dialog.objectName(), "followupDialog")
        self.assertIn("#fff7ed", dialog.styleSheet())
        dialog.close()

    def test_followup_dialog_previous_remarks_show_date_and_time(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        dialog = FollowUpDialog(
            {
                "party_name": "ABC",
                "company_name": "Main Co",
                "followup_by": "Soumya",
                "payment_remarks": "Please follow up next week",
                "followup_at": "2026-04-20 14:35:00",
            },
            [],
            ReminderService(),
            {},
            current_user={"name": "Soumya"},
        )
        self.assertIn("20-04-2026", dialog.payment_remarks.toPlainText())
        self.assertIn("02:35 PM", dialog.payment_remarks.toPlainText())
        self.assertIn("Please follow up next week", dialog.payment_remarks.toPlainText())
        dialog.close()

    def test_followup_dialog_blank_next_date_defaults_to_next_day(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        dialog = FollowUpDialog(
            {
                "party_name": "ABC",
                "company_name": "Main Co",
                "followup_by": "Soumya",
            },
            [],
            ReminderService(),
            {},
            current_user={"name": "Soumya"},
        )
        self.assertEqual(
            dialog._initial_next_date().toString("dd-MM-yyyy"),
            (date.today() + timedelta(days=1)).strftime("%d-%m-%Y"),
        )
        dialog.close()

    def test_followup_dialog_payload_keeps_salesperson_from_row(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        dialog = FollowUpDialog(
            {
                "party_name": "ABC",
                "company_name": "Main Co",
                "followup_by": "Soumya",
                "salesperson": "Removed From UI",
                "mobile_no": "9876543210",
            },
            [],
            ReminderService(),
            {},
            current_user={"name": "Soumya"},
        )
        payload = dialog.get_payload()
        self.assertEqual(payload["salesperson"], "Removed From UI")
        dialog.close()

    def test_followup_dialog_payload_uses_effective_previous_remarks_when_due(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        dialog = FollowUpDialog(
            {
                "party_name": "ABC",
                "company_name": "Main Co",
                "followup_by": "Soumya",
                "payment_remarks": "Imported from Tally",
                "followup_remarks": "Pending remark from yesterday",
                "next_followup_date": (date.today() - timedelta(days=1)).strftime("%d-%m-%Y"),
            },
            [],
            ReminderService(),
            {},
            current_user={"name": "Soumya"},
        )
        dialog.followup_remarks.setPlainText("Fresh remark after reopening")
        payload = dialog.get_payload()
        self.assertEqual(payload["payment_remarks"], "Pending remark from yesterday")
        self.assertEqual(payload["followup_remarks"], "Fresh remark after reopening")
        dialog.close()

    def test_followup_dialog_save_preserves_invoice_identity_and_updates_due_remarks(self):
        import os
        from PyQt5.QtWidgets import QApplication

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])

        with tempfile.TemporaryDirectory() as tmp:
            db = DatabaseManager(Path(tmp) / "followups.db")
            db.initialize()
            db.sync_party_data(
                "Invoice Co",
                [
                    {
                        "party_name": "ABC",
                        "invoice_number": "INV-001",
                        "invoice_date": "2026-05-10",
                        "pending_amount": 100,
                        "overdue_amount": 100,
                        "payment_remarks": "Imported from Tally",
                    }
                ],
            )

            row = db.get_dashboard_rows(company_name="Invoice Co")[0]
            row["followup_remarks"] = "Pending remark from previous cycle"
            row["next_followup_date"] = (date.today() + timedelta(days=1)).strftime("%d-%m-%Y")
            row["next_followup_time"] = "11:15 AM"
            row["status"] = "Pending"
            row["channel_used"] = "Call"
            db.save_followup("Invoice Co", row)

            with closing(db.connect()) as conn:
                conn.execute(
                    "UPDATE followups SET next_followup_date = ? WHERE company_name = ? AND party_name = ?",
                    (date.today().strftime("%d-%m-%Y"), "Invoice Co", "ABC"),
                )
                conn.commit()

            selected = db.get_dashboard_rows(company_name="Invoice Co")[0]
            history = db.get_followup_history(
                "Invoice Co",
                "ABC",
                selected.get("sync_key", ""),
                selected.get("invoice_number", ""),
                selected.get("invoice_date", ""),
            )
            dialog = FollowUpDialog(
                selected,
                history,
                ReminderService(),
                {},
                current_user={"name": "Soumya"},
            )

            self.assertEqual(dialog.invoice_date.text(), "10-05-2026")
            dialog.followup_remarks.setPlainText("Fresh remark entered on due date")
            dialog.next_date.setDate(dialog.next_date.date().addDays(2))
            payload = dialog.get_payload()

            self.assertEqual(payload["invoice_date"], "2026-05-10")

            db.save_followup("Invoice Co", payload)

            refreshed = db.get_dashboard_rows(company_name="Invoice Co")
            self.assertEqual(len(refreshed), 1)
            self.assertEqual(refreshed[0]["payment_remarks"], "Pending remark from previous cycle")
            self.assertEqual(refreshed[0]["followup_remarks"], "Fresh remark entered on due date")

            rehistory = db.get_followup_history(
                "Invoice Co",
                "ABC",
                refreshed[0].get("sync_key", ""),
                refreshed[0].get("invoice_number", ""),
                refreshed[0].get("invoice_date", ""),
            )
            self.assertEqual(rehistory[0]["payment_remarks"], "Pending remark from previous cycle")
            self.assertEqual(rehistory[0]["followup_remarks"], "Fresh remark entered on due date")
            dialog.close()

    def test_reminder_service_opens_whatsapp_with_mobile(self):
        import webbrowser

        service = ReminderService()
        row = {"party_name": "ABC", "mobile_no": "9876543210", "company_name": "My Co", "pending_amount": 100}
        original_open = webbrowser.open
        try:
            webbrowser.open = lambda *_args, **_kwargs: True
            message = service.open_whatsapp_web(row)
        finally:
            webbrowser.open = original_open
        self.assertIn("WhatsApp Web opened", message)

    def test_reminder_service_uses_first_mobile_from_multi_value_list(self):
        import webbrowser

        opened = []
        service = ReminderService()
        row = {"party_name": "ABC", "mobile_no": "9876543210\n9123456789", "company_name": "My Co", "pending_amount": 100}
        original_open = webbrowser.open
        try:
            webbrowser.open = lambda url, *_args, **_kwargs: opened.append(url) or True
            service.open_whatsapp_web(row)
        finally:
            webbrowser.open = original_open
        self.assertTrue(opened)
        self.assertIn("919876543210", opened[0])

    def test_reminder_service_sms_reports_gateway_requirement(self):
        service = ReminderService()
        with self.assertRaises(ValueError):
            service.send_sms({}, {})

    def test_reminder_service_signature_prefers_company_profile_values(self):
        service = ReminderService()
        row = {
            "party_name": "ABC",
            "pending_amount": 100,
            "company_name": "Fallback Company",
            "company_mailing_name": "Soraj Instruments & Control Enterprise",
            "company_address": "Shed-B1, Durgapur Industrial Park",
        }
        message = service.build_message(row)
        self.assertIn("With Best Regards,", message)
        self.assertIn("Soraj Instruments & Control Enterprise", message)
        self.assertIn("Shed-B1, Durgapur Industrial Park", message)


if __name__ == "__main__":
    unittest.main()
