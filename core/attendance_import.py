"""Mark attendance from the report a meeting platform lets you download (Teams, Zoom, Webex CSV)."""
import csv
import re

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from . import models as m
from .permissions import can_edit, require
from .services import audit

MAX_SIZE = 2 * 1024 * 1024


def parse(data):
    """[(name, email)]. Finds the first table with a name column, skipping any summary above it."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
    lines = text.splitlines()
    for number, line in enumerate(lines):
        delimiter = "\t" if "\t" in line else (";" if line.count(";") > line.count(",") else ",")
        header = [c.strip().lower() for c in next(csv.reader([line], delimiter=delimiter), [])]
        name_at = next((i for i, c in enumerate(header) if "name" in c), None)
        email_at = next((i for i, c in enumerate(header) if "mail" in c), None)
        timed = any(word in c for c in header for word in ("join", "duration", "attend"))
        if name_at is None or len(header) < 2 or not (email_at is not None or timed):
            continue
        people, seen = [], set()
        for row in csv.reader(lines[number + 1:], delimiter=delimiter):
            if not any(cell.strip() for cell in row):
                break  # the next section of a Teams report
            name = re.sub(r"\s*\([^)]*\)\s*$", "", row[name_at] if len(row) > name_at else "").strip()[:200]
            email = (row[email_at] if email_at is not None and len(row) > email_at else "").strip().lower()
            key = email or name.lower()
            if name and key not in seen:  # people who rejoined appear more than once
                seen.add(key)
                people.append((name, email))
        return people
    return []


def match(people):
    rows = []
    for name, email in people:
        contact = m.Contact.objects.filter(email__iexact=email).first() if email else None
        if not contact:
            same = list(m.Contact.objects.filter(name__iexact=name)[:2])
            contact = same[0] if len(same) == 1 else None
        rows.append({"name": name, "email": email, "contact": contact,
                     "value": f"c{contact.pk}" if contact else f"g{name}"})
    return rows


def apply(meeting, values):
    marked = []
    for value in values:
        if value[:1] == "c" and value[1:].isdigit():
            contact = m.Contact.objects.filter(pk=value[1:]).first()
            if not contact:
                continue
            row, _ = m.Attendance.objects.get_or_create(meeting=meeting, contact=contact,
                                                        defaults={"invited": False})
        elif value[:1] == "g" and value[1:].strip():
            name = value[1:].strip()[:200]
            row = meeting.attendance.filter(contact=None, guest_name__iexact=name).first() \
                or m.Attendance(meeting=meeting, guest_name=name, invited=False)
        else:
            continue
        if not row.attended:
            row.attended = True
            row.save()
            marked.append(row.name)
    return marked


@require(can_edit)
def attendance_import(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    rows = None
    if request.method == "POST":
        upload = request.FILES.get("file")
        if upload:
            rows = match(parse(upload.read())) if upload.size <= MAX_SIZE else []
            if not rows:
                messages.error(request, "No list of names found. Choose the CSV attendance report (under 2 MB).")
                rows = None
        elif "confirm" in request.POST:
            with transaction.atomic():
                marked = apply(meeting, request.POST.getlist("person"))
                if marked:
                    audit(request.user, "edit", meeting,
                          detail="Attendance imported from file\n" + "\n".join(f"{n}: attended" for n in marked))
            messages.success(request, f"{len(marked)} person(s) marked as attended.")
            return redirect("attendance", pk)
    return render(request, "core/attendance_import.html", {"meeting": meeting, "rows": rows})
