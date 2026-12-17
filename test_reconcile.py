"""Behavior checks for the local reconciliation tool."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from reconcile import ROOT, TEMPLATE, cents, match, read_rows, render, write_reports


class MatchTests(unittest.TestCase):
    def run_batch(self, invoices, payments):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "batch.csv"
            path.write_text("id,account,currency,amount\n" + invoices, encoding="utf-8")
            ledger = read_rows(path)
            path.write_text("id,account,currency,amount,reference\n" + payments, encoding="utf-8")
            return match(ledger, read_rows(path, payments=True))

    def test_precise_amounts(self):
        self.assertEqual(cents("90071992547409.93"), 9007199254740993)
        self.assertEqual(cents("1.2"), 120)
        for bad in ["-1", "NaN", "1e2", "0", "3.999", "1,000", "1.", ""]:
            with self.subTest(bad), self.assertRaises(ValueError):
                cents(bad)

    def test_duplicate_payment_counted_once(self):
        batch = self.run_batch("I,A,USD,1", "P,A,USD,1,I\nP,A,USD,1.00,I")
        self.assertEqual(batch["duplicates"], 1)
        self.assertEqual([r["status"] for r in batch["rows"]], ["proposed"])

    def test_ambiguous_id_or_bad_input_aborts(self):
        for inv, pay in [
            ("I,A,USD,1\nI,A,USD,1", "P,A,USD,1,I"),
            ("I,A,USD,1", "P,A,USD,1,I\nP,A,USD,2,I"),
            ("I,A,USD,1", "P,A,JPY,1,I"),
            ("I,A,USD,1", "P,A,USD,1"),
            ("I,A,USD,1", "P,,USD,1,I"),
        ]:
            with self.subTest(inv=inv, pay=pay), self.assertRaises(ValueError):
                self.run_batch(inv, pay)

    def test_competing_claims_held_in_either_order(self):
        first, second = "P,A,USD,1,I", "Q,A,USD,2,I"
        batch = self.run_batch("I,A,USD,1", first + "\n" + second)
        self.assertEqual(batch, self.run_batch("I,A,USD,1", second + "\n" + first))
        self.assertEqual([r["status"] for r in batch["rows"]], ["review", "review"])

    def test_known_reference_requires_full_agreement(self):
        for wrong in ["A,USD,2", "B,USD,1", "A,CAD,1"]:
            with self.subTest(wrong):
                batch = self.run_batch("I,A,USD,1", f"P,{wrong},I")
                self.assertEqual(batch["rows"][0]["status"], "review")

    def test_missing_reference_never_proposed(self):
        candidates = self.run_batch("J,A,USD,1\nI,A,USD,1", "P,A,USD,1,")["rows"][0]
        self.assertEqual(candidates["candidates"], ["I", "J"])
        self.assertEqual(candidates["status"], "review")
        single = self.run_batch("J,A,USD,1", "P,A,USD,1,")["rows"][0]
        self.assertEqual(single["status"], "review")

    def test_unknown_or_unrelated_payment(self):
        batch = self.run_batch("I,A,USD,1", "P,A,USD,1,K\nQ,A,EUR,1,")
        self.assertEqual([r["status"] for r in batch["rows"]], ["unmatched", "unmatched"])

    def test_html_is_escaped(self):
        batch = self.run_batch("I,A,USD,1", "P,<script>,USD,1,</script>")
        html = render(batch, sample=False)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;/script&gt;", html)
        self.assertNotIn("Synthetic", html)

    def test_output_cannot_replace_inputs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("report.html", "results.json"):
                source = root / name
                source.write_text("input", encoding="utf-8")
                with self.subTest(name), self.assertRaises(ValueError):
                    write_reports(root, {}, "report", (source,))
                self.assertEqual(source.read_text(encoding="utf-8"), "input")

    def test_report_directory_leaves_previous_json_untouched(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "results.json"
            data.write_bytes(b'{"previous": true}')
            (root / "report.html").mkdir()
            with self.assertRaises(ValueError):
                write_reports(root, {}, "report", ())
            self.assertEqual(data.read_bytes(), b'{"previous": true}')

    def test_output_does_not_replace_template(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copy(ROOT / "reconcile.py", root)
            shutil.copy(TEMPLATE, root)
            shutil.copytree(ROOT / "samples", root / "samples")
            subprocess.run(
                [sys.executable, "-B", "reconcile.py", "--out", "."],
                cwd=root, check=True, capture_output=True,
            )
            self.assertEqual((root / TEMPLATE.name).read_bytes(), TEMPLATE.read_bytes())
            self.assertIn("PAY-701", (root / "report.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
