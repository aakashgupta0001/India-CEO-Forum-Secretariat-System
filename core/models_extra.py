"""Phase 2 and 3 records: communications, policy, results, CII activities, reports, portal."""
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .models import (Approvable, Commitment, Contribution, Deliverable, Meeting, Member, Record, Stakeholder, User, Workstream,
                     lookup)


class OpenIssue(Record):
    STATUS = [("open", "Open"), ("closed", "Closed")]
    WAITING = [("verification", "Verification"), ("data", "Data"), ("decision", "Decision"), ("other", "Other")]
    deliverable = models.ForeignKey(Deliverable, on_delete=models.CASCADE, related_name="issues")
    description = models.TextField()
    waiting_for = models.CharField(max_length=12, choices=WAITING, default="decision")
    owner = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=6, choices=STATUS, default="open")

    class Meta:
        ordering = ["status", "pk"]
        verbose_name = "open issue"

    def __str__(self):
        return self.description[:80]


class ContentItem(Approvable):
    """Content calendar and log of published posts (CM-02, CM-03)."""
    KINDS = [("social", "Social media post"), ("newsletter", "Newsletter"), ("announcement", "Announcement"),
             ("invitation", "Invitation"), ("press", "Press note")]
    title = models.CharField(max_length=250)
    kind = models.CharField("type", max_length=12, choices=KINDS, default="social")
    platform = lookup("platform")
    planned_date = models.DateField(null=True, blank=True)
    copy = models.TextField("text", blank=True)
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="content")
    published_on = models.DateField(null=True, blank=True)
    link = models.URLField(blank=True)
    impressions = models.PositiveIntegerField(null=True, blank=True)
    engagement = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-planned_date", "-pk"]
        verbose_name = "content item"

    def __str__(self):
        return self.title


class MediaCoverage(Record):
    MENTION = [("feature", "Feature"), ("news", "News report"), ("quote", "Quote"), ("mention", "Passing mention"),
               ("opinion", "Opinion piece")]
    publication = models.CharField(max_length=200)
    headline = models.CharField(max_length=300)
    date = models.DateField(default=timezone.localdate)
    link = models.URLField(blank=True)
    mention_type = models.CharField("type of mention", max_length=10, choices=MENTION, default="news")
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="media")
    members = models.ManyToManyField(Member, blank=True, related_name="media")

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "media coverage item"

    def __str__(self):
        return f"{self.publication}: {self.headline[:60]}"


class Recommendation(Record):
    """Forum recommendations by policy topic, linked to engagements (SG-03)."""
    STATUS = [("proposed", "Proposed"), ("submitted", "Submitted"), ("acknowledged", "Acknowledged"),
              ("adopted", "Adopted"), ("not_adopted", "Not adopted")]
    policy_topic = models.CharField(max_length=200)
    recommendation = models.TextField()
    status = models.CharField(max_length=12, choices=STATUS, default="proposed")
    stakeholder = models.ForeignKey(Stakeholder, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="recommendations", verbose_name="addressed to")
    engagements = models.ManyToManyField("core.Engagement", blank=True, related_name="recommendations")

    class Meta:
        ordering = ["policy_topic", "pk"]
        verbose_name = "policy recommendation"

    def __str__(self):
        return f"{self.policy_topic}: {self.recommendation[:60]}"


class CiiActivity(Approvable):
    """Clean-air activity of other CII verticals and offices (CV-01 to CV-03)."""
    title = models.CharField(max_length=250)
    date = models.DateField()
    vertical = lookup("vertical", verbose_name="vertical, council or office", blank=False)
    region = lookup("region")
    location = models.CharField(max_length=200)
    activity_type = lookup("activity_type", verbose_name="type")
    sector = lookup("sector")
    theme = models.ForeignKey(Workstream, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    partners = models.TextField(blank=True, help_text="One partner per line.")
    participants = models.PositiveIntegerField("number of participants", null=True, blank=True)
    outputs = models.TextField(blank=True)
    links = models.TextField(blank=True)
    members = models.ManyToManyField(Member, blank=True, related_name="activities",
                                     verbose_name="member companies involved")
    review_note = models.TextField("reason returned", blank=True, editable=False)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "CII activity"
        verbose_name_plural = "CII activities"

    def __str__(self):
        return self.title


class FocalPoint(Record):
    name = models.CharField(max_length=200)
    email = models.EmailField()
    vertical = lookup("vertical", verbose_name="vertical, council or office")
    active = models.BooleanField(default=True)
    last_requested = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["name"]
        verbose_name = "focal point"

    def __str__(self):
        return self.name


class Indicator(Record):
    LEVEL = [("output", "Output"), ("outcome", "Outcome")]
    FREQUENCY = [("monthly", "Monthly"), ("quarterly", "Quarterly"), ("halfyearly", "Half-yearly"),
                 ("annual", "Annual")]
    name = models.CharField(max_length=250)
    level = models.CharField(max_length=8, choices=LEVEL, default="output")
    definition = models.TextField(blank=True)
    unit = models.CharField(max_length=60, blank=True)
    baseline = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    target = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    frequency = models.CharField("reporting frequency", max_length=10, choices=FREQUENCY, default="quarterly")
    means_of_verification = models.TextField(blank=True)
    workstream = models.ForeignKey(Workstream, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["level", "name"]

    def __str__(self):
        return self.name

    def actual(self, start=None, end=None):
        """Counted from linked records; CII activities count only once approved."""
        qs = self.results.exclude(activity__isnull=False, activity__approval__in=["draft", "submitted"])
        if start:
            qs = qs.filter(date__gte=start)
        if end:
            qs = qs.filter(date__lte=end)
        return qs.aggregate(total=models.Sum("quantity"))["total"] or 0

    @property
    def progress(self):
        return min(int(self.actual() * 100 / self.target), 100) if self.target else 0


class Result(Record):
    """Links one record to one indicator, so nothing is typed twice (IM-02 to IM-04)."""
    ATTRIBUTION = [("direct", "Direct"), ("contributory", "Contributory"), ("enabling", "Enabling")]
    indicator = models.ForeignKey(Indicator, on_delete=models.CASCADE, related_name="results")
    date = models.DateField(default=timezone.localdate)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    attribution = models.CharField(max_length=12, choices=ATTRIBUTION, default="contributory")
    description = models.TextField(blank=True, help_text="Leave blank to use the linked record's title.")
    deliverable = models.ForeignKey(Deliverable, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="results")
    contribution = models.ForeignKey(Contribution, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="results")
    commitment = models.ForeignKey(Commitment, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="results")
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="results")
    activity = models.ForeignKey(CiiActivity, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="results", verbose_name="CII activity")
    evidence_link = models.URLField(blank=True)

    class Meta:
        ordering = ["-date", "-pk"]

    def source(self):
        return self.deliverable or self.contribution or self.commitment or self.meeting or self.activity

    def __str__(self):
        return (self.description or str(self.source() or self.indicator))[:80]


class CaseStudy(Approvable):
    title = models.CharField(max_length=250)
    narrative = models.TextField()
    date = models.DateField(default=timezone.localdate)
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="case_studies")
    indicator = models.ForeignKey(Indicator, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="case_studies")

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "case study"
        verbose_name_plural = "case studies"

    def __str__(self):
        return self.title


AUDIENCES = [("secretariat", "Secretariat"), ("leadership", "CII and Forum leadership"), ("members", "Forum members"),
             ("participants", "Meeting participants"), ("funder", "Funding partners"), ("public", "Public")]


class AudienceRule(Record):
    """Naming rules set once and applied to every report for that audience (RP-03)."""
    audience = models.CharField(max_length=12, choices=AUDIENCES, unique=True)
    anonymise_companies = models.BooleanField("hide company names", default=False)
    anonymise_people = models.BooleanField("hide people's names", default=False)
    anonymise_partners = models.BooleanField("hide non-government partners", default=False)
    government_types = models.ManyToManyField("core.Lookup", blank=True, related_name="+",
                                              limit_choices_to={"category": "stakeholder_type"},
                                              verbose_name="stakeholder types that count as government")
    also_hide = models.TextField("other names to hide", blank=True, help_text="One per line.")
    shareable_files_only = models.BooleanField("mention only files marked shareable", default=False)

    class Meta:
        ordering = ["audience"]
        verbose_name = "audience naming rule"

    def __str__(self):
        return self.get_audience_display()


class ReportTemplate(Record):
    name = models.CharField(max_length=200, unique=True)
    audience = models.CharField(max_length=12, choices=AUDIENCES, default="leadership")
    body = models.TextField("layout", help_text="Lines in [square brackets] are filled from records. "
                                                "'# ' and '## ' make headings. Other text is kept as written.")
    word_file = models.FileField("Word template (.docx) for CII format", upload_to="templates/", blank=True)
    pptx_file = models.FileField("PowerPoint template (.pptx)", upload_to="templates/", blank=True)
    xlsx_file = models.FileField("Excel template (.xlsx)", upload_to="templates/", blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "report template"

    def __str__(self):
        return self.name

    def clean(self):
        for field, suffix in (("word_file", ".docx"), ("pptx_file", ".pptx"), ("xlsx_file", ".xlsx")):
            upload = getattr(self, field)
            if upload and not upload.name.lower().endswith(suffix):
                raise ValidationError({field: f"Upload a {suffix} file."})


class Report(Approvable):
    title = models.CharField(max_length=250)
    template = models.ForeignKey(ReportTemplate, on_delete=models.PROTECT, related_name="reports")
    period_start = models.DateField()
    period_end = models.DateField()
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports",
                                help_text="For minutes summaries, pre-meeting briefs and event reports.")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports",
                               help_text="For an individual member's version.")
    workstream = models.ForeignKey(Workstream, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sector = lookup("sector")
    city = models.CharField("city / district", max_length=150, blank=True)
    content = models.TextField(blank=True, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        ordering = ["-period_end", "-pk"]

    def __str__(self):
        return self.title

    def clean(self):
        if self.period_start and self.period_end and self.period_end < self.period_start:
            raise ValidationError({"period_end": "The period ends before it starts."})


class ReportIssue(models.Model):
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="issues")
    version = models.PositiveIntegerField()
    issued_at = models.DateTimeField(auto_now_add=True)
    issued_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    recipients = models.TextField()
    content = models.TextField()

    class Meta:
        ordering = ["-issued_at"]


class ScoreRule(Record):
    KINDS = [("attended", "Meeting attended"), ("contribution", "Contribution recorded"),
             ("commitment", "Commitment achieved"), ("action", "Action completed"),
             ("engagement", "Correspondence or engagement"), ("inactive_days", "Inactive after (days)")]
    kind = models.CharField("what counts", max_length=14, choices=KINDS, unique=True)
    value = models.PositiveIntegerField("points (or days)")

    class Meta:
        ordering = ["kind"]
        verbose_name = "engagement score rule"

    def __str__(self):
        return f"{self.get_kind_display()}: {self.value}"


class ChecklistTemplate(Record):
    name = models.CharField(max_length=200)
    meeting_type = lookup("meeting_type", verbose_name="event type", help_text="Blank applies to any event type.")
    items = models.TextField(help_text="One item per line.")

    class Meta:
        ordering = ["name"]
        verbose_name = "checklist template"

    def __str__(self):
        return self.name


class ChecklistItem(Record):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="checklist")
    item = models.CharField(max_length=250)
    owner = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["pk"]
        verbose_name = "checklist item"

    def __str__(self):
        return self.item


class RetentionRule(Record):
    document_type = lookup("document_type", blank=False)
    keep_years = models.PositiveIntegerField("keep for (years)")
    note = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["pk"]
        verbose_name = "retention rule"

    def __str__(self):
        return f"{self.document_type}: {self.keep_years} years"


class PortalAccess(Record):
    """Says what a contributor or member-company login may see."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="portal")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.CASCADE, related_name="portal_users",
                               help_text="For member-company logins.")
    vertical = lookup("vertical", help_text="For CII contributors.")

    class Meta:
        ordering = ["pk"]
        verbose_name = "portal access"
        verbose_name_plural = "portal access"

    def __str__(self):
        return f"{self.user}: {self.member or self.vertical or 'contributor'}"


class PortalUpdate(Record):
    STATUS = [("pending", "Awaiting Secretariat"), ("accepted", "Accepted"), ("rejected", "Not accepted")]
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="portal_updates")
    commitment = models.ForeignKey(Commitment, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    action = models.ForeignKey("core.ActionItem", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    proposed_status = models.CharField(max_length=12, blank=True)
    note = models.TextField()
    evidence = models.ForeignKey("core.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=8, choices=STATUS, default="pending", editable=False)

    class Meta:
        ordering = ["-pk"]
        verbose_name = "member update"

    def __str__(self):
        return f"{self.member}: {self.commitment or self.action}"[:100]


class NewsWatch(Record):
    """An organisation whose air pollution work is followed in the news."""
    TOPICS = '"air pollution" OR "air quality" OR "clean air" OR emissions OR PM2.5 OR dust OR "stubble burning"'
    name = models.CharField("organisation", max_length=200, unique=True)
    other_names = models.CharField(max_length=300, blank=True,
                                   help_text="Other names it appears under in the news, separated by commas.")
    topics = models.CharField("search words", max_length=400, default=TOPICS,
                              help_text="News must mention the organisation and at least one of these.")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="news_watches")
    stakeholder = models.ForeignKey(Stakeholder, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="news_watches")
    active = models.BooleanField("follow the news", default=True)
    last_checked = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["name"]
        verbose_name = "followed organisation"

    def __str__(self):
        return self.name

    def names(self):
        return [self.name] + [n.strip() for n in self.other_names.split(",") if n.strip()]


class NewsItem(Record):
    watch = models.ForeignKey(NewsWatch, on_delete=models.CASCADE, related_name="news", verbose_name="organisation")
    title = models.CharField("headline", max_length=500)
    link = models.URLField(max_length=1000, unique=True)
    source = models.CharField("published by", max_length=200, blank=True)
    published = models.DateTimeField(null=True, blank=True)
    seen = models.BooleanField("read", default=False)

    class Meta:
        ordering = ["-published", "-pk"]
        verbose_name = "news item"

    def __str__(self):
        return self.title[:150]
