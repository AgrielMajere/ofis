"""Local specification reconciliation. Python 3.10+, standard library only."""
import argparse
import csv
import json
import re
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from collections import defaultdict

QUANTITY = re.compile(r"^[0-9]{1,12}(?:[.,][0-9]{1,6})?$")

def read_bom(path):
    result = defaultdict(Decimal)
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames) or not {"code", "quantity"}.issubset(reader.fieldnames):
            raise ValueError(f"{path}: expected unique code,quantity columns")
        for line, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path}:{line}: incorrect number of columns")
            code = row["code"].strip()
            raw = row["quantity"].strip()
            if not code or not QUANTITY.fullmatch(raw):
                raise ValueError(f"{path}:{line}: invalid code or quantity")
            try:
                quantity = Decimal(raw.replace(",", "."))
            except InvalidOperation as exc:
                raise ValueError(f"{path}:{line}: invalid quantity") from exc
            result[code] += quantity
    return dict(result)

def audit(before, after):
    rows = []
    for code in sorted(before.keys() | after.keys()):
        old, new = before.get(code, Decimal(0)), after.get(code, Decimal(0))
        status = ("added" if code not in before else "removed" if code not in after else
                  "changed" if old != new else "unchanged")
        rows.append({"code": code, "before": str(old), "after": str(new),
                     "delta": str(new-old), "status": status})
    summary = {status: sum(row["status"] == status for row in rows)
               for status in ("added", "removed", "changed", "unchanged")}
    return rows, summary

def safe_cell(value):
    # Treat externally supplied part identifiers as text in spreadsheet readers.
    if value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value

def run(before, after, output):
    before, after, output = map(Path, (before, after, output))
    rows, summary = audit(read_bom(before), read_bom(after))
    # Never overwrite previous reports or source files.
    output.mkdir(parents=True, exist_ok=False)
    with (output / "differences.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["code", "before", "after", "delta", "status"])
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row, code=safe_cell(row["code"])))
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary

def self_test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        a, b = root / "a.csv", root / "b.csv"
        a.write_text('code,quantity\nA,2\nA,3\nB,1\nD,0.1\n', encoding="utf-8")
        b.write_text('code,quantity\nA,7\nC,4\nD,0.1\n', encoding="utf-8")
        rows, summary = audit(read_bom(a), read_bom(b))
        assert summary == {"added": 1, "removed": 1, "changed": 1, "unchanged": 1}
        assert rows[0]["delta"] == "2"
        assert run(a, b, root / "report") == summary
        assert safe_cell("=1+1") == "'=1+1"
        for bad in ("A,-1", "A,NaN", "A,1e5", "A,2,3"):
            a.write_text("code,quantity\n" + bad + "\n", encoding="utf-8")
            try:
                read_bom(a)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid data accepted: " + bad)
        print("Self-test passed.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("audit")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("output")
    sub.add_parser("self-test")
    args = parser.parse_args()
    if args.action == "self-test":
        self_test()
    else:
        try:
            print(json.dumps(run(args.before, args.after, args.output), indent=2))
        except (ValueError, OSError) as exc:
            parser.exit(1, f"Error: {exc}\n")

if __name__ == "__main__":
    main()
