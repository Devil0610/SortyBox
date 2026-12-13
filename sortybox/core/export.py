"""Ausgabe der Bestandsliste und der Veraenderungsliste als Excel (.xlsx), LibreOffice (.ods) oder CSV.

Sicherheit und Genauigkeit:
- Es wird nie eine vorhandene Datei ueberschrieben (freier Name mit "(2)").
- Namen wie "=HYPERLINK(...)" werden nie als Formel ausgefuehrt (XLSX/ODS: echter Text, CSV: Apostroph davor).
- Zeilen-/Zellgrenzen werden nie still abgeschnitten: zu viele Zeilen -> weiteres Blatt, zu langer Text -> Warnung.
- Zeichen, die in den Formaten verboten sind, werden sichtbar ersetzt und gemeldet.
"""
from __future__ import annotations

import csv
import io
import os
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, time
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

from ..i18n import tr
from . import inventory as inv
from .safety import is_within, unique_name

MAX_ROWS = 1_048_576          # Excel und LibreOffice: Zeilen je Blatt inkl. Kopfzeile
MAX_CELL = 32_767             # Excel: Zeichen je Zelle
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f￾￿]")


class ExportError(Exception):
    def __init__(self, key: str, **args):
        super().__init__(key)
        self.key, self.args_ = key, args


@dataclass
class Sheet:
    name: str
    headers: list[str]
    types: list[str]                       # text | int | float | date | time
    rows: list[list[Any]]
    widths: list[int] = field(default_factory=list)


@dataclass
class ExportResult:
    files: list[str]
    warnings: list[dict[str, Any]]


# ------------------------------------------------------------------ Blaetter bauen
def default_columns() -> list[str]:
    return [c for c in inv.COLUMN_KEYS if c not in ("root",)]


def list_sheet(rows: list[dict], columns: list[str] | None = None, t: Callable[[str], str] = tr, name: str | None = None) -> Sheet:
    cols = columns or default_columns()
    bad = [c for c in cols if c not in inv.COLUMN_TYPES]
    if bad:
        raise ExportError("inv_bad_column", column=bad[0])
    types = [inv.COLUMN_TYPES[c] for c in cols]
    data = [[r.get(c) for c in cols] for r in rows]
    return Sheet(name or t("inv_sheet_list"), [t("inv_col_" + c) for c in cols], types, data,
                 [_width(c) for c in cols])


def _width(c: str) -> int:
    return {"rel_path": 48, "path": 60, "root": 40, "name": 32, "title": 28, "album": 24, "artist": 24, "camera": 22,
            "fingerprint": 20}.get(c, 13)


CHANGE_COLS = [("type", "text"), ("rel_path", "text"), ("old_rel_path", "text"), ("name", "text"), ("category", "text"),
               ("size_old", "int"), ("size_new", "int"), ("mtime_old", "text"), ("mtime_new", "text"), ("details", "text"), ("basis", "text")]


def changes_sheet(res: inv.DiffResult, t: Callable[[str], str] = tr, name: str | None = None) -> Sheet:
    detail_map = {"size": t("inv_detail_size"), "mtime": t("inv_detail_mtime"), "content": t("inv_detail_content")}
    rows = []
    for c in res.changes:
        det = ", ".join(detail_map.get(d, d) for d in c["details"].split(",") if d)
        rows.append([t("inv_type_" + c["type"]), c["rel_path"], c["old_rel_path"], c["name"], t("cat_" + c["category"]) if c["category"] in
                     ("images", "music", "video", "forms", "installers", "files") else t("inv_cat_other"),
                     c["size_old"], c["size_new"], c["mtime_old"], c["mtime_new"], det,
                     t("inv_basis_" + c["basis"].replace("+", "_")) if c["basis"] else ""])
    return Sheet(name or t("inv_sheet_changes"), [t("inv_chcol_" + k) for k, _ in CHANGE_COLS], [ty for _, ty in CHANGE_COLS], rows,
                 [14, 48, 48, 30, 14, 13, 13, 20, 20, 22, 16])


def summary_sheet(pairs: list[tuple[str, Any]], t: Callable[[str], str] = tr, name: str | None = None) -> Sheet:
    return Sheet(name or t("inv_sheet_summary"), [t("inv_sum_item"), t("inv_sum_value")], ["text", "text"],
                 [[a, "" if b is None else (b if isinstance(b, (int, float)) else str(b))] for a, b in pairs], [34, 70])


# ------------------------------------------------------------------ Bereinigen
class _Cleaner:
    def __init__(self) -> None:
        self.replaced = 0
        self.truncated = 0

    def text(self, v: Any) -> str:
        s = str(v)
        s = s.encode("utf-8", "replace").decode("utf-8")        # kaputte Namen (Surrogate) -> "?"-Ersatz statt Absturz
        if "?" in s or "�" in s:
            pass
        n = len(_CTRL.findall(s))
        if n:
            self.replaced += n
            s = _CTRL.sub(lambda m: chr(0x2400 + ord(m.group(0))) if ord(m.group(0)) < 0x20 else "�" if ord(m.group(0)) != 0x7f else "␡", s)
        if len(s) > MAX_CELL:
            self.truncated += 1
            s = s[:MAX_CELL - 1] + "…"
        return s


def _sheet_title(name: str, used: set[str]) -> str:
    s = re.sub(r"[\[\]:*?/\\']", "_", name).strip() or "Sheet"
    s = s[:31]
    base, n = s, 1
    while s.casefold() in used:
        n += 1
        suf = f" ({n})"
        s = base[:31 - len(suf)] + suf
    used.add(s.casefold())
    return s


def _split(sheet: Sheet) -> list[Sheet]:
    cap = MAX_ROWS - 1
    if len(sheet.rows) <= cap:
        return [sheet]
    parts = []
    for i in range(0, len(sheet.rows), cap):
        parts.append(Sheet(sheet.name if i == 0 else f"{sheet.name} ({i // cap + 1})", sheet.headers, sheet.types, sheet.rows[i:i + cap], sheet.widths))
    return parts


def _prepare(sheets: list[Sheet]) -> tuple[list[Sheet], list[dict]]:
    out: list[Sheet] = []
    warns: list[dict] = []
    used: set[str] = set()
    for s in sheets:
        for p in _split(s):
            out.append(Sheet(_sheet_title(p.name, used), p.headers, p.types, p.rows, p.widths))
        if len(s.rows) > MAX_ROWS - 1:
            warns.append({"key": "inv_warn_split", "args": {"sheet": s.name, "n": len(s.rows)}})
    return out, warns


def _to_date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def _to_time(v: Any) -> time | None:
    try:
        return time.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def _num(v: Any, typ: str):
    if v is None or v == "":
        return None
    try:
        return int(v) if typ == "int" else float(v)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ Hauptfunktion
def export(sheets: list[Sheet], directory: str, base_name: str, fmt: str, *, roots: list[str] | None = None,
           allow_inside_roots: bool = False, csv_style: str = "de") -> ExportResult:
    """Schreibt die Blaetter. fmt: xlsx | ods | csv. Gibt die erzeugten Dateien und Warnungen zurueck."""
    if fmt not in ("xlsx", "ods", "csv"):
        raise ExportError("inv_bad_format")
    d = os.path.abspath(directory)
    if not os.path.isdir(d):
        raise ExportError("inv_export_dir_missing", path=d)
    if roots and not allow_inside_roots:
        real_d = os.path.realpath(d)                      # Symlinks aufloesen: ein Link auf die Quelle zaehlt als Quelle
        for r in roots:
            real_r = os.path.realpath(r)
            if any(is_within(x, y) for x in (d, real_d) for y in (r, real_r)):
                raise ExportError("inv_export_in_source", path=d)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base_name).strip(" .") or "Bestandsliste"
    parts, warns = _prepare(sheets)
    clean = _Cleaner()
    files: list[str] = []
    taken: set[str] = set()
    try:
        if fmt == "csv":
            for s in parts:
                fname = unique_name(d, f"{base}_{re.sub(r'[^0-9A-Za-zÀ-ž _()-]', '_', s.name)}.csv", taken)
                taken.add(os.path.normcase(os.path.join(d, fname)))
                files.append(_write_csv(s, os.path.join(d, fname), clean, csv_style))
        else:
            fname = unique_name(d, f"{base}.{fmt}", taken)
            target = os.path.join(d, fname)
            (_write_xlsx if fmt == "xlsx" else _write_ods)(parts, target, clean)
            files.append(target)
    except OSError as e:
        raise ExportError("inv_export_failed", error=str(e))
    if clean.replaced:
        warns.append({"key": "inv_warn_chars", "args": {"n": clean.replaced}})
    if clean.truncated:
        warns.append({"key": "inv_warn_truncated", "args": {"n": clean.truncated}})
    return ExportResult(files, warns)


# ------------------------------------------------------------------ CSV
def _write_csv(s: Sheet, target: str, clean: _Cleaner, style: str) -> str:
    delim, dec = (";", ",") if style == "de" else (",", ".")
    tmp = target + ".part"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=delim, quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
        w.writerow([_csv_text(clean.text(h)) for h in s.headers])
        for row in s.rows:
            out = []
            for v, typ in zip(row, s.types):
                if v is None or v == "":
                    out.append("")
                elif typ in ("int", "float") and not isinstance(v, str):
                    n = _num(v, typ)
                    out.append("" if n is None else (str(n) if typ == "int" else repr(n).replace(".", dec)))
                else:
                    out.append(_csv_text(clean.text(v)))
            w.writerow(out)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    return target


def _csv_text(s: str) -> str:
    return "'" + s if s.startswith(FORMULA_START) else s


# ------------------------------------------------------------------ XLSX
def _write_xlsx(sheets: list[Sheet], target: str, clean: _Cleaner) -> None:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = Workbook(write_only=True)
    bold = Font(bold=True)
    for s in sheets:
        ws = wb.create_sheet(title=s.name)
        n = len(s.headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(n)}{len(s.rows) + 1}"
        for i, w in enumerate(s.widths or [], 1):
            ws.column_dimensions[get_column_letter(i)].width = w

        def text_cell(v: str, font=None) -> WriteOnlyCell:
            c = WriteOnlyCell(ws, value=v)
            c.data_type = "s"                       # nie als Formel auswerten
            if font:
                c.font = font
            return c
        ws.append([text_cell(clean.text(h), bold) for h in s.headers])
        for row in s.rows:
            cells: list[Any] = []
            for v, typ in zip(row, s.types):
                if v is None or v == "":
                    cells.append(None)
                elif typ == "date" and _to_date(v):
                    c = WriteOnlyCell(ws, value=_to_date(v))
                    c.number_format = "yyyy-mm-dd"
                    cells.append(c)
                elif typ == "time" and _to_time(v):
                    c = WriteOnlyCell(ws, value=_to_time(v))
                    c.number_format = "hh:mm:ss"
                    cells.append(c)
                elif typ in ("int", "float") and not isinstance(v, str) and _num(v, typ) is not None:
                    cells.append(_num(v, typ))
                else:
                    cells.append(text_cell(clean.text(v)))
            ws.append(cells)
    tmp = target + ".part"
    wb.save(tmp)
    os.replace(tmp, target)


# ------------------------------------------------------------------ ODS (LibreOffice), von Hand und streamend
_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
       'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
       'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" '
       'xmlns:calcext="urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0"')


def _odf_text(s: str) -> str:
    """Text -> text:p-Inhalt. Leerzeichenfolgen, Tabs und Zeilenumbrueche bleiben erhalten."""
    out = []
    for ln_i, line in enumerate(s.split("\n")):
        if ln_i:
            out.append("<text:line-break/>")
        buf = ""
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == " ":
                j = i
                while j < len(line) and line[j] == " ":
                    j += 1
                run = j - i
                if i == 0 or run > 1:
                    # erstes Leerzeichen einer Folge als Text, Rest als text:s (am Zeilenanfang alle)
                    keep = 0 if i == 0 else 1
                    out.append(xml_escape(buf)); buf = ""
                    if keep:
                        out.append(" ")
                    if run - keep:
                        out.append(f'<text:s text:c="{run - keep}"/>')
                else:
                    buf += " "
                i = j
            elif ch == "\t":
                out.append(xml_escape(buf)); buf = ""
                out.append("<text:tab/>")
                i += 1
            else:
                buf += ch
                i += 1
        out.append(xml_escape(buf))
    return "".join(out)


def _col_letters(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _write_ods(sheets: list[Sheet], target: str, clean: _Cleaner) -> None:
    tmp = target + ".part"
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/manifest.xml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                   '<manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
                   '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>',
                   compress_type=zipfile.ZIP_DEFLATED)
        with z.open("content.xml", "w", force_zip64=True) as raw:
            w = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            w.write(f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {_NS} office:version="1.2"><office:automatic-styles>')
            w.write('<number:date-style style:name="NDATE"><number:year number:style="long"/><number:text>-</number:text><number:month number:style="long"/>'
                    '<number:text>-</number:text><number:day number:style="long"/></number:date-style>'
                    '<number:time-style style:name="NTIME"><number:hours number:style="long"/><number:text>:</number:text><number:minutes number:style="long"/>'
                    '<number:text>:</number:text><number:seconds number:style="long"/></number:time-style>'
                    '<style:style style:name="ce-date" style:family="table-cell" style:data-style-name="NDATE"/>'
                    '<style:style style:name="ce-time" style:family="table-cell" style:data-style-name="NTIME"/>'
                    '<style:style style:name="ce-head" style:family="table-cell"><style:text-properties fo:font-weight="bold"/></style:style>')
            widths: dict[int, int] = {}
            for s in sheets:
                for w_ in s.widths or []:
                    widths[w_] = w_
            for w_ in sorted(widths):
                w.write(f'<style:style style:name="co{w_}" style:family="table-column"><style:table-column-properties style:column-width="{w_ * 0.21:.2f}cm"/></style:style>')
            w.write('</office:automatic-styles><office:body><office:spreadsheet>')
            for s in sheets:
                w.write(f'<table:table table:name="{xml_escape(s.name, {chr(34): "&quot;"})}">')
                for i in range(len(s.headers)):
                    wd = s.widths[i] if i < len(s.widths) else 13
                    w.write(f'<table:table-column table:style-name="co{wd}"/>')
                w.write("<table:table-row>")
                for h in s.headers:
                    w.write(f'<table:table-cell table:style-name="ce-head" office:value-type="string"><text:p>{_odf_text(clean.text(h))}</text:p></table:table-cell>')
                w.write("</table:table-row>")
                for row in s.rows:
                    w.write("<table:table-row>")
                    for v, typ in zip(row, s.types):
                        if v is None or v == "":
                            w.write("<table:table-cell/>")
                        elif typ == "date" and _to_date(v):
                            dd = _to_date(v).isoformat()
                            w.write(f'<table:table-cell table:style-name="ce-date" office:value-type="date" office:date-value="{dd}"><text:p>{dd}</text:p></table:table-cell>')
                        elif typ == "time" and _to_time(v):
                            tt = _to_time(v)
                            w.write(f'<table:table-cell table:style-name="ce-time" office:value-type="time" office:time-value="PT{tt.hour:02d}H{tt.minute:02d}M{tt.second:02d}S">'
                                    f'<text:p>{tt.strftime("%H:%M:%S")}</text:p></table:table-cell>')
                        elif typ in ("int", "float") and not isinstance(v, str) and _num(v, typ) is not None:
                            n = _num(v, typ)
                            w.write(f'<table:table-cell office:value-type="float" office:value="{n!r}"><text:p>{n}</text:p></table:table-cell>')
                        else:
                            w.write(f'<table:table-cell office:value-type="string"><text:p>{_odf_text(clean.text(v))}</text:p></table:table-cell>')
                    w.write("</table:table-row>")
                w.write("</table:table>")
            w.write("<table:database-ranges>")
            for i, s in enumerate(sheets, 1):
                nm = s.name.replace("'", "''")
                w.write(f'<table:database-range table:name="__Anonymous_Sheet_DB__{i - 1}" table:target-range-address="\'{xml_escape(nm, {chr(34): "&quot;"})}\'.A1:{_col_letters(len(s.headers))}{len(s.rows) + 1}" '
                        f'table:display-filter-buttons="true" table:contains-header="true"/>')
            w.write("</table:database-ranges></office:spreadsheet></office:body></office:document-content>")
            w.flush()
            w.detach()
    os.replace(tmp, target)


# ------------------------------------------------------------------ Zusammenfassung
def describe_filter(f: inv.InvFilter, t: Callable[[str], str] = tr) -> str:
    if not f.active():
        return t("inv_filter_none")
    bits = []
    fld = t("inv_datefield_" + f.date_field)
    if f.date_from or f.date_to:
        bits.append(f"{fld}: {f.date_from or '…'} – {f.date_to or '…'}")
    if f.time_from or f.time_to:
        bits.append(f"{t('inv_time')}: {f.time_from or '…'} – {f.time_to or '…'}")
    if f.years:
        bits.append(f"{t('inv_years')} ({fld}): " + ", ".join(str(y) for y in f.years))
    if f.include_unknown_date:
        bits.append(t("inv_include_unknown"))
    if f.categories:
        bits.append(t("inv_categories") + ": " + ", ".join(t("cat_" + c) if c != "other" else t("inv_cat_other") for c in f.categories))
    if f.exts:
        bits.append(t("inv_exts") + ": " + ", ".join(f.exts))
    if f.name_contains:
        bits.append(t("inv_name_contains") + ": " + f.name_contains)
    if f.path_contains:
        bits.append(t("inv_path_contains") + ": " + f.path_contains)
    if f.place != "any":
        bits.append(t("inv_place") + ": " + t("inv_place_" + f.place))
    if f.size_min_kb is not None or f.size_max_kb is not None:
        bits.append(f"{t('inv_size_kb')}: {f.size_min_kb if f.size_min_kb is not None else '…'} – {f.size_max_kb if f.size_max_kb is not None else '…'}")
    return "; ".join(bits)


def summary_pairs(info: inv.SnapshotInfo, all_rows: list[dict], shown: list[dict], flt: inv.InvFilter,
                  old_info: inv.SnapshotInfo | None = None, res: inv.DiffResult | None = None,
                  t: Callable[[str], str] = tr) -> list[tuple[str, Any]]:
    total = sum(r.get("size") or 0 for r in shown)
    p: list[tuple[str, Any]] = [
        (t("inv_sum_state"), info.created.replace("T", " ")),
        (t("inv_sum_roots"), "\n".join(info.roots)),
        (t("inv_sum_files_all"), len(all_rows)),
        (t("inv_sum_files_shown"), len(shown)),
        (t("inv_sum_size_shown"), total),
        (t("inv_sum_filter"), describe_filter(flt, t)),
        (t("inv_sum_hash"), t("inv_hash_" + info.hash_mode)),
    ]
    if old_info is not None and res is not None:
        p += [(t("inv_sum_compare_with"), old_info.created.replace("T", " ")),
              (t("inv_sum_new"), res.summary["new"]), (t("inv_sum_deleted"), res.summary["deleted"]),
              (t("inv_sum_modified"), res.summary["modified"]), (t("inv_sum_moved"), res.summary["moved"]),
              (t("inv_sum_renamed"), res.summary["renamed"]), (t("inv_sum_unchanged"), res.summary["unchanged"]),
              (t("inv_sum_basis"), t("inv_basis_" + res.hash_basis.replace("+", "_")))]
        if res.ambiguous:
            p.append((t("inv_sum_ambiguous"), res.ambiguous))
        if res.root_changed:
            p.append((t("inv_sum_root_changed"), t("inv_note_root_changed")))
    p += [(t("inv_sum_notes"), t("inv_notes_text"))]
    return p
