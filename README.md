# Audit Evidence Checker

**Offline, explainable reconciliation of contract, invoice, acceptance and payment registers.**

Maintainer: Александр Владимирович Лодягин. License: **AGPL-3.0-only** ([full license](LICENSE)).  
Версия 0.1.0 (предварительный MVP) · [Русская документация](README.ru.md) · [Design & data contract](DESIGN.md)

An internal-audit triage utility for analysts and auditors who need reproducible tests of financial and operational records. It reads four CSV exports, cross-checks records and amounts, and produces a source-referenced findings register for manual review. No LLM calls, telemetry, cloud connections, commercial SDKs or third-party Python libraries.

> This is an initial, experimental release. It is not a legal opinion, statutory audit, fraud detector, automated decision system, or proof of financial damage. Use properly authorized exports in a controlled environment. The bundled example is entirely synthetic.

## Quick start

Requires Python 3.10+; run commands from the extracted project's root.

```sh
python -m audit_evidence_checker --input examples/synthetic --output reports
python -m unittest discover -s tests -v
```

On Windows, use `py -3` if `python` is not recognized. Output must be a new or empty directory. A repeat run should use a different output folder. Input files are not modified. For a CI-style check, add `--fail-on-high` to the CLI. Exit codes: 0 = completed; 1 = completed with high-priority signals and option enabled; 2 = invalid input/output or I/O error.

### Inputs

| File | Essential fields |
|---|---|
| contracts.csv | contract ID, vendor ID, currency, total registered ceiling |
| invoices.csv | unique invoice ID; contract, vendor and document number; currency, date, quantity, price and total |
| acts.csv | unique acceptance act ID; invoice, vendor, currency, date and accepted amount |
| payments.csv | unique payment ID; invoice, vendor, currency, date, bank reference and amount |

Use the exact headers in the example and [design](DESIGN.md), UTF-8 CSV (comma-separated; UTF-8 BOM also supported), dots as decimal separators, non-negative amounts, ISO dates. A row must be a complete document-level entry, not one row per invoice line item. Aggregate multi-line items and apply consistent gross/net rules to all input registers before use; use the arithmetic rule only for datasets meaningfully expressible as a single quantity × unit price. No rate conversion. Duplicate document numbers can legitimately repeat across periods. Acceptance is matched across the full input dataset, not as of the payment date: a later act does not prove timely acceptance.

### Checks

- Duplicate invoice numbers and bank references, normalized within vendor/currency.
- Arithmetic divergence between declared total and rounded quantity × price.
- Invoice and payment totals above the supplied contract ceiling.
- Payment totals above invoice or accepted amount; payment without a matched act.
- Acceptance above the recorded invoice total.
- Missing / mismatched references and currency/vendor inconsistencies; invalid links excluded from dependent aggregation.
- Strict validation, bounded input size/rows, unique primary IDs, deterministic results, SHA-256 of source bytes.

Outputs: `findings.json` (machine-readable findings, counts and file hashes), `findings.csv` (safe spreadsheet export), `summary.md` (human-review report). Each finding contains rule, severity, detail, evidence filename/physical line/row ID, calculation basis and review status.

### Synthetic walkthrough

The four fictional registers contain 20 records: 3 contracts, 6 invoices, 5 acts and 6 payments. The built-in demo produces 5 flags:

| Signal | Amount (RUB) |
|---|---:|
| Duplicate invoice group (gross sum, not loss) | 48,000.00 |
| Arithmetic discrepancy | 1,000.00 |
| Invoice ceiling exceeded | 5,000.00 |
| Matched payments without acceptance act | 45,000.00 |
| Payment ceiling exceeded | 5,000.00 |

The last and third findings concern the same ceiling; do **not** add displayed amounts. The examples demonstrate checks only, not a presumption of irregularity.

## Development and review

Tests use only Python's standard `unittest` module. CI workflow is included for Python 3.10–3.13; remote CI has not yet run. See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [DESIGN.md](DESIGN.md). The project uses GNU AGPL version 3 only, see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for licensing and provenance information. This project was developed with AI assistance under human direction. No claim of exclusive copyright is made over material not eligible for copyright protection. Do not post real ledgers, documents, personal data or third-party confidential information in issues, pull requests or other public discussions.
