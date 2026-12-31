# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from audit_evidence_checker.core import InputError, SCHEMAS, reconcile
from audit_evidence_checker.report import safe_csv, write_reports


ROOT = Path(__file__).resolve().parents[1]


def baseline():
    return {
        "contracts": [["C1", "V1", "RUB", "100.00"]],
        "invoices": [["I1", "C1", "V1", "INV-1", "RUB", "2026-01-01", "2", "20", "40.00"]],
        "acts": [["A1", "I1", "V1", "RUB", "2026-01-02", "40.00"]],
        "payments": [["P1", "I1", "V1", "RUB", "2026-01-03", "REF-1", "40.00"]],
    }


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input = self.root / "source"
        self.input.mkdir()
        self.rows = baseline()

    def run_reconcile(self):
        for table, columns in SCHEMAS.items():
            with (self.input / f"{table}.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(columns)
                w.writerows(self.rows[table])
        return reconcile(self.input)

    def flags(self):
        return {f["rule"]: f for f in self.run_reconcile()["findings"]}

    def test_clean_and_exact_money(self):
        self.assertEqual(self.flags(), {})
        self.rows["invoices"][0][6:] = ["3", "0.3333", "1.00"]
        self.rows["acts"][0][-1] = "1.00"
        self.rows["payments"][0][-1] = "1.00"
        self.assertEqual(self.flags(), {})

    def test_valid_partial_payments_and_acts(self):
        self.rows["acts"][0][-1] = "15.00"
        self.rows["acts"].append(["A2", "I1", "V1", "RUB", "2026-01-03", "25.00"])
        self.rows["payments"][0][-1] = "15.00"
        self.rows["payments"].append(["P2", "I1", "V1", "RUB", "2026-01-04", "REF-2", "25.00"])
        self.assertEqual(self.flags(), {})

    def test_duplicate_invoice_normalized_and_group_amount(self):
        self.rows["invoices"].append(["I2", "C1", "V1", " inv-1 ", "RUB", "2026-01-01", "2", "20", "40.00"])
        d = self.flags()["DUPLICATE_INVOICE"]
        self.assertEqual(d["amount"], "80.00")
        self.assertEqual([r["id"] for r in d["evidence"]], ["I1", "I2"])
        self.assertIn("not necessarily loss", d["amount_basis"])

    def test_duplicate_group_not_cross_vendor_or_currency(self):
        self.rows["contracts"] += [["C2", "V2", "RUB", "100"], ["C3", "V1", "USD", "100"]]
        self.rows["invoices"] += [
            ["I2", "C2", "V2", "inv-1", "RUB", "2026-01-01", "2", "20", "40"],
            ["I3", "C3", "V1", "inv-1", "USD", "2026-01-01", "2", "20", "40"],
        ]
        self.assertNotIn("DUPLICATE_INVOICE", self.flags())

    def test_duplicate_payment_reference(self):
        self.rows["payments"][0][-1] = "20.00"
        self.rows["payments"].append(["P2", "I1", "V1", "RUB", "2026-01-03", "ref-1", "20.00"])
        f = self.flags()
        self.assertEqual(set(f), {"DUPLICATE_BANK_REF"})
        self.assertEqual(f["DUPLICATE_BANK_REF"]["amount"], "40.00")

    def test_arithmetic_difference(self):
        self.rows["invoices"][0][-1] = "41.23"
        f = self.flags()["INVOICE_ARITHMETIC"]
        self.assertEqual(f["amount"], "1.23")
        self.assertEqual(f["evidence"], [{"file": "invoices.csv", "line": 2, "id": "I1"}])

    def test_invoice_and_payment_contract_limit_separately(self):
        self.rows["contracts"][0][-1] = "30"
        f = self.flags()
        self.assertEqual(set(f), {"INVOICE_LIMIT", "PAYMENT_LIMIT"})
        self.assertEqual(f["INVOICE_LIMIT"]["amount"], "10.00")
        self.assertEqual(f["PAYMENT_LIMIT"]["amount"], "10.00")

    def test_payment_with_no_act(self):
        self.rows["acts"] = []
        f = self.flags()
        self.assertEqual(set(f), {"MISSING_ACT"})
        self.assertEqual(f["MISSING_ACT"]["amount"], "40.00")
        self.assertIn("supplied register", f["MISSING_ACT"]["amount_basis"])

    def test_unpaid_invoice_has_no_missing_act_flag(self):
        self.rows["acts"] = []
        self.rows["payments"] = []
        self.assertEqual(self.flags(), {})

    def test_overpayment_and_acceptance_gap(self):
        self.rows["payments"][0][-1] = "45"
        self.rows["acts"][0][-1] = "33"
        f = self.flags()
        self.assertEqual(set(f), {"OVERPAID_INVOICE", "ACCEPTANCE_GAP"})
        self.assertEqual(f["OVERPAID_INVOICE"]["amount"], "5.00")
        self.assertEqual(f["ACCEPTANCE_GAP"]["amount"], "12.00")

    def test_act_exceeds_invoice(self):
        self.rows["acts"][0][-1] = "45"
        self.assertEqual(self.flags()["ACT_EXCEEDS_INVOICE"]["amount"], "5.00")

    def test_invalid_links_excluded(self):
        self.rows["contracts"][0][-1] = "10"
        self.rows["invoices"][0][2] = "WRONG"
        self.rows["acts"][0][2] = "WRONG"
        self.rows["payments"][0][3] = "USD"
        f = self.flags()
        self.assertEqual(set(f), {"INVOICE_LINK", "PAYMENT_LINK"})
        report = self.run_reconcile()
        self.assertEqual(report["counts"]["unmatched_payments"], 1)
        self.assertNotIn("PAYMENT_LIMIT", f)
        self.assertNotIn("INVOICE_LIMIT", f)
        self.rows["acts"][0][1] = "missing"
        self.assertIn("ACT_LINK", self.flags())

    def test_duplicate_primary_id_blocks_run(self):
        self.rows["invoices"].append(self.rows["invoices"][0][:])
        with self.assertRaisesRegex(InputError, r"invoices.csv:3: duplicate primary ID"):
            self.run_reconcile()

    def test_invalid_decimal_and_date_block_run(self):
        for bad in ("NaN", "-1", "1,000", "1e3", "3.1416", "inf"):
            with self.subTest(value=bad):
                self.rows["payments"][0][-1] = bad
                with self.assertRaisesRegex(InputError, "nonnegative"):
                    self.run_reconcile()
        self.rows["payments"][0][-1] = "40"
        self.rows["invoices"][0][5] = "2026-02-31"
        with self.assertRaisesRegex(InputError, "invoices.csv:2:"):
            self.run_reconcile()

    def test_exact_physical_line_number_and_hash(self):
        self.rows["invoices"][0][-1] = "41"
        self.run_reconcile()
        p = self.input / "invoices.csv"
        header, body = p.read_text().splitlines()
        p.write_text(header + "\n\n" + body + "\n", encoding="utf-8")
        report = reconcile(self.input)
        flag = next(x for x in report["findings"] if x["rule"] == "INVOICE_ARITHMETIC")
        self.assertEqual(flag["evidence"][0]["line"], 3)
        m = next(x for x in report["sources"] if x["file"] == "invoices.csv")
        self.assertEqual(m["sha256"], hashlib.sha256(p.read_bytes()).hexdigest())

    def test_control_characters_rejected_before_trimming(self):
        self.rows["invoices"][0][3] = "INV-1\n"
        with self.assertRaisesRegex(InputError, "no control characters"):
            self.run_reconcile()
        self.rows["invoices"][0][3] = "\tINV-1"
        with self.assertRaisesRegex(InputError, "no control characters"):
            self.run_reconcile()

    def test_missing_and_malformed_file(self):
        self.run_reconcile()
        (self.input / "acts.csv").unlink()
        with self.assertRaisesRegex(InputError, "acts.csv"):
            reconcile(self.input)
        self.run_reconcile()
        (self.input / "acts.csv").write_text("x,y,z\n", encoding="utf-8")
        with self.assertRaisesRegex(InputError, "header must be"):
            reconcile(self.input)

    def test_reports_and_no_overwrite(self):
        self.rows["acts"] = []
        report = self.run_reconcile()
        out = self.root / "reports"
        write_reports(report, out)
        self.assertEqual(json.loads((out / "findings.json").read_text()), report)
        with (out / "findings.csv").open(encoding="utf-8-sig") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(row["rule"], "MISSING_ACT")
        self.assertIn("invoices.csv:2", row["evidence"])
        self.assertIn("MISSING", (out / "summary.md").read_text())
        with self.assertRaisesRegex(ValueError, "empty directory"):
            write_reports(report, out)
        self.assertEqual(safe_csv("=SUM(A1:A3)"), "'=SUM(A1:A3)")
        self.assertEqual(safe_csv("  @something"), "'  @something")

    def test_cli_end_to_end_exit_codes_and_integrity(self):
        source = ROOT / "examples" / "synthetic"
        before = {p.name: p.read_bytes() for p in source.glob("*.csv")}
        out = self.root / "out"
        cmd = [sys.executable, "-m", "audit_evidence_checker", "--input", str(source), "--output", str(out)]
        result = subprocess.run(cmd + ["--fail-on-high"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads((out / "findings.json").read_text())
        self.assertEqual(report["counts"]["findings"], 5)
        self.assertEqual(report["counts"]["matched_payments"], 6)
        self.assertEqual({p.name: p.read_bytes() for p in source.glob("*.csv")}, before)
        retry = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(retry.returncode, 2)
        self.assertNotIn("Traceback", retry.stderr)


if __name__ == "__main__":
    unittest.main()
