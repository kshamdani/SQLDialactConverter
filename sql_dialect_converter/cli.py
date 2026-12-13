"""Command-line interface."""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from .converter import convert


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sql-dialect-converter",
        description="Convert T-SQL (MS SQL Server) constructs to SQLite or PostgreSQL.",
    )
    parser.add_argument("input", nargs="?", help="T-SQL file to convert (default: read stdin)")
    parser.add_argument("-d", "--dialect", choices=["sqlite", "postgres"], default="sqlite",
                        help="target dialect (default: sqlite)")
    parser.add_argument("-o", "--output", help="write converted SQL to this file (default: stdout)")
    parser.add_argument("--strict", action="store_true",
                        help="exit with status 2 if any construct could not be converted")
    args = parser.parse_args(argv)

    if args.input:
        with open(args.input, encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = sys.stdin.read()

    result = convert(text, args.dialect)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(result.sql)
    else:
        sys.stdout.write(result.sql)
        if not result.sql.endswith("\n"):
            sys.stdout.write("\n")

    for warning in result.warnings:
        print("warning: " + warning, file=sys.stderr)
    return 2 if (args.strict and result.warnings) else 0
