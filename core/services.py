import csv
import io
import logging
import re
import zipfile
from pathlib import Path

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from .models import AuditLog

log = logging.getLogger(__name__)
MAX_TEXT = 2_000_000


def audit(user, action, obj=None, detail="", entity=""):
    AuditLog.objects.create(
        user=user if user and user.is_authenticated else None, action=action, detail=detail,
        entity=entity or (obj._meta.model_name if obj is not None else ""),
        object_id=str(obj.pk or "") if obj is not None else "",
        label=str(obj)[:300] if obj is not None else "",
    )


def extract_text(path):
    """Best-effort text for search. Scanned images and recordings are not readable."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        if ext in {".txt", ".md", ".csv", ".eml", ".vtt", ".srt"}:
            with path.open(encoding="utf-8", errors="ignore") as handle:
                return handle.read(MAX_TEXT)
        if ext == ".pdf":
            from pypdf import PdfReader
            return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)[:MAX_TEXT]
        if ext in {".docx", ".pptx", ".xlsx"}:
            wanted = re.compile(r"(word/document|ppt/slides/slide\d+|xl/sharedStrings)\.xml$")
            parts = []
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if wanted.match(info.filename) and info.file_size < 20_000_000:
                        xml = archive.read(info).decode("utf-8", "ignore")
                        xml = re.sub(r"</(w:p|a:p|si)>", "\n", xml)
                        parts.append(re.sub(r"<[^>]+>", "", xml))
            return "\n".join(parts)[:MAX_TEXT]
    except Exception:  # a damaged file must not block the upload
        log.warning("Could not read text from %s", path, exc_info=True)
    return ""


def safe_cell(value):
    """Text only, with spreadsheet formula injection neutralised."""
    value = ILLEGAL_CHARACTERS_RE.sub("", "" if value is None else str(value))[:32000]
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def csv_text(header, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([[safe_cell(v) for v in row] for row in rows])
    return "﻿" + out.getvalue()


def workbook_response(name, sheets):
    """sheets: list of (title, header, rows)."""
    book = Workbook()
    book.remove(book.active)
    for title, header, rows in sheets:
        sheet = book.create_sheet(title[:31])
        sheet.append(header)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            sheet.append([safe_cell(v) for v in row])
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 24
        sheet.freeze_panes = "A2"
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    book.save(response)
    response["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    return response


def table_response(name, header, rows, fmt):
    if fmt == "csv":
        response = HttpResponse(csv_text(header, rows), content_type="text/csv; charset=utf-8")
    else:
        fmt = "xlsx"
        book = Workbook()
        sheet = book.active
        sheet.title = name[:31]
        sheet.append(header)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            sheet.append([safe_cell(v) for v in row])
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 24
        sheet.freeze_panes = "A2"
        response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        book.save(response)
    response["Content-Disposition"] = f'attachment; filename="{name}.{fmt}"'
    return response
