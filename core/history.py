"""Old and new values for the audit trail and the history shown on each record."""
from .display import custom_fields, label, model_fields, value
from .models import Document

MAX_VALUE = 5000


def snapshot(obj):
    """Field label -> text. Take it BEFORE a form validates, because validation changes the object."""
    model, values = type(obj), {}
    for field in model_fields(model):
        target = getattr(obj, field.name) if field.many_to_one else None
        if isinstance(target, Document) and target.confidentiality == "restricted":
            text = f"restricted document #{target.pk}"  # history is read by people who may not see the title
        else:
            text = value(obj, field.name)
        values[label(model, field.name)] = text
    for custom in custom_fields(model):
        values[custom.label] = obj.extra.get(str(custom.pk), "")
    return values


def describe(before, after):
    lines = []
    for name, new in after.items():
        old = before.get(name, "")
        if old != new:
            lines.append(f"{name}: {old[:MAX_VALUE] or '(empty)'} → {new[:MAX_VALUE] or '(empty)'}")
    return "\n".join(lines) or "Saved without changes"
