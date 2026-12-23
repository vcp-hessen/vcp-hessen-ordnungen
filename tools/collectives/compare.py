#!/usr/bin/env python3
"""Compare two export directories, ignoring what Nextcloud Text reformats
when a page is merely opened (whitespace, blank lines, table alignment,
<br />). Prints the files with real differences; exits with 1 if there are
any.

Usage: python3 tools/collectives/compare.py DIR_A DIR_B
"""
import re
import sys
from pathlib import Path


def normalized(p):
    """Text without what Nextcloud Text reformats on save: whitespace (list
    spacing, table alignment), table separator rows, **…** in tables,
    <br> vs. <br />, <br> at the end of a cell."""
    data = p.read_bytes()
    if p.suffix != ".md":
        return data
    lines = []
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if line.startswith("|"):
            if re.fullmatch(r"\|[-| :]*\|", line):
                continue
            line = line.replace("**", "")
            line = re.sub(r"<br\s*/?>", "<br>", line)
            line = re.sub(r"(<br>)+\s*\|", "|", line)
            line = re.sub(r"\s*\|\s*", "|", line)
        line = re.sub(r"\s+", " ", line)
        if line:
            lines.append(line)
    return "\n".join(lines)


def main():
    a, b = Path(sys.argv[1]), Path(sys.argv[2])
    files_a = {p.relative_to(a) for p in a.rglob("*") if p.is_file()}
    files_b = {p.relative_to(b) for p in b.rglob("*") if p.is_file()}
    differences = []
    for r in sorted(files_a ^ files_b):
        differences.append(f"only in {'A' if r in files_a else 'B'}: {r}")
    for r in sorted(files_a & files_b):
        if normalized(a / r) != normalized(b / r):
            differences.append(f"changed: {r}")
    print("\n".join(differences) if differences else "no differences in content")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
