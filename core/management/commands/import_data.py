"""Migrate existing trackers (xlsx / csv) and folders of files.

    manage.py import_data member members.xlsx            (check only)
    manage.py import_data member members.xlsx --commit
    manage.py import_data files "D:\\Old drive\\Forum" --commit

Column headings are the field names shown on screen (the same as the Excel export).
Several values in one cell are separated by ';'. Dates: YYYY-MM-DD or DD/MM/YYYY.
"""
import csv
from datetime import date, datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from core import models as m
from core.display import label, model_fields
from core.registry import ENTITIES
from core.services import audit, extract_text


def read_rows(path):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle))
    book = load_workbook(path, read_only=True, data_only=True)
    rows = [list(r) for r in book.active.iter_rows(values_only=True)]
    book.close()
    return rows


def clean_date(raw):
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, pattern).date()
        except ValueError:
            pass
    return raw  # let validation report it


def related(field, text, create_lists):
    model = field.related_model
    if model is m.Lookup:
        category = field.get_limit_choices_to()["category"]
        found = m.Lookup.objects.filter(category=category, name__iexact=text).first()
        if not found and create_lists:
            found = m.Lookup.objects.create(category=category, name=text)
    elif model is get_user_model():
        found = model.objects.filter(username__iexact=text).first()
    else:
        by = {m.Member: "name", m.Workstream: "name", m.Contact: "name", m.Stakeholder: "organisation",
              m.Meeting: "title", m.Deliverable: "title"}.get(model)
        matches = list(model.objects.filter(**{f"{by}__iexact": text})[:2]) if by else []
        if not matches and text.isdigit():
            matches = list(model.objects.filter(pk=text))
        if len(matches) > 1:
            raise ValueError(f"'{text}' matches more than one {model._meta.verbose_name}")
        found = matches[0] if matches else None
    if not found:
        raise ValueError(f"no {model._meta.verbose_name} called '{text}'")
    return found


def build(model, row, create_lists):
    obj, many = model(), {}
    for field, raw in row.items():
        if raw is None or str(raw).strip() == "":
            continue
        text = raw.strip() if isinstance(raw, str) else raw
        if field.many_to_many:
            many[field.name] = [related(field, part.strip(), create_lists)
                                for part in str(text).split(";") if part.strip()]
        elif field.many_to_one:
            setattr(obj, field.name, related(field, str(text), create_lists))
        else:
            if field.choices:
                lookup = {str(v).lower(): k for k, v in field.choices}
                text = lookup.get(str(text).lower(), text)
            elif field.get_internal_type() == "BooleanField":
                text = str(text).lower() in ("yes", "true", "1", "y")
            elif field.get_internal_type() == "DateField":
                text = text.date() if isinstance(text, datetime) else \
                    text if isinstance(text, date) else clean_date(str(text))
            elif field.get_internal_type() in ("CharField", "TextField", "EmailField"):
                text = str(text)
            setattr(obj, field.name, text)
    return obj, many


class Command(BaseCommand):
    help = "Import existing records or files. Without --commit nothing is saved."

    def add_arguments(self, parser):
        parser.add_argument("kind", help="a record type (member, contact, meeting, ...) or 'files'")
        parser.add_argument("path")
        parser.add_argument("--commit", action="store_true")
        parser.add_argument("--create-lists", action="store_true", help="add unknown drop-down values")

    def handle(self, kind, path, commit, create_lists, **options):
        path = Path(path)
        if not path.exists():
            raise CommandError(f"Not found: {path}")
        if kind == "files":
            return self.import_files(path, commit)
        if kind not in ENTITIES or kind == "document":
            raise CommandError(f"Choose one of: files, {', '.join(k for k in ENTITIES if k != 'document')}")
        model = ENTITIES[kind].model
        rows = read_rows(path)
        if not rows:
            raise CommandError("The file is empty.")
        known = {}
        for field in model_fields(model):
            if field.editable:
                known[field.name.lower()] = known[label(model, field.name).lower()] = field
        columns = [known.get(str(h or "").strip().lower()) for h in rows[0]]
        ignored = [str(h) for h, c in zip(rows[0], columns) if c is None and h]
        if ignored:
            self.stdout.write(f"Ignored columns: {', '.join(ignored)}")

        good, errors = 0, []
        with transaction.atomic():
            for number, values in enumerate(rows[1:], start=2):
                if not any(v not in (None, "") for v in values):
                    continue
                try:
                    with transaction.atomic():
                        obj, many = build(model, {c: v for c, v in zip(columns, values) if c}, create_lists)
                        obj.full_clean()
                        obj.save()
                        for name, items in many.items():
                            getattr(obj, name).set(items)
                        audit(None, "import", obj, detail=path.name)
                    good += 1
                except Exception as error:  # report every bad row, not only the first
                    errors.append(f"Row {number}: {getattr(error, 'message_dict', error)}")
            if errors or not commit:
                transaction.set_rollback(True)
        for message in errors:
            self.stdout.write(message)
        if errors:
            raise CommandError(f"{len(errors)} row(s) have errors. Nothing was imported.")
        self.stdout.write(f"{good} row(s) {'imported' if commit else 'OK; run again with --commit'}.")

    def import_files(self, folder, commit):
        files = [p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(("~$", "."))]
        added = 0
        for source in files:
            origin = f"Imported from {source.relative_to(folder).as_posix()}"
            if m.AuditLog.objects.filter(action="import", entity="document", detail=origin).exists():
                continue
            added += 1
            if not commit:
                continue
            with source.open("rb") as handle:
                doc = m.Document(title=source.stem[:250], caption=origin[:300],
                                 date=date.fromtimestamp(source.stat().st_mtime))
                doc.file.save(source.name, File(handle), save=True)
            doc.text = extract_text(doc.file.path)
            doc.save(update_fields=["text"])
            audit(None, "import", doc, detail=origin)
        self.stdout.write(f"{added} new file(s) {'imported' if commit else 'found; run again with --commit'}.")
