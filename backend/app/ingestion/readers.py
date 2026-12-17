"""Safe tabular readers (xlsx/xlsm/csv/tsv/json) producing a neutral grid model.

Security: workbooks are opened read-only as data; macros are never executed (VBA is not loaded); zip expansion
ratio and total cell counts are bounded.
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass, field

from app.core.config import get_settings
from app.core.errors import DomainError


class UnsafeFile(DomainError):
    def __init__(self, msg: str):
        super().__init__(msg, code="unsafe_file", status_code=422)


@dataclass
class Grid:
    name: str
    rows: list[list]                     # values (cached values for formulas)
    merged_fill: set[tuple[int, int]] = field(default_factory=set)  # (r,c) filled from a merged range (0-based)
    merged_ranges: list[tuple[int, int, int, int]] = field(default_factory=list)  # min_row,min_col,max_row,max_col 0-based
    formula_cells: set[tuple[int, int]] = field(default_factory=set)
    formulas_without_cache: set[tuple[int, int]] = field(default_factory=set)
    hidden: bool = False

    @property
    def n_rows(self) -> int:
        return len(self.rows)

    @property
    def n_cols(self) -> int:
        return max((len(r) for r in self.rows), default=0)


def detect_kind(filename: str, data: bytes) -> str:
    fn = filename.lower()
    if data[:4] == b"PK\x03\x04":
        if fn.endswith((".xlsx", ".xlsm")):
            return "xlsx"
        if fn.endswith(".docx"):
            return "docx"
        if fn.endswith(".pptx"):
            return "pptx"
        return "zip"
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "ole"  # legacy .xls/.doc - unsupported (may carry macros)
    if fn.endswith((".csv", ".tsv", ".txt")):
        return "csv" if not fn.endswith(".txt") else "text"
    if fn.endswith(".json"):
        return "json"
    if fn.endswith((".md", ".html", ".htm")):
        return "text"
    return "unknown"


def check_zip_safety(data: bytes) -> None:
    s = get_settings()
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UnsafeFile("Corrupt or invalid Office archive")
    total = sum(i.file_size for i in zf.infolist())
    if total > max(len(data), 1) * s.max_archive_expansion_ratio or total > 1_000_000_000:
        raise UnsafeFile("Archive expansion ratio exceeds limit (possible zip bomb)")
    if len(zf.infolist()) > 10_000:
        raise UnsafeFile("Archive contains too many entries")


def read_xlsx(data: bytes) -> list[Grid]:
    import openpyxl
    check_zip_safety(data)
    max_cells = get_settings().max_workbook_cells
    wb_v = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=False, keep_vba=False)
    wb_f = openpyxl.load_workbook(io.BytesIO(data), data_only=False, read_only=False, keep_vba=False)
    grids: list[Grid] = []
    total_cells = 0
    for ws in wb_v.worksheets:
        wsf = wb_f[ws.title]
        max_r, max_c = ws.max_row or 0, ws.max_column or 0
        total_cells += max_r * max_c
        if total_cells > max_cells:
            raise UnsafeFile(f"Workbook exceeds {max_cells} cells")
        rows = [[c.value for c in row] for row in ws.iter_rows(min_row=1, max_row=max_r, max_col=max_c)]
        g = Grid(name=ws.title, rows=rows, hidden=ws.sheet_state != "visible")
        for r_i, row in enumerate(wsf.iter_rows(min_row=1, max_row=max_r, max_col=max_c)):
            for c_i, c in enumerate(row):
                if c.data_type == "f" or (isinstance(c.value, str) and c.value.startswith("=")):
                    g.formula_cells.add((r_i, c_i))
                    if rows[r_i][c_i] is None:
                        g.formulas_without_cache.add((r_i, c_i))
        for mr in ws.merged_cells.ranges:
            r0, c0, r1, c1 = mr.min_row - 1, mr.min_col - 1, mr.max_row - 1, mr.max_col - 1
            g.merged_ranges.append((r0, c0, r1, c1))
            top = rows[r0][c0] if r0 < len(rows) and c0 < len(rows[r0]) else None
            for r in range(r0, min(r1 + 1, len(rows))):
                for c in range(c0, min(c1 + 1, len(rows[r]))):
                    if (r, c) != (r0, c0) and rows[r][c] is None:
                        rows[r][c] = top
                        g.merged_fill.add((r, c))
        grids.append(g)
    return grids


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UnsafeFile("Unable to decode text file")


def read_csv(data: bytes, name: str = "csv") -> list[Grid]:
    text = _decode(data)
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [list(r) for r in csv.reader(io.StringIO(text), dialect)]
    if sum(len(r) for r in rows) > get_settings().max_workbook_cells:
        raise UnsafeFile("CSV exceeds cell limit")
    rows = [[(None if v == "" else v) for v in r] for r in rows]
    return [Grid(name=name, rows=rows)]


def read_json(data: bytes, name: str = "json") -> list[Grid]:
    try:
        obj = json.loads(_decode(data))
    except json.JSONDecodeError as e:
        raise UnsafeFile(f"Invalid JSON: {e.msg}")
    if isinstance(obj, dict):
        lists = {k: v for k, v in obj.items() if isinstance(v, list) and v and isinstance(v[0], dict)}
        if not lists:
            raise UnsafeFile("JSON must be a list of records or an object containing lists of records")
    elif isinstance(obj, list):
        lists = {name: obj}
    else:
        raise UnsafeFile("Unsupported JSON structure")
    grids = []
    for k, recs in lists.items():
        keys: list[str] = []
        for r in recs:
            for kk in (r or {}):
                if kk not in keys:
                    keys.append(kk)
        rows = [keys] + [[(r or {}).get(kk) for kk in keys] for r in recs]
        rows = [[(json.dumps(v) if isinstance(v, (dict, list)) else v) for v in row] for row in rows]
        grids.append(Grid(name=k, rows=rows))
    return grids


def read_tabular(filename: str, data: bytes) -> list[Grid]:
    kind = detect_kind(filename, data)
    if kind == "xlsx":
        return read_xlsx(data)
    if kind == "csv":
        return read_csv(data, name=filename.rsplit("/", 1)[-1])
    if kind == "json":
        return read_json(data, name=filename.rsplit("/", 1)[-1])
    if kind == "ole":
        raise UnsafeFile("Legacy binary Office formats (.xls) are not accepted; save as .xlsx")
    raise UnsafeFile(f"Unsupported tabular file type for '{filename}'")
