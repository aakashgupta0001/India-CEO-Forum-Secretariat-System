"""Turning model fields into text for screens and exports."""
from datetime import date, datetime

from django.utils import timezone

from . import models as m
from .permissions import visible


def custom_fields(model):
    return list(m.CustomField.objects.filter(entity=model._meta.model_name, active=True))


def model_fields(model):
    """Fields people see: everything except internal plumbing and extracted text."""
    skip = {"id", "extra", "text", "series", "created_at", "updated_at", "created_by", "status_extra"}
    return [f for f in list(model._meta.fields) + list(model._meta.many_to_many) if f.name not in skip]


def label(model, name):
    text = str(model._meta.get_field(name).verbose_name)
    return text[:1].upper() + text[1:]


def value(obj, name, user=None):
    field = obj._meta.get_field(name)
    if field.many_to_many:
        return ", ".join(str(x) for x in getattr(obj, name).all())
    raw = getattr(obj, name)
    if raw is None or raw == "":
        return ""
    if field.choices:
        return getattr(obj, f"get_{name}_display")()
    if isinstance(raw, bool):
        return "Yes" if raw else "No"
    if isinstance(raw, datetime):
        return f"{timezone.localtime(raw):%d %b %Y %H:%M}"
    if isinstance(raw, date):
        return f"{raw:%d %b %Y}"
    if field.many_to_one and isinstance(raw, m.Document) and user is not None:
        if not visible(m.Document.objects.filter(pk=raw.pk), user).exists():
            return "(restricted document)"
    if field.get_internal_type() == "FileField":
        return raw.name.rsplit("/", 1)[-1]
    return str(raw)
