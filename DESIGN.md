# Data contract and reconciliation design

## Register schemas (exact ordered CSV headers)

```csv
contract_id,vendor_id,currency,limit
invoice_id,contract_id,vendor_id,invoice_no,currency,date,quantity,unit_price,amount
act_id,invoice_id,vendor_id,currency,date,accepted_amount
payment_id,invoice_id,vendor_id,currency,date,bank_ref,amount
```

Each line above is a **separate file's header**, in contract / invoice / acts / payments order. Primary IDs are case-sensitive, unique within their own register. Vendor IDs establish the normalized vendor identity and must be determined by the analyst. Document numbers and bank references are normalized only by trimming, whitespace collapse and casefold for duplicate grouping. Distinct numbers are not fuzzily matched. IDs, currency and reference integrity are compared exactly after surrounding whitespace is trimmed.

Text fields are required, limited to 255 characters (no control characters). All amounts use decimal strings with up to 12 integer and 2 fractional digits, except quantity and unit price (up to four fractional digits); quantity must be positive. Currencies are a fixed limited subset of 2-decimal currencies (see code); conversion is deliberately unsupported. No negative amounts in v0.1.0. Date format YYYY-MM-DD; dates are validated but not used in rules. Blank CSV records are skipped, physical line references retained. Source files must be regular CSVs, not symlinks, each up to 25 MiB and 100,000 data rows.

The invoice register represents a **single document-level row** per invoice; quantity × price must be meaningful at this level. In real systems with multi-line invoices, a later extension should represent line items and sum their values. Acceptance amounts and payment amounts must be on the same gross/net and currency basis as invoice and contract limits. An invoice may have multiple acceptance acts and payments. Only include relevant, recorded and approved scope as selected by the analyst.

## Pipeline

```
Read immutable bytes → validate schema and types → source hashes
    → primary-key indices and cross-reference validation
    → duplicate, arithmetic and aggregate control rules
    → deterministically sorted signals with evidence citations
    → JSON / CSV / Markdown outputs → human audit review
```

Payment and act rows with mismatched invoice/vendor/currency are excluded from invoice aggregates. Invoices with missing or mismatched contract/vendor/currency are excluded from contract aggregates. Their matched payments can still be checked against their invoice, but not attributed to a contract. Duplicate invoice grouping does not remove entries from registers; aggregate totals reflect recorded data and might include duplicates. Investigate both signals before concluding whether a ceiling was really exceeded. Multiple signals for the same underlying issue are intentionally permitted.

## Calculation semantics

| Rule | Formula / condition |
|---|---|
| INVOICE_LINK | invoice has no matching contract / vendor / currency |
| ACT_LINK | act has no matching invoice / vendor / currency |
| PAYMENT_LINK | payment has no matching invoice / vendor / currency |
| DUPLICATE_INVOICE | more than one invoice row for same vendor, currency and normalized number; shows gross group sum |
| DUPLICATE_BANK_REF | more than one payment row for same vendor, currency and normalized bank reference; shows gross group sum |
| INVOICE_ARITHMETIC | absolute recorded total minus quantity × price rounded to cents with ROUND_HALF_UP |
| INVOICE_LIMIT | sum of matched invoice totals less registered contract ceiling, when positive |
| PAYMENT_LIMIT | sum of payments on matched invoices less registered contract ceiling, when positive |
| OVERPAID_INVOICE | payment sum less invoice amount, when positive |
| MISSING_ACT | positive matched payment sum and no matching act; shows entire payment sum |
| ACCEPTANCE_GAP | payment sum less matched acceptance sum, when positive, unless missing-act signal already applies |
| ACT_EXCEEDS_INVOICE | acceptance sum less invoice amount, when positive |

“High” and “medium” are default review priorities, not a quantification of risk, materiality or culpability. Monetary fields are evidence-specific amounts, not legal assessments, potential recoveries or losses; do not aggregate them across findings. A duplicate number may be legitimate (including reuse in a different year), and no matching act in the input does not establish that an act does not exist. Acts are matched over all input rows, not as of the payment date; a later matching act does not prove timely acceptance. Validate original records, contractual and factual context, permissions, exceptions and tolerances manually.

## Reproducibility and security

The report contains SHA-256 and size for exact input bytes, counts and source row evidence, no machine paths, personal metadata or current timestamps. Same data and version produce the same output content. Inputs are bounded and read-only. No network or external dependencies. CSV report formula-like cells are neutralized for spreadsheet use. JSON retains original data references, Markdown renders escaped evidence text. Never import private real records into a public repo. The reports themselves may be sensitive when run on private data, so they are excluded by convention and default ignore rules (`reports/`, `output/`, `*.local.csv`); these patterns alone are not a data-loss-prevention control. User controls storage/access for every input/output folder.

## Planned next steps (not implemented)

Versioned input schema including line items/amendments/refunds, time-based controls, configurable tolerances, a reviewer disposition log, report translations and scalable data formats are candidates, not promises. User feedback and actual synthetic/authorized pilot testing should determine priority.
