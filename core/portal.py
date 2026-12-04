"""The only screens a CII contributor or member-company login can reach.

Every other view requires a Secretariat role, so these users are refused there by default.
"""
from pathlib import Path

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from . import models as m
from .forms import form_for
from .history import describe, snapshot
from .services import audit, extract_text

ALLOWED = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".csv", ".jpg", ".jpeg", ".png",
           ".webp", ".heic", ".mp4", ".mov"}
MAX_SIZE = 200 * 1024 * 1024


def access_of(user):
    return m.PortalAccess.objects.filter(user=user).select_related("member", "vertical").first()


def portal_view(view):
    def wrapped(request, *args, **kwargs):
        access = access_of(request.user)
        if not access:
            raise PermissionDenied
        return view(request, access, *args, **kwargs)
    return wrapped


def check_files(files):
    for upload in files:
        if Path(upload.name).suffix.lower() not in ALLOWED or upload.size > MAX_SIZE:
            raise forms.ValidationError(f"{upload.name}: this file type or size is not accepted.")


def save_upload(upload, user, **fields):
    doc = m.Document(title=Path(upload.name).stem[:250], file=upload, created_by=user,
                     confidentiality="internal", **fields)
    doc.save()
    doc.text = extract_text(doc.file.path)
    doc.save(update_fields=["text"])
    return doc


def shared_documents(member):
    mine = Q(members=member) | Q(meeting__attendance__contact__member=member)
    return m.Document.objects.filter(mine, confidentiality="shareable", archived=False).distinct()


@portal_view
def home(request, access):
    context = {"access": access, "hide_nav": True,
               "submissions": m.CiiActivity.objects.filter(created_by=request.user)}
    member = access.member
    if member:
        context.update(
            member=member, commitments=member.commitments.all(), actions=member.actions.all(),
            participation=m.Attendance.objects.filter(contact__member=member).select_related("meeting", "contact")
            .order_by("-meeting__start"),
            updates=member.portal_updates.all()[:20], documents=shared_documents(member))
    return render(request, "portal/home.html", context)


@portal_view
def submit_activity(request, access, pk=None):
    """New report, or correcting and adding evidence to one of their own until it is approved."""
    if access.member:
        raise PermissionDenied
    if pk:
        activity = get_object_or_404(m.CiiActivity, pk=pk, created_by=request.user)
        if activity.approval == "approved":
            raise PermissionDenied
    else:
        activity = m.CiiActivity()
    reason, existing = activity.review_note, list(activity.documents.all()) if pk else []
    before = snapshot(activity) if pk else {}
    form = form_for(m.CiiActivity)(request.POST or None, instance=activity, user=request.user,
                                   initial={} if pk else {"vertical": access.vertical_id, "date": None})
    del form.fields["members"]  # the member list is not shown to contributors; the Secretariat links them
    files = request.FILES.getlist("photos")
    error = None
    if request.method == "POST" and form.is_valid():
        try:
            check_files(files)
        except forms.ValidationError as problem:
            error = problem.messages[0]
        else:
            with transaction.atomic():
                activity.approval, activity.approved_by, activity.review_note = "submitted", None, ""
                if not pk:
                    activity.created_by = request.user
                form.save()
                for upload in files:
                    save_upload(upload, request.user, activity=activity, date=activity.date)
                audit(request.user, "submit", activity, detail=describe(before, snapshot(activity)) if pk else "")
            messages.success(request, "Thank you. The Secretariat will review your submission.")
            return redirect("portal")
    return render(request, "portal/form.html", {"form": form, "title": "Report a clean-air activity", "files": True,
                                                "error": error, "reason": reason, "existing": existing,
                                                "hide_nav": True})


class UpdateForm(forms.Form):
    proposed_status = forms.ChoiceField(label="New status", required=False)
    note = forms.CharField(label="What has happened", widget=forms.Textarea)
    evidence = forms.FileField(required=False, label="Evidence file")

    def __init__(self, *args, statuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["proposed_status"].choices = [("", "No change")] + list(statuses)

    def clean_evidence(self):
        upload = self.cleaned_data.get("evidence")
        if upload:
            check_files([upload])
        return upload


@portal_view
def propose_update(request, access, kind, pk):
    if not access.member or kind not in ("commitment", "action"):
        raise PermissionDenied
    owned = access.member.commitments if kind == "commitment" else access.member.actions
    target = get_object_or_404(owned, pk=pk)  # only their own company's records
    form = UpdateForm(request.POST or None, request.FILES or None, statuses=type(target).STATUS)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            evidence = None
            if data["evidence"]:
                evidence = save_upload(data["evidence"], request.user)
                evidence.members.add(access.member)
            update = m.PortalUpdate.objects.create(
                member=access.member, note=data["note"], proposed_status=data["proposed_status"],
                evidence=evidence, created_by=request.user, **{kind: target})
            audit(request.user, "submit", update)
        messages.success(request, "Sent to the Secretariat for approval.")
        return redirect("portal")
    return render(request, "portal/form.html", {"form": form, "title": f"Update: {target}", "files": True,
                                                "hide_nav": True})


@portal_view
def download(request, access, pk):
    if not access.member:
        raise PermissionDenied
    doc = get_object_or_404(shared_documents(access.member), pk=pk)
    if not doc.file:
        raise Http404
    audit(request.user, "download", doc)
    response = FileResponse(doc.file.open("rb"), as_attachment=True, filename=Path(doc.file.name).name,
                            content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    return response
