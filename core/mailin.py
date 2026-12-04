"""Turn forwarded emails into correspondence records with their attachments."""
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from . import models as m
from .services import audit, extract_text

MAX_ATTACHMENT = 50 * 1024 * 1024


def body_text(message):
    part = message.get_body(preferencelist=("plain", "html"))
    if not part:
        return ""
    try:
        return part.get_content()
    except (LookupError, UnicodeError):
        return ""


def add_file(engagement, name, data, caption=""):
    name = Path(str(name).replace("\\", "/")).name[:150] or "attachment"
    letter = m.Lookup.objects.filter(category="document_type", name="Letter").first()
    doc = m.Document(title=name[:250], engagement=engagement, date=engagement.date, caption=caption[:300],
                     document_type=letter)
    doc.file.save(name, ContentFile(data), save=True)
    doc.text = extract_text(doc.file.path)
    doc.save(update_fields=["text"])


def import_email(raw, user=None):
    """Returns the new record, or None if this message was imported before."""
    message = message_from_bytes(raw, policy=policy.default)
    subject = str(message["Subject"] or "(no subject)").strip()[:300]
    identity = str(message["Message-ID"] or f"{subject}|{message['Date']}").strip()[:250]
    if m.AuditLog.objects.filter(action="mail-in", detail=identity).exists():
        return None
    try:
        day = timezone.localtime(parsedate_to_datetime(str(message["Date"]))).date()
    except (TypeError, ValueError):
        day = timezone.localdate()
    sender = parseaddr(str(message["From"] or ""))[1].lower()
    contact = m.Contact.objects.filter(email__iexact=sender).first() if sender else None
    with transaction.atomic():
        engagement = m.Engagement.objects.create(
            subject=subject, date=day, direction="in", response_status="to_reply",
            member=contact.member if contact else None,
            outcome=f"From: {message['From']}\nTo: {message['To']}\n\n{body_text(message)[:5000]}")
        add_file(engagement, "message.eml", raw, subject)
        for part in message.iter_attachments():
            data = part.get_payload(decode=True)
            if data and len(data) <= MAX_ATTACHMENT:
                add_file(engagement, part.get_filename() or "attachment", data, f"Attachment to: {subject}")
        audit(user, "mail-in", engagement, detail=identity)
    return engagement
