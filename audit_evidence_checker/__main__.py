# SPDX-License-Identifier: AGPL-3.0-only
"""Command line: python -m audit_evidence_checker --input DIR --output DIR."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from . import __version__
from .core import InputError, reconcile
from .report import write_reports


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Local, deterministic audit register reconciliation")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--input", required=True, type=Path, help="Directory containing four source CSV registers")
    parser.add_argument("--output", required=True, type=Path, help="New or empty directory for reports")
    parser.add_argument("--fail-on-high", action="store_true", help="Return exit code 1 when high-priority signals exist (reports still written)")
    args = parser.parse_args(argv)
    try:
        if args.input.resolve() == args.output.resolve():
            raise InputError("input and output directories must differ")
        report = reconcile(args.input)
        write_reports(report, args.output)
    except (InputError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    counts = report["counts"]
    print(f"Reports saved. Review signals: {counts['findings']} (high: {counts['high']}, medium: {counts['medium']}).")
    return 1 if args.fail_on_high and counts["high"] else 0


if __name__ == "__main__":
    sys.exit(main())
