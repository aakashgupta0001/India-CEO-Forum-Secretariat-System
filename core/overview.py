"""Dashboard, timeline and calendar."""
import calendar
from datetime import date, timedelta

from django.db.models import Count, Max, Q
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone

from . import models as m
from .permissions import has_role, require, visible
from . import news
from .portal import access_of
from .services import audit, table_response, workbook_response


def dashboard(request):
    if not has_role(request.user):
        if access_of(request.user):
            return redirect("portal")
        raise PermissionDenied
    news.refresh_in_background()
    context = dashboard_data(request.user)
    unread = news.unread()
    context.update(fresh_news=list(unread[:10]), fresh_count=unread.count(),
                   latest_news=m.NewsItem.objects.filter(watch__active=True).select_related("watch")[:6],
                   following=m.NewsWatch.objects.filter(active=True).exists())
    return render(request, "core/dashboard.html", context)


def day(moment):
    return f"{moment:%d %b %Y}" if moment else ""


@require(has_role)
def dashboard_export(request):
    d = dashboard_data(request.user)
    work = ["Title", "Workstream", "Due", "Status"]

    def work_rows(items):
        return [[x.title, x.workstream, day(x.due_date), x.get_status_display()] for x in items]

    def meeting_rows(items):
        return [[x.title, day(timezone.localtime(x.start))] for x in items]

    audit(request.user, "export", entity="dashboard")
    return workbook_response("dashboard", [
        ("Overdue actions", ["Action", "Due"], [[a.description, day(a.due_date)] for a in d["overdue_actions"]]),
        ("Overdue deliverables", work, work_rows(d["overdue_items"])),
        ("Deadlines 30 days", work, work_rows(d["deadlines"])),
        ("Key dates", ["Title", "Date"], [[k.title, day(k.date)] for k in d["key_dates"]]),
        ("Upcoming meetings", ["Meeting", "Date"], meeting_rows(d["meetings"])),
        ("Waiting", ["Waiting for", "Record"],
         [["Minutes approval", x] for x in d["pending_minutes"]] + [["Review", x] for x in d["pending_reviews"]]
         + [[x.get_response_status_display(), x] for x in d["awaiting"]]),
        ("Workstream status", ["Workstream", "Items", "Completed", "Late", "Watch", "OK", "No date"],
         [[r["ws"], r["total"], r["done"], r["red"], r["amber"], r["green"], r["grey"]] for r in d["status_rows"]]),
        ("Member engagement", ["Member", "Invited", "Attended", "Last attended", "Open actions"],
         [[x.name, x.invited, x.attended, day(x.last_attended), x.open_actions] for x in d["members"]]),
        ("Recent meetings", ["Meeting", "Date"], meeting_rows(d["recent_meetings"])),
        ("Recent correspondence", ["Subject", "Date"], [[x.subject, day(x.date)] for x in d["recent_engagements"]]),
        ("Recent files", ["File"], [[x] for x in d["recent_documents"]]),
    ])


def dashboard_data(user):
    today = timezone.localdate()
    now = timezone.now()
    open_actions = m.ActionItem.objects.exclude(status__in=m.ActionItem.CLOSED)
    open_items = m.Deliverable.objects.exclude(status="completed")

    status_rows = []
    for ws in m.Workstream.objects.prefetch_related("deliverables"):
        items = list(ws.deliverables.all())
        if items:
            rags = [d.rag for d in items]
            status_rows.append({"ws": ws, "total": len(items),
                                "done": sum(d.status == "completed" for d in items),
                                "red": rags.count("red"), "amber": rags.count("amber"),
                                "green": rags.count("green"), "grey": rags.count("grey")})

    year_ago = now - timedelta(days=365)
    held = Q(contacts__attendance__meeting__start__gte=year_ago, contacts__attendance__meeting__start__lte=now)
    members = m.Member.objects.annotate(
        attended=Count("contacts__attendance__meeting",
                       filter=held & Q(contacts__attendance__attended=True), distinct=True),
        invited=Count("contacts__attendance__meeting",
                      filter=held & Q(contacts__attendance__invited=True), distinct=True),
        last_attended=Max("contacts__attendance__meeting__start",
                          filter=Q(contacts__attendance__attended=True,
                                   contacts__attendance__meeting__start__lte=now)),
    ).order_by("name")
    action_counts = dict(open_actions.exclude(member=None).values_list("member").annotate(n=Count("pk")).order_by())
    for member in members:
        member.open_actions = action_counts.get(member.pk, 0)

    return {
        "indicators": m.Indicator.objects.all(),
        "recent_activities": m.CiiActivity.objects.filter(approval="approved")[:5],
        "pending_other": [x for model in (m.Engagement, m.CiiActivity, m.CaseStudy, m.ContentItem, m.Report)
                          for x in model.objects.filter(approval="submitted")]
        + list(m.PortalUpdate.objects.filter(status="pending")),
        "other_count": sum(model.objects.filter(approval="submitted").count()
                           for model in (m.Engagement, m.CiiActivity, m.CaseStudy, m.ContentItem, m.Report))
        + m.PortalUpdate.objects.filter(status="pending").count(),
        "knock_on": [(d, d.knock_on) for d in open_items.prefetch_related("depends_on") if d.knock_on],
        "meetings": m.Meeting.objects.filter(start__gte=now - timedelta(hours=12)).order_by("start")[:6],
        "deadlines": open_items.filter(due_date__range=(today, today + timedelta(days=30))).order_by("due_date")[:10],
        "key_dates": m.KeyDate.objects.filter(Q(date__gte=today) | Q(end_date__gte=today))[:6],
        "overdue_actions": open_actions.filter(due_date__lt=today),
        "overdue_items": open_items.filter(due_date__lt=today),
        "pending_minutes": m.Meeting.objects.filter(minutes_status="submitted"),
        "pending_reviews": m.Deliverable.objects.filter(status="under_review"),
        "awaiting": m.Engagement.objects.filter(response_status__in=["awaited", "to_reply"])[:8],
        "status_rows": status_rows,
        "members": members,
        "recent_meetings": m.Meeting.objects.filter(start__lt=now)[:5],
        "recent_engagements": m.Engagement.objects.all()[:5],
        "recent_documents": visible(m.Document.objects.all(), user).order_by("-created_at")[:5],
    }


def parse_date(text, default):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return default


def tree_order(items):
    """Sub-items directly under their parent, with a depth for indenting."""
    ids, children = {i.pk for i in items}, {}
    for item in items:
        children.setdefault(item.parent_id if item.parent_id in ids else None, []).append(item)
    ordered = []

    def walk(parent, depth):
        for item in children.get(parent, []):
            item.depth, item.indent = depth, depth * 16
            ordered.append(item)
            walk(item.pk, depth + 1)

    walk(None, 0)
    return ordered


def work_filter(request):
    qs = m.Deliverable.objects.select_related("workstream", "owner")
    selected = {k: request.GET.get(k, "") for k in ("workstream", "owner")}
    for name, raw in selected.items():
        if raw.isdigit():
            qs = qs.filter(**{name: raw})
    owners = {d.owner.pk: d.owner for d in m.Deliverable.objects.exclude(owner=None).select_related("owner")}
    return qs, {"selected": selected, "workstreams": m.Workstream.objects.all(), "owners": owners.values()}


@require(has_role)
def timeline(request):
    today = timezone.localdate()
    start = parse_date(request.GET.get("from"), today.replace(day=1) - timedelta(days=31))
    start = start.replace(day=1)
    end = parse_date(request.GET.get("to"), start + timedelta(days=270))
    if not start < end <= start + timedelta(days=1100):
        end = start + timedelta(days=270)
    span = (end - start).days + 1
    qs, context = work_filter(request)

    def percent(day):
        return round(100 * (day - start).days / span, 3)

    bars, undated = [], []
    for item in tree_order(list(qs.select_related("parent").order_by("workstream__name", "start_date", "due_date"))):
        first, last = item.start_date or item.due_date, item.due_date or item.start_date
        if not first:
            undated.append(item)
        elif last >= start and first <= end:
            left = percent(max(first, start))
            width = max(percent(min(last, end) + timedelta(days=1)) - left, 0.6)
            bars.append({"item": item, "left": f"{left}", "width": f"{width}"})
    months, cursor = [], start
    while cursor <= end:
        months.append({"label": f"{cursor:%b %y}", "left": f"{percent(cursor)}"})
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    if request.GET.get("format"):
        rows = [[i.title, i.get_kind_display(), i.parent or "", i.workstream, i.owner or "", day(i.start_date),
                 day(i.due_date), i.get_status_display(), i.percent_complete]
                for i in [b["item"] for b in bars] + undated]
        audit(request.user, "export", entity="timeline", detail=f"{start} to {end}")
        return table_response("timeline", ["Title", "Type", "Part of", "Workstream", "Owner", "Start", "Due",
                                           "Status", "% complete"], rows, request.GET["format"])
    context.update(bars=bars, undated=undated, months=months, start=start, end=end,
                   today_left=f"{percent(today)}" if start <= today <= end else None)
    return render(request, "core/timeline.html", context)


@require(has_role)
def month_view(request):
    today = timezone.localdate()
    first = parse_date(f"{request.GET.get('month', '')}-01", today.replace(day=1))
    if not 1900 < first.year < 2200:
        first = today.replace(day=1)
    weeks = calendar.Calendar().monthdatescalendar(first.year, first.month)
    low, high = weeks[0][0], weeks[-1][-1]
    events = {}

    def add(when, text, obj, kind):
        events.setdefault(when, []).append({"text": text, "url": obj.get_absolute_url(), "kind": kind})

    deliverables, context = work_filter(request)
    workstream, owner = context["selected"]["workstream"], context["selected"]["owner"]
    for d in deliverables.filter(due_date__range=(low, high)):
        add(d.due_date, f"Due: {d.title}", d, d.rag)
    actions = m.ActionItem.objects.filter(due_date__range=(low, high)).exclude(status__in=m.ActionItem.CLOSED)
    meetings = m.Meeting.objects.filter(start__date__range=(low, high))
    if workstream.isdigit():
        actions = actions.filter(deliverable__workstream=workstream)
        meetings = meetings.filter(workstream=workstream)
    if owner.isdigit():
        actions = actions.filter(owner=owner)
        meetings = meetings.filter(organisers=owner)
    for a in actions:
        add(a.due_date, f"Action: {a}", a, a.rag)
    for meeting in meetings:
        add(timezone.localtime(meeting.start).date(), meeting.title, meeting, "meeting")
    for k in m.KeyDate.objects.filter(date__lte=high).filter(Q(date__gte=low) | Q(end_date__gte=low)):
        current = max(k.date, low)
        while current <= min(k.end_date or k.date, high):
            add(current, k.title, k, "key")
            current += timedelta(days=1)

    if request.GET.get("format"):  # the chosen month only
        rows = [[day(when), e["text"]] for when in sorted(events) if when.month == first.month for e in events[when]]
        audit(request.user, "export", entity="calendar", detail=f"{first:%Y-%m}")
        return table_response(f"calendar-{first:%Y-%m}", ["Date", "Event"], rows, request.GET["format"])

    context.update(
        first=first, today=today,
        prev=f"{first - timedelta(days=1):%Y-%m}", next=f"{first + timedelta(days=32):%Y-%m}",
        weeks=[[{"day": d, "inside": d.month == first.month, "events": events.get(d, [])} for d in w] for w in weeks])
    return render(request, "core/calendar.html", context)
