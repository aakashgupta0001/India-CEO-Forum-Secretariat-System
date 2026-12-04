"""Approvals, reports, results, scoring, checklists, retention and consolidated views."""
import csv
import re
from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Count, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import models as m
from . import office, reports
from .permissions import can_approve, can_edit, has_role, is_admin, require
from .registry import ENTITIES
from .services import audit, table_response
from .workflows import NOT_SENT, email_configured


def back(request, obj):
    return redirect(obj.get_absolute_url())


# ---- approval of content, submissions, case studies and reports ------------------

@require(has_role)
@require_POST
def approval(request, key, pk, step):
    entity = ENTITIES.get(key)
    if not entity or not issubclass(entity.model, m.Approvable) or step not in ("submit", "approve", "return"):
        raise Http404
    obj = get_object_or_404(entity.model, pk=pk)
    if not obj.needs_approval:
        raise Http404
    allowed = can_edit(request.user) if step == "submit" else can_approve(request.user)
    if not allowed:
        raise PermissionDenied
    required = {"submit": ["draft"], "approve": ["submitted"], "return": ["submitted", "approved"]}[step]
    if obj.approval not in required:
        messages.error(request, "This record is not at that stage.")
        return back(request, obj)
    obj.approval = {"submit": "submitted", "approve": "approved", "return": "draft"}[step]
    obj.approved_by = request.user if step == "approve" else None
    changed = ["approval", "approved_by", "updated_at"]
    note = ""
    if isinstance(obj, m.CiiActivity):
        note = obj.review_note = request.POST.get("note", "").strip()[:2000] if step == "return" else ""
        changed.append("review_note")
    obj.save(update_fields=changed)
    audit(request.user, step, obj, detail=note)
    messages.success(request, f"{obj.get_approval_display()}.")
    return back(request, obj)


# ---- reports ----------------------------------------------------------------------

@require(can_edit)
def report_content(request, pk):
    report = get_object_or_404(m.Report, pk=pk)
    if request.method == "POST":
        previous = report.content
        if "regenerate" in request.POST:
            text = reports.generate(report)
        else:
            text = request.POST.get("content", "").replace("\r\n", "\n")
        if text != previous:
            report.content = text
            report.version += 1
            report.approval, report.approved_by = "draft", None
            report.save()
            audit(request.user, "edit", report, detail=f"Version {report.version}\nPrevious text:\n{previous}")
        messages.success(request, "Draft saved.")
        return redirect("report_preview", pk)
    return render(request, "core/report_edit.html", {"report": report})


def parts_of(report, text):
    return reports.resolve_images(reports.blocks(text), report.template.audience)


def rendered(report):
    """The text as the audience will see it. Naming rules apply to hand edits too."""
    audience = report.template.audience
    return reports.anonymise(report.content, audience)


@require(has_role)
def report_preview(request, pk):
    report = get_object_or_404(m.Report, pk=pk)
    return render(request, "core/report_preview.html", {
        "report": report, "blocks": parts_of(report, rendered(report)),
        "rule": m.AudienceRule.objects.filter(audience=report.template.audience).first(),
        "issues": report.issues.all()})


@require(has_role)
def report_export(request, pk, fmt):
    report = get_object_or_404(m.Report, pk=pk)
    parts = parts_of(report, rendered(report))
    if report.approval != "approved":
        parts.insert(0, ("p", "DRAFT - not approved for circulation"))
    name = re.sub(r"[^A-Za-z0-9]+", "-", reports.anonymise(report.title, report.template.audience)).strip("-")
    name = f"{name or 'report'}-v{report.version}"
    if fmt == "docx":
        template = report.template.word_file
        data = office.docx(parts, template.path if template else None)
        kind = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "pptx":
        template = report.template.pptx_file
        data = office.pptx(parts, template.path if template else None)
        kind = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif fmt == "xlsx":
        rows = []
        for block, value in parts:
            rows += value if block == "table" else [[value["caption"] if block == "image" else value]]
        template = report.template.xlsx_file
        if template:
            data = office.xlsx(parts, template.path)
            kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            audit(request.user, "export", report, detail="xlsx")
            width = max((len(r) for r in rows), default=1)
            return table_response(name, ["Content"] + [""] * (width - 1), rows, "xlsx")
    else:
        raise Http404
    audit(request.user, "export", report, detail=fmt)
    response = HttpResponse(data, content_type=kind)
    response["Content-Disposition"] = f'attachment; filename="{name}.{fmt}"'
    return response


@require(can_edit)
@require_POST
def report_issue(request, pk):
    report = get_object_or_404(m.Report, pk=pk)
    recipients = [x.strip() for x in re.split(r"[,;\n]", request.POST.get("recipients", "")) if x.strip()]
    if report.approval != "approved" or request.POST.get("version") != str(report.version):
        messages.error(request, "Only the approved, current version can be issued.")
    elif not recipients:
        messages.error(request, "Enter who the report was issued to.")
    else:
        text = rendered(report)
        if "send" in request.POST:
            addresses = [r for r in recipients if "@" in r]
            for address in addresses:
                mail = EmailMessage(reports.anonymise(report.title, report.template.audience),
                                    "The report is attached.", to=[address])
                template = report.template.word_file
                mail.attach("report.docx", office.docx(parts_of(report, text), template.path if template else None),
                            "application/octet-stream")
                mail.send()
            if not addresses or not email_configured():
                messages.error(request, NOT_SENT if addresses else "No email addresses in the recipients.")
                return redirect("report_preview", pk)
        m.ReportIssue.objects.create(report=report, version=report.version, issued_by=request.user,
                                     recipients=", ".join(recipients), content=text)
        audit(request.user, "issue", report, detail=f"Version {report.version} to {', '.join(recipients)}")
        messages.success(request, "Issue recorded.")
    return redirect("report_preview", pk)


# ---- results ----------------------------------------------------------------------

def parse_day(text, default):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return default


@require(has_role)
def results_overview(request):
    today = timezone.localdate()
    start = parse_day(request.GET.get("from"), date(today.year - (today.month < 4), 4, 1))  # financial year
    end = parse_day(request.GET.get("to"), today)
    rows = []
    for indicator in m.Indicator.objects.all():
        rows.append({"i": indicator, "period": indicator.actual(start, end), "total": indicator.actual()})
    by_attribution = m.Result.objects.filter(date__range=(start, end)).values("attribution") \
        .annotate(total=Sum("quantity"), n=Count("pk")).order_by("attribution")
    if request.GET.get("format"):
        return table_response("results", ["Indicator", "Level", "Baseline", "Target", "In period", "To date"], [
            [r["i"].name, r["i"].get_level_display(), r["i"].baseline, r["i"].target, r["period"], r["total"]]
            for r in rows], request.GET["format"])
    labels = dict(m.Result.ATTRIBUTION)
    return render(request, "core/results.html", {
        "rows": rows, "start": start, "end": end,
        "attribution": [(labels[a["attribution"]], a["n"], a["total"]) for a in by_attribution]})


# ---- consolidated view of CII activity ---------------------------------------------

@require(has_role)
def cross_view(request):
    today = timezone.localdate()
    start = parse_day(request.GET.get("from"), today - timedelta(days=365))
    end = parse_day(request.GET.get("to"), today)
    qs = m.CiiActivity.objects.filter(approval="approved", date__range=(start, end))
    groups = []
    for label, field, lookup in (("Vertical or office", "vertical__name", "vertical"), ("Region", "region__name", "region"),
                                 ("Sector", "sector__name", "sector"), ("Theme", "theme__name", "theme")):
        rows = qs.values(field, lookup).annotate(n=Count("pk"), people=Sum("participants")).order_by("-n")
        groups.append((label, lookup, [(r[field] or "Not recorded", r[lookup], r["n"], r["people"] or 0) for r in rows]))
    if request.GET.get("format"):
        return table_response("cii-activity", ["By", "Name", "Activities", "Participants"],
                              [[label, name, n, people] for label, _, rows in groups for name, _, n, people in rows],
                              request.GET["format"])
    return render(request, "core/cross.html", {"groups": groups, "start": start, "end": end, "total": qs.count()})


def activity_request(point, request_url=""):
    body = (f"Dear {point.name},\n\nPlease send us the clean-air activities of your office since the last report: "
            "title, date, location, type, partners, participants, outputs, photographs and links."
            + (f"\n\nSubmit them here: {request_url}" if request_url else ""))
    EmailMessage("Request: clean-air activities for the next report", body, to=[point.email]).send()


@require(can_edit)
@require_POST
def request_activities(request):
    points = list(m.FocalPoint.objects.filter(active=True))
    for point in points:
        activity_request(point, request.build_absolute_uri("/portal/") if not request.get_host().startswith(
            ("localhost", "127.")) else "")
        if email_configured():
            point.last_requested = timezone.localdate()
            point.save(update_fields=["last_requested"])
    audit(request.user, "request", entity="focalpoint", detail=", ".join(p.email for p in points))
    if not points:
        messages.error(request, "Add focal points first.")
    elif email_configured():
        messages.success(request, f"Request sent to {len(points)} focal point(s).")
    else:
        messages.error(request, NOT_SENT)
    return redirect("list", "focalpoint")


# ---- member summary, score and pipeline ---------------------------------------------

def member_summary(member):
    now = timezone.now()
    today = timezone.localdate()
    rows = m.Attendance.objects.filter(contact__member=member, meeting__start__lte=now).select_related("meeting")
    invited = {a.meeting_id for a in rows if a.invited}
    attended = {a.meeting_id: a.meeting for a in rows if a.attended}
    events = [(timezone.localtime(x.start).date(), "Meeting attended", x.title, x) for x in attended.values()]
    events += [(c.date, "Contribution", str(c.description)[:100], c) for c in member.contributions.all()]
    events += [(e.date, "Correspondence", e.subject, e) for e in member.engagements.all()]
    events += [(c.date, "Case study", c.title, c) for c in member.case_studies.all()]
    events += [(c.date, "Media coverage", c.headline, c) for c in member.media.all()]
    events += [(c.date, "CII activity", c.title, c) for c in member.activities.filter(approval="approved")]
    events.sort(key=lambda e: e[0], reverse=True)
    rules = dict(m.ScoreRule.objects.values_list("kind", "value"))
    year = today - timedelta(days=365)
    score = (rules.get("attended", 0) * sum(timezone.localtime(x.start).date() >= year for x in attended.values())
             + rules.get("contribution", 0) * member.contributions.filter(date__gte=year).count()
             + rules.get("commitment", 0) * member.commitments.filter(status="achieved").count()
             + rules.get("action", 0) * member.actions.filter(status="done", updated_at__date__gte=year).count()
             + rules.get("engagement", 0) * member.engagements.filter(date__gte=year).count())
    last = next((e[0] for e in events if e[0] <= today), None)
    limit = rules.get("inactive_days", 0)
    return {"last_contact": last, "events": events[:40], "score": score,
            "rate": round(100 * len(invited & set(attended)) / len(invited)) if invited else None,
            "open_actions": member.actions.exclude(status__in=m.ActionItem.CLOSED).count(),
            "inactive": bool(limit) and (last is None or (today - last).days > limit)}


@require(has_role)
def engagement_view(request):
    rows = [{"member": x, **member_summary(x)} for x in m.Member.objects.select_related("status")]
    rows.sort(key=lambda r: -r["score"])
    if request.GET.get("format"):
        return table_response("engagement", ["Member", "Status", "Score", "Participation %", "Last contact",
                                             "Open actions", "Inactive"], [
            [r["member"].name, r["member"].status or "", r["score"], "" if r["rate"] is None else r["rate"],
             r["last_contact"] or "", r["open_actions"], "Yes" if r["inactive"] else "No"] for r in rows],
            request.GET["format"])
    stages = [(s, [r["member"] for r in rows if r["member"].status_id == s.pk])
              for s in m.Lookup.objects.filter(category="membership_status")]
    return render(request, "core/engagement.html", {"rows": rows, "stages": stages})


# ---- meeting helpers -----------------------------------------------------------------

def extract_from_minutes(text):
    """Rule-based: 'Decision:' / 'Action:' lines, or bullets under those headings. A person confirms."""
    decisions, actions, section = [], [], None
    for raw in text.splitlines():
        line = raw.strip()
        marker = re.match(r"^(?:[-*•]\s*)?(decision|action)\s*:\s*(.+)$", line, re.I)
        if marker:
            (decisions if marker.group(1).lower() == "decision" else actions).append(marker.group(2).strip())
        elif re.match(r"^decisions\b.*:\s*$", line, re.I):
            section = decisions
        elif re.match(r"^action(s| items)?\b.*:\s*$", line, re.I):
            section = actions
        elif section is not None and re.match(r"^([-*•]|\d+[.)])\s+", line):
            section.append(re.sub(r"^([-*•]|\d+[.)])\s+", "", line))
        elif line:
            section = None
    parsed = []
    for item in actions:
        parts = [p.strip() for p in item.split(" / ")]
        due = None
        if len(parts) >= 3:
            for pattern in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y"):
                try:
                    due = timezone.datetime.strptime(parts[2], pattern).date()
                    break
                except ValueError:
                    pass
        parsed.append({"text": parts[0], "owner": parts[1] if len(parts) > 1 else "", "due": due})
    return decisions, parsed


@require(can_edit)
def extract(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    decisions, actions = extract_from_minutes(meeting.minutes)
    have_d = {d.text for d in meeting.decisions.all()}
    have_a = {a.description for a in meeting.actions.all()}
    decisions = [d for d in decisions if d not in have_d]
    actions = [a for a in actions if a["text"] not in have_a]
    if request.method == "POST":
        count = 0
        with transaction.atomic():
            for i, text in enumerate(decisions):
                if request.POST.get(f"d{i}") == text:
                    audit(request.user, "create", m.Decision.objects.create(
                        meeting=meeting, text=text, created_by=request.user))
                    count += 1
            for i, action in enumerate(actions):
                if request.POST.get(f"a{i}") != action["text"]:
                    continue
                name = action["owner"].split("(")[0].strip()
                user = contact = None
                if name and not name.startswith("["):
                    from django.contrib.auth import get_user_model
                    user = get_user_model().objects.filter(username__iexact=name).first()
                    matches = list(m.Contact.objects.filter(name__iexact=name)[:2])
                    contact = matches[0] if not user and len(matches) == 1 else None
                audit(request.user, "create", m.ActionItem.objects.create(
                    meeting=meeting, description=action["text"], due_date=action["due"], owner=user,
                    owner_contact=contact, member=contact.member if contact else None, created_by=request.user))
                count += 1
        messages.success(request, f"{count} item(s) added. Check owners and due dates.")
        return back(request, meeting)
    return render(request, "core/extract.html", {"meeting": meeting, "decisions": decisions, "actions": actions})


@require(can_edit)
@require_POST
def make_checklist(request, pk):
    meeting = get_object_or_404(m.Meeting, pk=pk)
    templates = [t for t in m.ChecklistTemplate.objects.all() if t.meeting_type_id in (None, meeting.meeting_type_id)]
    specific = [t for t in templates if t.meeting_type_id] or templates
    existing = {c.item for c in meeting.checklist.all()}
    added = 0
    for template in specific:
        for item in template.items.splitlines():
            if item.strip() and item.strip() not in existing:
                m.ChecklistItem.objects.create(meeting=meeting, item=item.strip()[:250], created_by=request.user)
                existing.add(item.strip())
                added += 1
    audit(request.user, "edit", meeting, detail=f"{added} checklist item(s) added")
    messages.success(request, f"{added} checklist item(s) added.")
    return back(request, meeting)


@require(can_edit)
@require_POST
def draft_content(request, pk, kind):
    """First drafts from recorded facts only; gaps are shown as placeholders. Not AI."""
    meeting = get_object_or_404(m.Meeting, pk=pk)
    if kind not in ("social", "invitation", "press"):
        raise Http404
    when = f"{timezone.localtime(meeting.start):%d %B %Y}"
    venue = meeting.venue or "[venue]"
    agenda = meeting.agenda or "[agenda]"
    outcome = "; ".join(d.text for d in meeting.decisions.all()) or "[key outcomes]"
    text = {
        "social": f"{meeting.title}, {when}, {venue}.\n[one line on why this matters for clean air]\n{outcome}",
        "invitation": f"The India CEO Forum for Clean Air invites you to {meeting.title} on {when} at {venue}.\n\n"
                      f"Agenda:\n{agenda}\n\nPlease confirm your participation by [date].",
        "press": f"PRESS NOTE\n[place], {when}\n\nThe India CEO Forum for Clean Air, convened by CII, held "
                 f"{meeting.title} at {venue}.\n\nAgenda:\n{agenda}\n\nOutcomes: {outcome}\n\n[quote and "
                 "attribution]\n[media contact]",
    }[kind]
    item = m.ContentItem.objects.create(title=f"{dict(m.ContentItem.KINDS)[kind]}: {meeting.title}"[:250], kind=kind,
                                        copy=text, meeting=meeting, created_by=request.user)
    audit(request.user, "create", item, detail="Drafted from the meeting record")
    return back(request, item)


# ---- retention --------------------------------------------------------------------

def due_for_archive():
    today = timezone.localdate()
    out = []
    for rule in m.RetentionRule.objects.select_related("document_type"):
        cutoff = today - timedelta(days=365 * rule.keep_years)
        out += [(rule, d) for d in m.Document.objects.filter(document_type=rule.document_type, date__lt=cutoff,
                                                             archived=False)]
    return out


@require(is_admin)
def retention(request):
    due = due_for_archive()
    if request.method == "POST":
        chosen = set(request.POST.getlist("archive"))
        for _, doc in due:
            if str(doc.pk) in chosen:
                m.Document.objects.filter(pk=doc.pk).update(archived=True)
                audit(request.user, "archive", doc)
        messages.success(request, "Selected files archived. Nothing is deleted.")
        return redirect("retention")
    fmt = request.GET.get("format")
    if fmt in ("xlsx", "csv"):
        audit(request.user, "export", entity="retention", detail=f"{len(due)} rows as {fmt}")
        return table_response("due-for-archive", ["File", "Date", "Rule"],
                              [[doc.title, doc.date, str(rule)] for rule, doc in due], fmt)
    return render(request, "core/retention.html", {"due": due})


@require(can_edit)
@require_POST
def portal_decision(request, pk, decision):
    update = get_object_or_404(m.PortalUpdate, pk=pk, status="pending")
    if decision not in ("accept", "reject"):
        raise Http404
    with transaction.atomic():
        if decision == "accept":
            target = update.commitment or update.action
            valid = dict(type(target).STATUS)
            if update.proposed_status in valid:
                target.status = update.proposed_status
                target.save()
                audit(request.user, "edit", target, detail=f"Member update accepted: status "
                                                           f"→ {valid[update.proposed_status]}")
            if update.evidence and update.commitment:
                m.Document.objects.filter(pk=update.evidence_id).update(commitment=update.commitment)
        update.status = "accepted" if decision == "accept" else "rejected"
        update.save(update_fields=["status", "updated_at"])
        audit(request.user, decision, update)
    messages.success(request, update.get_status_display())
    return back(request, update)
