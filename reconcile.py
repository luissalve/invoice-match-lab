"""Build an offline review queue from invoices and incoming payments."""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from html import escape
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "report.template.html"
LABELS = {"review": "Review", "unmatched": "Unmatched", "proposed": "Proposed"}


@dataclass(frozen=True)
class Entry:
    id: str
    account: str
    currency: str
    amount_cents: int
    reference: str = ""

    @property
    def key(self):
        return self.account, self.currency, self.amount_cents

    @property
    def money(self):
        whole, fraction = divmod(self.amount_cents, 100)
        return f"{self.currency} {whole:,}.{fraction:02d}"


def cents(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,2})?", value):
        raise ValueError("expected a decimal amount with up to two fractional digits")
    whole, _, fraction = value.partition(".")
    amount = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if amount == 0:
        raise ValueError("amount must be positive")
    return amount


def read_rows(path: Path, *, payments: bool = False) -> list[Entry]:
    fields = ["id", "account", "currency", "amount"]
    if payments:
        fields.append("reference")
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        if next(reader, None) != fields:
            raise ValueError(f"{path} needs the header {','.join(fields)}")
        for record in reader:
            try:
                if len(record) != len(fields):
                    raise ValueError("wrong column count")
                values = [s.strip() for s in record]
                if not all(values[:4]) or any(not s.isprintable() for s in values):
                    raise ValueError("only reference may be blank, use printable values")
                if values[2] not in {"USD", "CAD", "EUR"}:
                    raise ValueError("currency must be USD, CAD or EUR")
                rows.append(Entry(*values[:3], cents(values[3]), *values[4:]))
            except ValueError as error:
                raise ValueError(f"{path}, line {reader.line_num} — {error}") from error
    return rows


def decide(payment, invoices, by_key, claims):
    ref = payment.reference
    if not ref:
        options = sorted(by_key.get(payment.key, []))
        if options:
            return "review", "Missing reference. Confirm the invoice with the payer.", options
        return "unmatched", "No reference or matching account and amount in this currency.", []
    invoice = invoices.get(ref)
    if not invoice:
        return "unmatched", "Reference missing from the ledger. Check the invoice ID.", []

    reasons = []
    if claims[ref] > 1:
        reasons.append(f"{claims[ref]} payments cite this invoice. Check for a duplicate.")
    if invoice.account != payment.account:
        reasons.append(f"Invoice belongs to {invoice.account}.")
    if invoice.key[1:] != payment.key[1:]:
        reasons.append(f"Invoice expects {invoice.money}.")
    if reasons:
        return "review", " ".join(reasons), [ref]
    return "proposed", "Reference, account, currency and amount agree.", [ref]


def match(ledger: list[Entry], payments: list[Entry]) -> dict:
    invoices = {entry.id: entry for entry in ledger}
    if len(invoices) != len(ledger):
        raise ValueError("invoice IDs must be unique")

    unique = {}
    for payment in payments:
        if unique.setdefault(payment.id, payment) != payment:
            raise ValueError(f"conflicting payment ID {payment.id}")

    # Count before deciding so input order cannot pick the winning payment.
    claims = Counter(p.reference for p in unique.values() if p.reference)
    by_key = defaultdict(list)
    for invoice in ledger:
        by_key[invoice.key].append(invoice.id)

    rows = []
    for payment in sorted(unique.values(), key=lambda p: p.id):
        status, reason, candidates = decide(payment, invoices, by_key, claims)
        rows.append({
            **asdict(payment), "amount": payment.money, "status": status,
            "reason": reason, "candidates": candidates,
        })
    return {"invoices": len(ledger), "duplicates": len(payments) - len(rows), "rows": rows}


def render_row(row):
    status = row["status"]
    invoice = row["reference"] or ", ".join(row["candidates"]) or "None"
    hint = "Reference" if row["reference"] else "Possible invoices"
    return (
        f'<tr data-status="{status}">'
        f'<td><strong>{escape(row["account"])}</strong><small>{escape(row["id"])}</small></td>'
        f'<td class="money">{escape(row["amount"])}</td>'
        f'<td>{escape(invoice)}<small>{hint}</small></td>'
        f'<td><span class="{status}">{LABELS[status]}</span></td>'
        f'<td class="reason">{escape(row["reason"])}</td></tr>'
    )


def render(batch: dict, *, sample: bool) -> str:
    rows = batch["rows"]
    counts = Counter(r["status"] for r in rows)
    template = Template(TEMPLATE.read_text(encoding="utf-8"))
    return template.substitute(
        source="Synthetic sample" if sample else "Local CSV files",
        total=len(rows), invoices=batch["invoices"], duplicates=batch["duplicates"],
        records="\n".join(render_row(row) for row in rows),
        **{status: counts[status] for status in LABELS},
    )


def write_reports(folder: Path, batch: dict, report: str, sources: tuple[Path, ...]):
    folder.mkdir(exist_ok=True, parents=True)
    data_path = folder / "results.json"
    html_path = folder / "report.html"
    # Check both targets before writing either, including aliases of input files.
    for target in (data_path, html_path):
        if target.is_symlink():
            raise ValueError(f"refusing to write through a symbolic link at {target}")
        if not target.exists():
            continue
        if not target.is_file():
            raise ValueError(f"output must be a regular file at {target}")
        if any(target.samefile(source) for source in sources):
            raise ValueError(f"output would overwrite an input at {target}")
    if data_path.exists() and html_path.exists() and data_path.samefile(html_path):
        raise ValueError("report and JSON output refer to the same file")
    data_path.write_text(json.dumps(batch, indent=2) + "\n", encoding="utf-8")
    html_path.write_text(report, encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--invoices", type=Path)
    parser.add_argument("--payments", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args()
    if bool(args.invoices) != bool(args.payments):
        parser.error("supply both --invoices and --payments, or neither for the demo")
    try:
        invoices_path = args.invoices or ROOT / "samples/invoices.csv"
        payments_path = args.payments or ROOT / "samples/payments.csv"
        ledger = read_rows(invoices_path)
        payments = read_rows(payments_path, payments=True)
        batch = match(ledger, payments)
        report = render(batch, sample=args.invoices is None)
        write_reports(args.out, batch, report, (invoices_path, payments_path, TEMPLATE))
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    print(f"{len(batch['rows'])} payments processed. Open {args.out / 'report.html'}")


if __name__ == "__main__":
    main()
