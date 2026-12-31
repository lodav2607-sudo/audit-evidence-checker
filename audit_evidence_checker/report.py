# SPDX-License-Identifier: AGPL-3.0-only
"""Report writers. CSV output neutralizes spreadsheet formula-like cells."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def safe_csv(value: object) -> str:
    if value is None:
        return ""
    s = str(value)
    # Prefix text which spreadsheet applications could interpret as a formula.
    return "'" + s if s.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else s


def md(value: object) -> str:
    s = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for token in ("\\", "|", "`", "*", "_", "[", "]", "(", ")"):
        s = s.replace(token, "\\" + token)
    return s.replace("\n", " ").replace("\r", " ")


def refs(finding: dict) -> str:
    return "; ".join(f'{e["file"]}:{e["line"]} ({e["id"]})' for e in finding["evidence"])


def render_markdown(report: dict) -> str:
    c = report["counts"]
    lines = ["# Audit evidence triage / Сверка регистров",
             "", f'{c["findings"]} review signals: {c["high"]} high, {c["medium"]} medium.',
             f'Matched payments: {c["matched_payments"]}; unmatched: {c["unmatched_payments"]}.',
             "", "## Input evidence", "",
             "| Source | Rows | SHA-256 |", "|---|---:|---|"]
    for s in report["sources"]:
        lines.append(f'| {md(s["file"])} | {s["rows"]} | `{s["sha256"]}` |')
    lines += ["", "## Findings", "", "| ID / Rule | Priority | Detail | Amount / Basis | Evidence |",
              "|---|---|---|---|---|"]
    for f in report["findings"]:
        amount = f'{f["amount"]} {f["currency"]}' if f["amount"] is not None else "—"
        lines.append(f'| {md(f["finding_id"])} / {md(f["rule"])} | {f["severity"]} | {md(f["detail"])} | {md(amount)} — {md(f["amount_basis"])} | {md(refs(f))} |')
    if not report["findings"]:
        lines.append("| — | — | No rule triggers | — | — |")
    lines += ["", "## Limitations", ""] + ["- " + x for x in report["limitations"]]
    lines += ["", "## Auditor next step", "", "Verify cited source documents, authorization, completeness and explanations before drawing conclusions.", ""]
    return "\n".join(lines)


def write_reports(report: dict, out: Path) -> None:
    # Never overwrite a prior report or source register.
    if out.exists():
        if not out.is_dir() or out.is_symlink() or any(out.iterdir()):
            raise ValueError("output directory must not exist or must be a genuinely empty directory")
    else:
        out.mkdir(parents=True, exist_ok=False)
    with (out / "findings.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    fields = ("finding_id", "rule", "severity", "title", "detail", "currency", "amount",
              "amount_basis", "evidence", "status", "review_action")
    with (out / "findings.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for finding in report["findings"]:
            row = dict(finding, evidence=refs(finding))
            writer.writerow({k: safe_csv(row.get(k)) for k in fields})
    with (out / "summary.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(render_markdown(report))
