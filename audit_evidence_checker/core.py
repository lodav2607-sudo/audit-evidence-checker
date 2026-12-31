# SPDX-License-Identifier: AGPL-3.0-only
"""CSV loading and deterministic, explainable reconciliation rules."""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
SCHEMAS = {
    "contracts": ("contract_id", "vendor_id", "currency", "limit"),
    "invoices": ("invoice_id", "contract_id", "vendor_id", "invoice_no", "currency", "date", "quantity", "unit_price", "amount"),
    "acts": ("act_id", "invoice_id", "vendor_id", "currency", "date", "accepted_amount"),
    "payments": ("payment_id", "invoice_id", "vendor_id", "currency", "date", "bank_ref", "amount"),
}
DECIMALS = {"limit", "quantity", "unit_price", "amount", "accepted_amount"}
# Monetary control is deliberately restricted to 2-decimal currencies.
CURRENCIES = {"RUB", "USD", "EUR", "GBP", "CAD", "CHF", "AUD", "NZD", "CNY", "PLN", "SEK", "NOK", "DKK"}
RULES = {
    "INVOICE_LINK": "Invoice contract missing or vendor/currency does not match",
    "ACT_LINK": "Act invoice missing or vendor/currency does not match",
    "PAYMENT_LINK": "Payment invoice missing or vendor/currency does not match",
    "DUPLICATE_INVOICE": "Same vendor, currency and normalized invoice number",
    "DUPLICATE_BANK_REF": "Same vendor, currency and normalized bank reference",
    "INVOICE_ARITHMETIC": "Invoice amount differs from quantity × unit price",
    "INVOICE_LIMIT": "Recorded invoices exceed contract ceiling",
    "PAYMENT_LIMIT": "Recorded matched payments exceed contract ceiling",
    "OVERPAID_INVOICE": "Recorded matched payments exceed invoice amount",
    "MISSING_ACT": "Payment recorded without a matching acceptance act",
    "ACCEPTANCE_GAP": "Payments exceed recorded matching accepted amount",
    "ACT_EXCEEDS_INVOICE": "Recorded acceptance exceeds invoice amount",
}
MAX_INPUT_BYTES = 25 * 1024 * 1024
MAX_ROWS = 100_000


class InputError(ValueError):
    """Input cannot be interpreted reliably as the required register."""


@dataclass(frozen=True)
class Row:
    table: str
    line: int
    fields: dict[str, str]
    numbers: dict[str, Decimal]

    @property
    def key(self) -> str:
        return self.fields[SCHEMAS[self.table][0]]

    def ref(self) -> dict:
        return {"file": f"{self.table}.csv", "line": self.line, "id": self.key}


def fixed(n: Decimal) -> str:
    return format(n.quantize(CENT), "f")


def norm(s: str) -> str:
    return " ".join(s.split()).casefold()


def positive_decimal(s: str, name: str) -> Decimal:
    scale = 4 if name in {"quantity", "unit_price"} else 2
    # Bound digits to keep arithmetic exact at a fixed, safe precision.
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1," + str(scale) + r"})?", s):
        raise InputError(f"{name}: expected nonnegative number with up to {scale} fractional digits")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise InputError(f"{name}: invalid decimal") from exc


def read_table(path: Path, table: str) -> tuple[list[Row], dict]:
    schema = SCHEMAS[table]
    if not path.is_file() or path.is_symlink():
        raise InputError(f"{path.name}: required regular CSV file (not symlink)")
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_INPUT_BYTES + 1)
        if len(content) > MAX_INPUT_BYTES:
            raise InputError(f"{path.name}: CSV exceeds 25 MiB limit")
        digest = hashlib.sha256(content).hexdigest()
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != list(schema):
            raise InputError(f"{path.name}: header must be {','.join(schema)}")
        rows: list[Row] = []
        seen: set[str] = set()
        # reader.line_num counts physical lines; report the start of each CSV record.
        previous_line = reader.line_num
        for cells in reader:
            line = previous_line + 1
            previous_line = reader.line_num
            if not cells:
                continue
            if len(rows) >= MAX_ROWS:
                raise InputError(f"{path.name}: exceeds {MAX_ROWS} rows")
            try:
                if len(cells) != len(schema):
                    raise InputError("unexpected number of columns")
                if any(any(ord(c) < 32 or ord(c) == 127 for c in value) for value in cells):
                    raise InputError("no control characters in fields")
                strings = {k: v.strip() for k, v in zip(schema, cells)}
                if any(not value or len(value) > 255 for value in strings.values()):
                    raise InputError("all fields required; max 255 characters, no control characters")
                if strings["currency"] not in CURRENCIES:
                    raise InputError("unsupported currency; use supported uppercase code")
                if "date" in strings:
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", strings["date"]):
                        raise InputError("date must use YYYY-MM-DD")
                    date.fromisoformat(strings["date"])
                nums = {k: positive_decimal(v, k) for k, v in strings.items() if k in DECIMALS}
                if "quantity" in nums and nums["quantity"] == ZERO:
                    raise InputError("quantity must be positive")
                key = strings[schema[0]]
                if key in seen:
                    raise InputError(f"duplicate primary ID {key!r}; resolve before reconciliation")
                seen.add(key)
            except (InputError, ValueError) as exc:
                raise InputError(f"{path.name}:{line}: {exc}") from exc
            rows.append(Row(table, line, strings, nums))
        return rows, {"file": path.name, "sha256": digest, "rows": len(rows), "bytes": len(content)}
    except (OSError, UnicodeError, csv.Error) as exc:
        raise InputError(f"{path.name}: {exc}") from exc


def reconcile(folder: Path) -> dict:
    if not folder.is_dir():
        raise InputError("input directory does not exist")
    tables, sources = {}, []
    for name in SCHEMAS:
        rows, meta = read_table(folder / f"{name}.csv", name)
        tables[name] = rows
        sources.append(meta)
    contracts = {r.key: r for r in tables["contracts"]}
    invoices = {r.key: r for r in tables["invoices"]}
    by_contract: dict[str, list[Row]] = defaultdict(list)
    acts_by_invoice: dict[str, list[Row]] = defaultdict(list)
    payments_by_invoice: dict[str, list[Row]] = defaultdict(list)
    findings: list[dict] = []

    def emit(rule: str, severity: str, related: list[Row], detail: str,
             currency: str | None = None, amount: Decimal | None = None,
             basis: str = "Not quantified") -> None:
        # Keep source rows, don't expose local file paths.
        unique = {(r.table, r.line): r for r in related}
        refs = [r.ref() for r in sorted(unique.values(), key=lambda r: (r.table, r.line))]
        findings.append({
            "rule": rule, "severity": severity, "title": RULES[rule], "detail": detail,
            "currency": currency, "amount": fixed(amount) if amount is not None else None,
            "amount_basis": basis, "evidence": refs, "status": "review_required",
            "review_action": "Reconcile against original documents, authorizations and accounting records.",
        })

    def valid_link(row: Row, target: Row | None) -> bool:
        return target is not None and all(row.fields[k] == target.fields[k] for k in ("currency", "vendor_id"))

    def sum_field(rows: list[Row], field: str) -> Decimal:
        return sum((r.numbers[field] for r in rows), ZERO)

    def duplicates(rows: list[Row], field: str, rule: str) -> None:
        groups: dict[tuple[str, str, str], list[Row]] = defaultdict(list)
        for row in rows:
            groups[(row.fields["vendor_id"], row.fields["currency"], norm(row.fields[field]))].append(row)
        for (_, currency, _), group in groups.items():
            if len(group) > 1:
                # Recorded duplicate-group gross is not an estimate of overpayment.
                emit(rule, "high", group, f"{len(group)} records share the same normalized {field}.",
                     currency, sum_field(group, "amount"), "Gross recorded group amount; not necessarily loss")

    with localcontext() as ctx:
        ctx.prec = 40
        for row in tables["invoices"]:
            expected = (row.numbers["quantity"] * row.numbers["unit_price"]).quantize(CENT, rounding=ROUND_HALF_UP)
            actual = row.numbers["amount"]
            if expected != actual:
                emit("INVOICE_ARITHMETIC", "medium", [row],
                     f"Calculated {fixed(expected)}; recorded {fixed(actual)}.",
                     row.fields["currency"], abs(actual - expected), "Absolute arithmetic difference")
            target = contracts.get(row.fields["contract_id"])
            if valid_link(row, target):
                by_contract[target.key].append(row)
            else:
                emit("INVOICE_LINK", "high", [row] + ([target] if target else []),
                     "Contract missing or key fields disagree; excluded from contract totals.")
        for source_name, index, rule in (("acts", acts_by_invoice, "ACT_LINK"),
                                         ("payments", payments_by_invoice, "PAYMENT_LINK")):
            for row in tables[source_name]:
                target = invoices.get(row.fields["invoice_id"])
                if valid_link(row, target):
                    index[target.key].append(row)
                else:
                    emit(rule, "high", [row] + ([target] if target else []),
                         "Invoice missing or key fields disagree; excluded from matched totals.")
        duplicates(tables["invoices"], "invoice_no", "DUPLICATE_INVOICE")
        duplicates(tables["payments"], "bank_ref", "DUPLICATE_BANK_REF")
        for cid, contract in contracts.items():
            related_invoices = by_contract[cid]
            actual = sum_field(related_invoices, "amount")
            limit = contract.numbers["limit"]
            currency = contract.fields["currency"]
            if actual > limit:
                emit("INVOICE_LIMIT", "high", [contract] + related_invoices,
                     f"Recorded invoices {fixed(actual)} exceed registered ceiling {fixed(limit)}.",
                     currency, actual - limit, "Recorded invoice amount over ceiling")
            payments = [p for inv in related_invoices for p in payments_by_invoice[inv.key]]
            paid = sum_field(payments, "amount")
            if paid > limit:
                emit("PAYMENT_LIMIT", "high", [contract] + related_invoices + payments,
                     f"Matched payments {fixed(paid)} exceed registered ceiling {fixed(limit)}.",
                     currency, paid - limit, "Recorded payment amount over ceiling")
        for iid, inv in invoices.items():
            acts = acts_by_invoice[iid]
            payments = payments_by_invoice[iid]
            paid = sum_field(payments, "amount")
            accepted = sum_field(acts, "accepted_amount")
            invoiced = inv.numbers["amount"]
            currency = inv.fields["currency"]
            if paid > invoiced:
                emit("OVERPAID_INVOICE", "high", [inv] + payments,
                     f"Matched payments {fixed(paid)} exceed recorded invoice {fixed(invoiced)}.",
                     currency, paid - invoiced, "Recorded payments over invoice")
            if paid > ZERO and not acts:
                emit("MISSING_ACT", "high", [inv] + payments,
                     "Matched payments recorded; no matched acceptance act found in input.",
                     currency, paid, "Payments without a matched act in supplied register")
            elif paid > accepted:
                emit("ACCEPTANCE_GAP", "high", [inv] + payments + acts,
                     f"Matched payments {fixed(paid)} exceed matched acceptance {fixed(accepted)}.",
                     currency, paid - accepted, "Payments over recorded acceptance")
            if accepted > invoiced:
                emit("ACT_EXCEEDS_INVOICE", "medium", [inv] + acts,
                     f"Matched accepted amount {fixed(accepted)} exceeds invoice {fixed(invoiced)}.",
                     currency, accepted - invoiced, "Recorded acceptance over invoice")
    findings.sort(key=lambda f: (f["rule"], [(r["file"], r["line"]) for r in f["evidence"]]))
    for count, f in enumerate(findings, 1):
        f["finding_id"] = f"F-{count:04d}"
    matched_count = sum(map(len, payments_by_invoice.values()))
    return {
        "schema_version": 1, "tool": "audit-evidence-checker", "version": __import__("audit_evidence_checker").__version__,
        "sources": sources, "row_counts": {k: len(v) for k, v in tables.items()},
        "counts": {
            "findings": len(findings),
            "high": sum(f["severity"] == "high" for f in findings),
            "medium": sum(f["severity"] == "medium" for f in findings),
            "matched_payments": matched_count,
            "unmatched_payments": len(tables["payments"]) - matched_count,
        },
        "rules": RULES,
        "limitations": [
            "Signals are not proof of wrongdoing, legal breach or financial loss.",
            "Amounts overlap across signals and must not be added.",
            "Only supplied CSV registers are considered; originals and completeness require manual verification.",
            "No foreign exchange, tax treatment, refunds, netting, contract amendments or authorization checks.",
            "Matching acts are evaluated across the supplied dataset, not as of each payment date; later acceptance does not establish timely acceptance.",
        ],
        "findings": findings,
    }
