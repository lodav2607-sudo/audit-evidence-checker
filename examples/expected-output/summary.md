# Audit evidence triage / Сверка регистров

5 review signals: 4 high, 1 medium.
Matched payments: 6; unmatched: 0.

## Input evidence

| Source | Rows | SHA-256 |
|---|---:|---|
| contracts.csv | 3 | `f3550038f70b30305e12bd85280ce0a49ac3ee051362ae7e430d3dd49b1d13fa` |
| invoices.csv | 6 | `bd3c1097bc28a372c98c3092bf8aca5e83d6f2c47fe8e140c28b8a1b96058aae` |
| acts.csv | 5 | `bf3b34100411587a89d2faf3aae57180c3f4fb7287d135a01384dac98e856bbf` |
| payments.csv | 6 | `9fa3b98f0291bd4ff62c86984e5f1cda85a24ccb8b1e95962e67450ddef2a19d` |

## Findings

| ID / Rule | Priority | Detail | Amount / Basis | Evidence |
|---|---|---|---|---|
| F-0001 / DUPLICATE\_INVOICE | high | 2 records share the same normalized invoice\_no. | 48000.00 RUB — Gross recorded group amount; not necessarily loss | invoices.csv:2 \(I001\); invoices.csv:3 \(I002\) |
| F-0002 / INVOICE\_ARITHMETIC | medium | Calculated 50000.00; recorded 51000.00. | 1000.00 RUB — Absolute arithmetic difference | invoices.csv:4 \(I003\) |
| F-0003 / INVOICE\_LIMIT | high | Recorded invoices 45000.00 exceed registered ceiling 40000.00. | 5000.00 RUB — Recorded invoice amount over ceiling | contracts.csv:4 \(C003\); invoices.csv:5 \(I004\) |
| F-0004 / MISSING\_ACT | high | Matched payments recorded; no matched acceptance act found in input. | 45000.00 RUB — Payments without a matched act in supplied register | invoices.csv:6 \(I005\); payments.csv:6 \(P005\) |
| F-0005 / PAYMENT\_LIMIT | high | Matched payments 45000.00 exceed registered ceiling 40000.00. | 5000.00 RUB — Recorded payment amount over ceiling | contracts.csv:4 \(C003\); invoices.csv:5 \(I004\); payments.csv:5 \(P004\) |

## Limitations

- Signals are not proof of wrongdoing, legal breach or financial loss.
- Amounts overlap across signals and must not be added.
- Only supplied CSV registers are considered; originals and completeness require manual verification.
- No foreign exchange, tax treatment, refunds, netting, contract amendments or authorization checks.
- Matching acts are evaluated across the supplied dataset, not as of each payment date; later acceptance does not establish timely acceptance.

## Auditor next step

Verify cited source documents, authorization, completeness and explanations before drawing conclusions.
