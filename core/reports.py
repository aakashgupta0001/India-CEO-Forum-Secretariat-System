"""Fills report layouts from records and applies audience naming rules.

Everything stated comes from a record; where there is none, a visible placeholder is written.
"""
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import models as m

MISSING = "[no records for this section]"
GOV_FALLBACK = ("caqm", "cpcb", "moefcc")
KNOWLEDGE_TYPES = ["Report", "Policy brief", "Toolkit", "Guidance"]


def fmt(day):
    return f"{day:%d %b %Y}" if day else "[date not recorded]"


def one_line(text):
    return " ".join(str(text or "").split()).replace("|", "/")


def table(header, rows):
    if not rows:
        return [MISSING]
    return ["| " + " | ".join(one_line(c) for c in row) + " |" for row in [header] + rows]


def bullets(items):
    return [f"- {one_line(i)}" for i in items] or [MISSING]


def pending_approvals():
    """Everything waiting for someone to approve or accept it. Used by reminders, digest and reports."""
    lines = [f"Minutes: {x}" for x in m.Meeting.objects.filter(minutes_status="submitted")]
    lines += [f"Deliverable under review: {x}" for x in m.Deliverable.objects.filter(status="under_review")]
    lines += [f"Outgoing letter: {x}" for x in m.Engagement.objects.filter(approval="submitted", direction="out")]
    for model in (m.CiiActivity, m.CaseStudy, m.ContentItem, m.Report):
        lines += [f"{model._meta.verbose_name}: {x}" for x in model.objects.filter(approval="submitted")]
    return lines + [f"Member update: {x}" for x in m.PortalUpdate.objects.filter(status="pending")]


def new_submissions(start, end):
    """What contributors and members sent in."""
    period = {"created_at__date__range": (start, end)}
    lines = [f"{fmt(x.date)}: {x.title} ({x.vertical})" for x in m.CiiActivity.objects.filter(**period)]
    return lines + [f"{fmt(timezone.localtime(x.created_at))}: update from {x}"
                    for x in m.PortalUpdate.objects.filter(**period)]


class Source:
    """Records within a report's period and filters. Restricted documents are never used."""

    def __init__(self, report):
        self.r = report
        self.rule = m.AudienceRule.objects.filter(audience=report.template.audience).first()
        self.start, self.end = report.period_start, report.period_end

    def period(self, field):
        return {f"{field}__range": (self.start, self.end)}

    def meetings(self):
        qs = m.Meeting.objects.filter(start__date__range=(self.start, self.end)).order_by("start")
        if self.r.meeting:
            qs = m.Meeting.objects.filter(pk=self.r.meeting_id)
        if self.r.workstream:
            qs = qs.filter(workstream=self.r.workstream)
        if self.r.member:
            qs = qs.filter(attendance__contact__member=self.r.member).distinct()
        if self.r.city:
            qs = qs.filter(venue__icontains=self.r.city)
        if self.r.sector:
            qs = qs.filter(attendance__contact__member__sector=self.r.sector).distinct()
        if self.r.template.audience == "public":
            qs = qs.exclude(ai_excluded=True)  # closed-door meetings
        return qs

    def members(self):
        if self.r.member:
            return m.Member.objects.filter(pk=self.r.member_id)
        qs = m.Member.objects.all()
        return qs.filter(sector=self.r.sector) if self.r.sector else qs

    def work(self):
        """Everything unfinished (including overdue or undated), plus finished items due since the period began."""
        qs = m.Deliverable.objects.filter(~Q(status="completed") | Q(due_date__gte=self.start),
                                          Q(start_date__lte=self.end) | Q(start_date__isnull=True))
        return qs.filter(workstream=self.r.workstream) if self.r.workstream else qs

    def actions(self):
        qs = m.ActionItem.objects.all()
        if self.r.meeting:
            qs = qs.filter(meeting=self.r.meeting)
        if self.r.member:
            qs = qs.filter(member=self.r.member)
        if self.r.workstream:
            qs = qs.filter(Q(meeting__workstream=self.r.workstream) | Q(deliverable__workstream=self.r.workstream))
        return qs

    def activities(self):
        qs = m.CiiActivity.objects.filter(approval="approved", **self.period("date")).order_by("date")
        if self.r.workstream:
            qs = qs.filter(theme=self.r.workstream)
        if self.r.sector:
            qs = qs.filter(sector=self.r.sector)
        if self.r.city:
            qs = qs.filter(location__icontains=self.r.city)
        return qs

    def documents(self):
        qs = m.Document.objects.exclude(confidentiality="restricted").filter(archived=False)
        if self.rule and self.rule.shareable_files_only:
            qs = qs.filter(confidentiality="shareable")
        if self.r.meeting:
            return qs.filter(meeting=self.r.meeting)
        qs = qs.filter(**self.period("date"))
        if self.r.workstream:
            qs = qs.filter(workstream=self.r.workstream)
        if self.r.sector:
            qs = qs.filter(sector=self.r.sector)
        if self.r.city:
            qs = qs.filter(city__icontains=self.r.city)
        return qs

    def results(self):
        qs = m.Result.objects.filter(**self.period("date")).exclude(activity__approval__in=["draft", "submitted"])
        return qs.filter(indicator__workstream=self.r.workstream) if self.r.workstream else qs

    # ---- one method per [block] ----
    def block_meetings(self):
        return table(["Date", "Meeting", "Type", "Attended"], [
            [fmt(timezone.localtime(x.start)), x.title, x.meeting_type or "", x.attendance.filter(attended=True).count()]
            for x in self.meetings()])

    def block_upcoming(self):
        return bullets(f"{fmt(timezone.localtime(x.start))}: {x.title}" for x in
                       m.Meeting.objects.filter(start__date__gt=self.end).order_by("start")[:10])

    def block_agenda(self):
        meeting = self.r.meeting
        if not meeting:
            return ["[choose a meeting for this report]"]
        return [f"{meeting.title}, {fmt(timezone.localtime(meeting.start))}, {meeting.venue or '[venue]'}",
                *(meeting.agenda.splitlines() or ["[agenda not recorded]"])]

    def block_participants(self):
        if not self.r.meeting:
            return ["[choose a meeting for this report]"]
        return bullets(a.name for a in self.r.meeting.attendance.filter(attended=True))

    def block_decisions(self):
        return bullets(d.text for d in m.Decision.objects.filter(meeting__in=self.meetings()))

    def block_meeting_actions(self):
        return self.action_table(self.actions().filter(meeting__in=self.meetings()))

    def action_table(self, qs):
        return table(["Action", "Owner", "Due", "Status"], [
            [a.description, a.owner or a.owner_contact or "[owner]", fmt(a.due_date), a.get_status_display()]
            for a in qs])

    def block_actions(self):
        return self.action_table(self.actions().exclude(status="dropped").filter(
            Q(status__in=["open", "in_progress"]) | Q(due_date__range=(self.start, self.end))))

    def block_overdue_actions(self):
        return self.action_table(self.actions().exclude(status__in=m.ActionItem.CLOSED)
                                 .filter(due_date__lt=timezone.localdate()))

    def work_table(self, qs):
        return table(["Item", "Workstream", "Due", "Status", "% complete"], [
            [d.title, d.workstream, fmt(d.due_date), d.get_status_display(), d.percent_complete] for d in qs])

    def block_deliverables(self):
        return self.work_table(self.work())

    def block_deadlines(self):
        return self.work_table(self.work().exclude(status="completed").filter(
            due_date__range=(self.start, self.end + timedelta(days=14))))

    def block_next_period(self):
        after = self.end + timedelta(days=1)
        until = after + (self.end - self.start)
        return self.work_table(m.Deliverable.objects.exclude(status="completed").filter(due_date__range=(after, until)))

    def block_issues(self):
        return bullets(f"{i.deliverable}: {i.description} (waiting for {i.get_waiting_for_display().lower()})"
                       for i in m.OpenIssue.objects.filter(status="open", deliverable__in=self.work()))

    def block_risks(self):
        lines = [f"{d.title}: late, due {fmt(d.due_date)}" for d in self.work() if d.rag == "red"]
        lines += [f"{d.title}: at risk because of {', '.join(d.knock_on)}" for d in self.work() if d.knock_on]
        return bullets(lines)

    def block_approvals(self):
        return bullets(pending_approvals())

    def block_submissions(self):
        return bullets(new_submissions(self.start, self.end))

    def block_indicators(self):
        return table(["Indicator", "Level", "Baseline", "Target", "In period", "To date"], [
            [i.name, i.get_level_display(), i.baseline, i.target, i.actual(self.start, self.end),
             i.actual(end=self.end)] for i in m.Indicator.objects.all()])

    def block_results(self):
        rows = []
        for x in self.results():
            files = x.documents.exclude(confidentiality="restricted")
            if self.rule and self.rule.shareable_files_only:
                files = files.filter(confidentiality="shareable")
            evidence = [d.title for d in files] + ([x.evidence_link] if x.evidence_link else [])
            rows.append([fmt(x.date), x.indicator, x, x.quantity, x.get_attribution_display(),
                         "; ".join(evidence) or "[evidence missing]"])
        return table(["Date", "Indicator", "Result", "Quantity", "Attribution", "Evidence"], rows)

    def block_case_studies(self):
        lines = []
        for study in m.CaseStudy.objects.filter(approval="approved", **self.period("date")):
            lines += [f"### {study.title}", *study.narrative.splitlines()]
        return lines or [MISSING]

    def block_participation(self):
        members = self.members()
        meetings = self.meetings() if not self.r.member else m.Meeting.objects.filter(
            start__date__range=(self.start, self.end))
        rows = []
        for member in members:
            seen = m.Attendance.objects.filter(contact__member=member, meeting__in=meetings)
            rows.append([member.name, seen.filter(invited=True).values("meeting").distinct().count(),
                         seen.filter(attended=True).values("meeting").distinct().count()])
        return table(["Member", "Meetings invited", "Attended"], rows)

    def block_commitments(self):
        qs = m.Commitment.objects.filter(member__in=self.members())
        return table(["Member", "Commitment", "Target date", "Status"], [
            [c.member, c.description, fmt(c.target_date), c.get_status_display()] for c in qs])

    def block_contributions(self):
        qs = m.Contribution.objects.filter(member__in=self.members(), **self.period("date")).order_by("date")
        if self.r.workstream:
            qs = qs.filter(workstream=self.r.workstream)
        if self.r.city:
            qs = qs.filter(city__icontains=self.r.city)
        return table(["Date", "Member", "Type", "Contribution"], [
            [fmt(c.date), c.member, c.contribution_type or "", c.description] for c in qs])

    def block_cross_vertical(self):
        return table(["Date", "Activity", "Vertical", "Location", "Participants", "Partners", "Outputs"], [
            [fmt(a.date), a.title, a.vertical, a.location, a.participants or "",
             "; ".join(a.partners.splitlines()), a.outputs] for a in self.activities()])

    def block_cross_summary(self):
        counts = {}
        for a in self.activities():
            for kind, value in (("Vertical", a.vertical), ("Region", a.region), ("Sector", a.sector),
                                ("Theme", a.theme)):
                key = (kind, str(value or "Not recorded"))
                counts[key] = counts.get(key, 0) + 1
        return table(["By", "Name", "Activities"], [[k, n, c] for (k, n), c in sorted(counts.items())])

    def block_engagements(self):
        qs = m.Engagement.objects.filter(stakeholder__isnull=False, **self.period("date"))
        return table(["Date", "Stakeholder", "Subject", "Outcome"], [
            [fmt(e.date), e.stakeholder, e.subject, e.outcome or "[outcome not recorded]"] for e in qs])

    def block_media(self):
        qs = m.MediaCoverage.objects.all()
        qs = qs.filter(meeting=self.r.meeting) if self.r.meeting else qs.filter(**self.period("date"))
        return bullets(f"{fmt(x.date)}, {x.publication}: {x.headline} {x.link}" for x in qs)

    def block_knowledge(self):
        return bullets(f"{d.title} ({d.document_type})" for d in
                       self.documents().filter(document_type__name__in=KNOWLEDGE_TYPES)[:50])

    def block_files(self):
        return bullets(f"{d.title} ({d.document_type or 'file'})" for d in self.documents()
                       .exclude(document_type__name__in=["Photograph", "Video", "Recording"])[:50])

    def block_photos(self):
        photos = [d for d in self.documents() if d.is_image and d.usage_consent]
        if self.r.template.audience == "public":
            photos = [d for d in photos if not (d.meeting and d.meeting.ai_excluded)]
        return [f"[photo {d.pk}] " + one_line(d.caption or d.title)
                + (f" (credit: {one_line(d.photo_credit)})" if d.photo_credit else "") for d in photos[:30]] or [MISSING]


def generate(report):
    source = Source(report)
    period = f"{fmt(report.period_start)} to {fmt(report.period_end)}"
    out = []
    for line in report.template.body.splitlines():
        block = re.fullmatch(r"\s*\[(\w+)\]\s*", line)
        if block:
            method = getattr(source, f"block_{block.group(1)}", None)
            out += method() if method else [f"[unknown block: {block.group(1)}]"]
        else:
            out.append(line.replace("{title}", report.title).replace("{period}", period))
    return "\n".join(out)


# ---- naming rules ---------------------------------------------------------------

def variants(name):
    name = " ".join(str(name).split())
    short = re.sub(r"[\s,]+(private limited|pvt\.? ltd\.?|limited|ltd\.?|llp|inc\.?)$", "", name, flags=re.I)
    return {x for x in (name, short) if len(x) > 2}


def replacements(audience):
    rule = m.AudienceRule.objects.filter(audience=audience).first()
    if not rule:
        return {}
    hidden = {}

    def hide(names, label):
        for name in names:
            for text in variants(name):
                hidden.setdefault(text.lower(), label)

    government = set(GOV_FALLBACK)
    for s in m.Stakeholder.objects.filter(stakeholder_type__in=rule.government_types.all()):
        government |= {v.lower() for v in variants(s.organisation)}
    if rule.anonymise_companies:
        for number, member in enumerate(m.Member.objects.order_by("pk"), 1):
            hide([member.name, *member.aliases.splitlines()], f"[member company {number}]")
    if rule.anonymise_people:
        hide(m.Contact.objects.values_list("name", flat=True), "[name withheld]")
        hide(m.Member.objects.values_list("principal_representative", flat=True), "[name withheld]")
    if rule.anonymise_partners:
        hide([s.organisation for s in m.Stakeholder.objects.all() if s.organisation.lower() not in government],
             "[partner]")
        for partners in m.CiiActivity.objects.values_list("partners", flat=True):
            hide([p for p in partners.splitlines() if p.strip().lower() not in government], "[partner]")
    hide(rule.also_hide.splitlines(), "[withheld]")
    return hidden


def anonymise(text, audience):
    hidden = replacements(audience)
    if not hidden:
        return text
    pattern = "|".join(re.escape(k) for k in sorted(hidden, key=len, reverse=True))
    return re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", lambda hit: hidden[hit.group(0).lower()], text, flags=re.I)


def blocks(content):
    out, rows = [], []
    for line in content.splitlines() + [""]:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            rows.append([c.strip() for c in stripped[1:-1].split("|")])
            continue
        if rows:
            out.append(("table", rows))
            rows = []
        if not stripped:
            continue
        photo = re.fullmatch(r"\[photo (\d+)\]\s*(.*)", stripped)
        if photo:
            out.append(("image", {"id": int(photo.group(1)), "caption": photo.group(2)}))
            continue
        for prefix, kind in (("### ", "h2"), ("## ", "h2"), ("# ", "h1"), ("- ", "bullet")):
            if stripped.startswith(prefix):
                out.append((kind, stripped[len(prefix):]))
                break
        else:
            out.append(("p", stripped))
    return out


def resolve_images(parts, audience):
    """Checked each time a report is shown or exported, so a typed-in number cannot pull in a private file."""
    rule = m.AudienceRule.objects.filter(audience=audience).first()
    allowed = m.Document.objects.exclude(confidentiality="restricted").filter(archived=False, usage_consent=True)
    if rule and rule.shareable_files_only:
        allowed = allowed.filter(confidentiality="shareable")
    if audience == "public":
        allowed = allowed.exclude(meeting__ai_excluded=True)
    out = []
    for kind, value in parts:
        if kind == "image":
            doc = allowed.filter(pk=value["id"]).first()
            if not doc or not doc.file or not doc.is_image:
                kind, value = "p", "[photograph withheld: not cleared for this audience]"
            else:
                value = {**value, "path": doc.file.path}
        out.append((kind, value))
    return out
