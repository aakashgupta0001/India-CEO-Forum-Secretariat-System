"""Full export in open formats, and backups, without developer help."""
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import FileResponse
from django.shortcuts import render
from django.utils import timezone

from .permissions import is_admin, require
from .services import audit, csv_text


def add_files(archive):
    root = Path(settings.MEDIA_ROOT)
    if root.exists():
        for path in root.rglob("*"):
            if path.is_file():
                archive.write(path, f"files/{path.relative_to(root).as_posix()}")


def write_export(target):
    """One CSV per table (raw values and IDs) plus every stored file."""
    secret = {"twofactor", "loginthrottle"}  # sign-in secrets are not data to hand around
    models = [x for x in apps.get_app_config("core").get_models() if x._meta.model_name not in secret]
    models.append(get_user_model())
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for model in models:
            fields = [f for f in model._meta.fields if f.name != "password"]
            many = list(model._meta.many_to_many)
            if model is get_user_model():
                many = [f for f in many if f.name == "groups"]
            header = [f.attname for f in fields] + [f.name for f in many]
            rows = []
            for obj in model._default_manager.order_by("pk"):
                row = [getattr(obj, f.attname) for f in fields]
                row = ["" if v is None else str(v) for v in row]
                row += [";".join(str(x.pk) for x in getattr(obj, f.name).all()) for f in many]
                rows.append(row)
            archive.writestr(f"data/{model._meta.model_name}.csv", csv_text(header, rows))
        add_files(archive)


def write_backup(folder):
    """Consistent database snapshot plus files; restore by unzipping into the data folder."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"forum-backup-{timezone.localtime():%Y%m%d-%H%M%S}.zip"
    with tempfile.TemporaryDirectory() as temp:
        snapshot = Path(temp) / "forum.sqlite3"
        source = sqlite3.connect(settings.DATABASES["default"]["NAME"])
        copy = sqlite3.connect(snapshot)
        try:
            source.backup(copy)
            result = copy.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            copy.close()
            source.close()
        if result != "ok":
            raise RuntimeError(f"Database integrity check failed: {result}")
        partial = target.with_suffix(".partial")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "forum.sqlite3")
            add_files(archive)
        partial.replace(target)
    return target


@require(is_admin)
def export_all_view(request):
    if request.method != "POST":
        return render(request, "core/confirm.html", {
            "title": "Export all data and files",
            "text": "Downloads every record as CSV and every stored file in one ZIP. It includes personal data "
                    "and restricted documents, so store it securely.", "back": "/"})
    handle = tempfile.TemporaryFile()
    write_export(handle)
    handle.seek(0)
    audit(request.user, "export", detail="Full export", entity="all")
    return FileResponse(handle, as_attachment=True,
                        filename=f"forum-export-{timezone.localdate():%Y%m%d}.zip")
