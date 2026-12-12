"""Reject incomplete, skipped, duplicate or unsuccessful P5 acceptance reports."""

import argparse
import re
from xml.etree import ElementTree
from pathlib import Path

EXPECTED = {"unit": ("u", 9), "integration": ("i", 8), "system": ("s", 7), "load": ("l", 10)}


def check_report(path: Path, category: str) -> str:
    prefix, count = EXPECTED[category]
    root = ElementTree.parse(path).getroot()
    cases = root.findall(".//testcase")
    expected = {f"{prefix}{number}" for number in range(1, count + 1)}
    found = []
    for case in cases:
        match = re.match(r"test_([uisl]\d+)_", case.get("name", ""))
        if match is None or any(case.find(tag) is not None for tag in ("skipped", "failure", "error")):
            raise ValueError(f"{category}: unrecognized or unsuccessful test case.")
        found.append(match[1])
    if len(found) != count or set(found) != expected or root.findall(".//error"):
        raise ValueError(f"{category}: expected exactly {count} successful, unique acceptance cases.")
    return f"{category}: {count}/{count} passed; 0 skipped."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("category", choices=EXPECTED)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        print(check_report(args.report, args.category))
    except (ValueError, ElementTree.ParseError, OSError) as exc:
        parser.exit(1, f"P5 report rejected: {exc}\n")


if __name__ == "__main__":
    main()
