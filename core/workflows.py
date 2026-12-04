"""Meetings, minutes and documents."""
import mimetypes
from datetime import timedelta, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMessage
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import models as m
from .display import custom_fields
from .forms import BulkUploadForm, form_for
from .permissions import can_approve, can_edit, has_role, require, visible
from .services import audit, extract_text, table_response


def email_configured():
    return settings.EMAIL_BACKEND != "django.core.mail.backends.filebased.EmailBackend"


NOT_SENT = "Email is not set up, so nothing was sent. Copies were saved in the data\\outbox folder."


def attendance_state(meeting):
    return {a.pk: (a.name, f"invited {'yes' if a.invited else 'no'}, RSVP {a.get_rsvp_display()}, "
                           f"attended {'yes' if a.attended else 'no'}")
            for a in meeting.attendance.select_related("contact__member")}


# ---- invitations and attendance -------------------------------------------------

def mailable(meeting, **kw):
    rows = meeting.attendance.filter(**kw).exclude(contact__consent="withdrawn").exclude(contact__email="")
    return sorted({a.contact.email for a in rows.filter(contact__isnull=False).select_related("contact")})


def ics(meeting):
    def esc(text):
        return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,") \
            .replace("\r", "").replace("\n", "\\n")

    def stamp(moment):
        return f"{moment.astimezone(dt_timezone.utc):%Y%m%dT%H%M%SZ}"

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Forum Secretariat//EN", "BEGIN:VEVENT",
             f"UID:meeting-{meeting.pk}@forum-secretariat", f"DTSTAMP:{stamp(timezone.now())}",
             f"DTSTART:{stamp(meeting.start)}", f"DTEND:{stamp(meeting.end or meeting.start + timedelta(hours=1))}",
             f"SUMMARY:{esc(meeting.title)}", f"LOCATION:{esc(meeting.venue or meeting.online_link)}",
             f"DESCRIPTION:{esc(meeting.agenda)}", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


@require(can_edit)
def attendance(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    if request.method == "POST":
        valid_rsvp = dict(m.Attendance.RSVP)
        with transaction.atomic():
            before = attendance_state(meeting)
            for row in meeting.attendance.all():
                if f"remove_{row.pk}" in request.POST:
                    row.delete()
                    continue
                row.invited = f"invited_{row.pk}" in request.POST
                row.attended = f"attended_{row.pk}" in request.POST
                rsvp = request.POST.get(f"rsvp_{row.pk}", "")
                row.rsvp = rsvp if rsvp in valid_rsvp else ""
                row.save()
            ids = [i for i in request.POST.getlist("add") if i.isdigit()]
            for contact in m.Contact.objects.filter(pk__in=ids):
                m.Attendance.objects.get_or_create(meeting=meeting, contact=contact)
            for name in request.POST.get("guests", "").splitlines():
                if name.strip():
                    m.Attendance.objects.create(meeting=meeting, guest_name=name.strip()[:200])
            after = attendance_state(meeting)
            lines = [f"Added {name}: {state}" for pk_, (name, state) in after.items() if pk_ not in before]
            lines += [f"Removed {name} (was {state})" for pk_, (name, state) in before.items() if pk_ not in after]
            lines += [f"{name}: {before[pk_][1]} \u2192 {state}" for pk_, (name, state) in after.items()
                      if pk_ in before and before[pk_][1] != state]
            if lines:
                audit(request.user, "edit", meeting, detail="Attendance\n" + "\n".join(lines))
        messages.success(request, "Attendance saved.")
        return redirect("attendance", pk)
    present = meeting.attendance.exclude(contact=None).values("contact")
    return render(request, "core/attendance.html", {
        "meeting": meeting, "rows": meeting.attendance.select_related("contact__member"),
        "contacts": m.Contact.objects.exclude(pk__in=present).select_related("member"),
        "rsvp": m.Attendance.RSVP})


@require(has_role)
def attendance_list(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    rows = []
    for a in meeting.attendance.select_related("contact__member"):
        c = a.contact
        rows.append([c.name if c else a.guest_name, (c.member.name if c and c.member else ""),
                     c.role if c else "", "Yes" if a.invited else "No", a.get_rsvp_display(),
                     "Yes" if a.attended else "No"])
    header = ["Name", "Organisation", "Role", "Invited", "RSVP", "Attended"]
    fmt = request.GET.get("format")
    if fmt in ("xlsx", "csv"):
        audit(request.user, "export", meeting, detail="Attendance list")
        return table_response(f"attendance-{meeting.pk}", header, rows, fmt)
    return render(request, "core/attendance_print.html", {"meeting": meeting, "header": header, "rows": rows})


@require(can_edit)
@require_POST
def invite(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    recipients = mailable(meeting, invited=True)
    body = "\n".join(filter(None, [
        f"You are invited to: {meeting.title}",
        f"When: {timezone.localtime(meeting.start):%A %d %B %Y, %H:%M} IST",
        f"Venue: {meeting.venue}" if meeting.venue else "",
        f"Join online: {meeting.online_link}" if meeting.online_link else "",
        f"\nAgenda:\n{meeting.agenda}" if meeting.agenda else ""]))
    for address in recipients:  # one message each, so addresses are not disclosed to each other
        mail = EmailMessage(f"Invitation: {meeting.title}", body, to=[address])
        mail.attach("invite.ics", ics(meeting), "text/calendar")
        mail.send()
    note = "" if email_configured() else "NOT SENT (email not set up): "
    audit(request.user, "invite", meeting, detail=note + ", ".join(recipients))
    if not recipients:
        messages.error(request, "No invited contacts have an email address and unwithdrawn consent.")
    elif email_configured():
        messages.success(request, f"Invitation sent to {len(recipients)} contact(s).")
    else:
        messages.error(request, NOT_SENT)
    return redirect(meeting)


@require(has_role)
def participation_export(request, pk):
    member = get_object_or_404(m.Member, pk=pk)
    rows = [[a.meeting.title, f"{timezone.localtime(a.meeting.start):%d %b %Y}", a.contact.name,
             a.get_rsvp_display(), "Yes" if a.attended else "No"]
            for a in m.Attendance.objects.filter(contact__member=member).select_related("meeting", "contact")
            .order_by("-meeting__start") if a.invited or a.attended]
    audit(request.user, "export", member, detail="Participation")
    return table_response(f"participation-{pk}", ["Meeting", "Date", "Representative", "RSVP", "Attended"], rows,
                          request.GET.get("format"))


@require(has_role)
def calendar_file(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    response = HttpResponse(ics(meeting), content_type="text/calendar")
    response["Content-Disposition"] = f'attachment; filename="meeting-{pk}.ics"'
    return response


# ---- minutes --------------------------------------------------------------------

TEMPLATE = """MINUTES

Meeting: {title}
Date: {date}
Venue: {venue}

Participants:
{people}

Agenda:
{agenda}

Discussion:
[to be filled]

Decisions:
{decisions}

Action items (action / owner / due date):
{actions}
"""


def minutes_skeleton(meeting):
    """Filled only from recorded data; missing information is shown as a placeholder."""
    people = "\n".join(f"- {a.name}" for a in meeting.attendance.filter(attended=True)) or "[attendance not recorded]"
    decisions = "\n".join(f"- {d.text}" for d in meeting.decisions.all()) or "[no decisions recorded]"
    actions = "\n".join(
        f"- {a.description} / {a.owner or a.owner_contact or '[owner]'} / "
        f"{a.due_date.strftime('%d %b %Y') if a.due_date else '[due date]'}"
        for a in meeting.actions.all()) or "[no actions recorded]"
    return TEMPLATE.format(title=meeting.title, date=f"{timezone.localtime(meeting.start):%d %B %Y}",
                           venue=meeting.venue or "[venue]", people=people,
                           agenda=meeting.agenda or "[agenda]", decisions=decisions, actions=actions)


@require(can_edit)
def minutes_edit(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    if request.method == "POST":
        text = request.POST.get("minutes", "").replace("\r\n", "\n")
        if text != meeting.minutes:
            previous = meeting.minutes
            meeting.minutes = text
            meeting.minutes_version += 1
            meeting.minutes_status, meeting.approved_by = "draft", None
            meeting.save()
            detail = f"Minutes version {meeting.minutes_version}"
            if previous:
                detail += f"\nPrevious text:\n{previous}"
            audit(request.user, "edit", meeting, detail=detail)
        messages.success(request, "Minutes saved.")
        return redirect(meeting)
    return render(request, "core/minutes.html", {"meeting": meeting,
                                                 "text": meeting.minutes or minutes_skeleton(meeting)})


@require(has_role)
@require_POST
def minutes_action(request, pk, step):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    allowed = {"submit": (can_edit, ["draft"]), "approve": (can_approve, ["submitted"]),
               "return": (can_approve, ["submitted", "approved"]),
               "circulate": (can_edit, ["approved", "circulated"])}
    if step not in allowed:
        raise Http404
    test, states = allowed[step]
    if not test(request.user):
        raise PermissionDenied
    # The version field stops someone approving text that changed after they read it.
    if (meeting.minutes_status not in states or not meeting.minutes.strip()
            or request.POST.get("version") != str(meeting.minutes_version)):
        messages.error(request, "The minutes have changed or are not at the right stage. Review them and try again.")
        return redirect(meeting)

    if step == "circulate":
        recipients = mailable(meeting, invited=True) or mailable(meeting, attended=True)
        extra = [x.strip() for x in request.POST.get("also", "").split(",") if "@" in x]
        recipients = sorted(set(recipients + extra))
        if not recipients:
            messages.error(request, "No recipients with an email address and without withdrawn consent.")
            return redirect(meeting)
        if "send" in request.POST:
            for address in recipients:
                EmailMessage(f"Minutes: {meeting.title}", meeting.minutes, to=[address]).send()
            if not email_configured():  # do not record a circulation that did not happen
                messages.error(request, NOT_SENT + " Not recorded as circulated. If you sent the minutes yourself, "
                                                   "untick 'send by email' and circulate again to record it.")
                return redirect(meeting)
        m.MinutesCirculation.objects.create(meeting=meeting, version=meeting.minutes_version, sent_by=request.user,
                                            recipients=", ".join(recipients), text=meeting.minutes)
        meeting.minutes_status = "circulated"
    else:
        meeting.minutes_status = {"submit": "submitted", "approve": "approved", "return": "draft"}[step]
        meeting.approved_by = request.user if step == "approve" else None
    meeting.save()
    audit(request.user, step, meeting, detail=f"Minutes version {meeting.minutes_version}")
    messages.success(request, f"Minutes: {meeting.get_minutes_status_display().lower()}.")
    return redirect(meeting)


# ---- documents ------------------------------------------------------------------

INLINE = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"}


@require(has_role)
def download(request, pk):
    doc = get_object_or_404(visible(m.Document.objects.all(), request.user), pk=pk)
    if not doc.file:
        if doc.external_link:
            audit(request.user, "open-link", doc)
            return redirect(doc.external_link)
        raise Http404
    suffix = Path(doc.file.name).suffix.lower()
    inline = "inline" in request.GET and suffix in INLINE  # HTML, SVG etc. are never rendered
    try:
        handle = doc.file.open("rb")
    except FileNotFoundError:
        raise Http404("The file is missing from storage.")
    if "thumb" not in request.GET:
        audit(request.user, "download", doc)
    response = FileResponse(
        handle, as_attachment=not inline, filename=Path(doc.file.name).name,
        content_type=mimetypes.guess_type(doc.file.name)[0] if inline else "application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require(can_approve)
@require_POST
def approve_document(request, pk):
    doc = get_object_or_404(m.Document, pk=pk)
    with transaction.atomic():
        doc.versions().update(is_approved=False)
        m.Document.objects.filter(pk=pk).update(is_approved=True)
        audit(request.user, "approve", doc)
    messages.success(request, f"Version {doc.version} is now the latest approved version.")
    return redirect(doc)


@require(can_edit)
def new_version(request, pk):
    old = get_object_or_404(visible(m.Document.objects.all(), request.user), pk=pk)
    latest = old.versions().first()
    copied = ["title", "document_type", "confidentiality", "meeting", "workstream", "deliverable", "commitment",
              "engagement", "state", "city", "sector", "caption", "photo_credit", "usage_consent", "ai_excluded"]
    initial = {}
    for name in copied:
        raw = getattr(latest, m.Document._meta.get_field(name).attname)
        initial[name] = raw
    initial["members"], initial["tags"] = list(latest.members.all()), list(latest.tags.all())
    form = form_for(m.Document)(request.POST or None, request.FILES or None, initial=initial, user=request.user)
    for cf in custom_fields(m.Document):
        form.initial[f"custom_{cf.pk}"] = latest.extra.get(str(cf.pk), "")
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            doc = form.instance
            doc.created_by = request.user
            doc.series_id = latest.series_id or latest.pk
            doc.version = latest.version + 1
            form.save()
            doc.text = extract_text(doc.file.path) if doc.file else ""
            doc.save(update_fields=["text"])
            audit(request.user, "create", doc, detail=f"New version of document {old.pk}")
        return redirect(doc)
    return render(request, "core/form.html", {"form": form, "title": f"New version of {latest.title}"})


@require(can_edit)
def bulk_upload(request):
    initial = {name: request.GET[name] for name in ("meeting", "workstream") if request.GET.get(name)}
    form = BulkUploadForm(request.POST or None, request.FILES or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        plain = [f for f in BulkUploadForm.Meta.fields if f not in ("members", "tags")]
        extra = {str(c.pk): str(data.get(f"custom_{c.pk}") or "") for c in form.custom}
        for upload in data["files"]:
            doc = m.Document(title=Path(upload.name).stem[:250], file=upload, created_by=request.user,
                             extra=dict(extra), **{name: data[name] for name in plain})
            doc.date = doc.date or timezone.localdate()
            doc.save()
            doc.members.set(data["members"])
            doc.tags.set(data["tags"])
            doc.text = extract_text(doc.file.path)
            doc.save(update_fields=["text"])
            audit(request.user, "create", doc, detail="Bulk upload")
        messages.success(request, f"{len(data['files'])} file(s) uploaded.")
        return redirect(data["meeting"] or "gallery")
    return render(request, "core/form.html", {"form": form, "title": "Upload several files or photos"})


@require(has_role)
def gallery(request):
    docs = visible(m.Document.objects.all(), request.user).select_related("meeting").order_by(
        "-meeting__start", "-date", "-pk")
    meeting = request.GET.get("meeting", "")
    if meeting.isdigit():
        docs = docs.filter(meeting=meeting)
    suffixes = tuple(m.Document.IMAGES) + (".mp4", ".mov", ".webm", ".m4v", ".3gp", ".heic")
    items = [d for d in docs if d.file.name.lower().endswith(suffixes)]
    fmt = request.GET.get("format")
    if fmt in ("xlsx", "csv"):
        audit(request.user, "export", entity="gallery", detail=f"{len(items)} rows as {fmt}")
        return table_response("gallery", ["Title", "Caption", "Event", "Date", "Photo credit", "Cleared for use",
                                          "Confidentiality", "File"],
                              [[d.title, d.caption, d.meeting or "", d.date, d.photo_credit,
                                "Yes" if d.usage_consent else "No", d.get_confidentiality_display(),
                                d.file.name.rsplit("/", 1)[-1]] for d in items], fmt)
    items = items[:200]
    return render(request, "core/gallery.html", {"items": items, "meeting": meeting})
