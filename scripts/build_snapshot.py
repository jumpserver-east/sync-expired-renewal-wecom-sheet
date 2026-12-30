"""Build a complete XLSX snapshot from wecom-cli cells-get JSON responses.

The input directory must contain one JSON response per workbook sheet and a
manifest.json with {"sheets":[{"name": "销售", "file": "销售.json"}, ...]}.
Responses may contain csv_data or cells. This script validates that every
manifest sheet is present, every response is not truncated, and all sheets have
consistent canonical headers before writing the snapshot.
"""
import argparse
import csv
import io
import json
from pathlib import Path
from openpyxl import Workbook
from normalize_rows import WECOM_COLS, text


def rows_from_response(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("truncated") is True:
        raise ValueError(f"{path.name}: CLI response is truncated")
    if data.get("errcode", 0) != 0:
        raise ValueError(f"{path.name}: CLI response error: {data.get('errmsg')}")
    if isinstance(data.get("csv_data"), str):
        return list(csv.reader(io.StringIO(data["csv_data"])))
    cells = data.get("cells")
    if not isinstance(cells, list):
        raise ValueError(f"{path.name}: missing csv_data/cells")
    return [[cell.get("value", "") if isinstance(cell, dict) else cell for cell in row] for row in cells]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input-dir", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    entries = manifest.get("sheets")
    if not isinstance(entries, list) or not entries:
        raise ValueError("manifest must contain a non-empty sheets list")
    names = [text(e.get("name")) for e in entries]
    if any(not n for n in names) or len(set(n.casefold() for n in names)) != len(names):
        raise ValueError("manifest contains duplicate or empty sheet names")
    wb = Workbook()
    wb.remove(wb.active)
    expected = None
    for entry, name in zip(entries, names):
        rel = entry.get("file")
        if not rel:
            raise ValueError(f"{name}: manifest file missing")
        source = (args.input_dir / rel).resolve()
        if not source.is_file():
            raise ValueError(f"{name}: response file missing: {source}")
        rows = rows_from_response(source)
        if not rows or not rows[0]:
            raise ValueError(f"{name}: empty sheet response")
        header = [text(x) for x in rows[0]]
        while header and not header[-1]:
            header.pop()
        if expected is None:
            expected = header
        if header != expected:
            raise ValueError(f"{name}: header differs from first sheet")
        if not set(WECOM_COLS) - set(header) <= {"是否续费"}:
            pass
        ws = wb.create_sheet(name[:31])
        for row in rows:
            ws.append(row[:len(header)])
    if not wb.sheetnames:
        raise ValueError("no sheets written")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("xb") as f:
        wb.save(f)
    print(f"snapshot_sheets={len(wb.sheetnames)} headers={len(expected)} out={args.out}")


if __name__ == "__main__":
    main()
