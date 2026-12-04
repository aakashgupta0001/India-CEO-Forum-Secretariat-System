from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

User = settings.AUTH_USER_MODEL

LOOKUP_CATEGORIES = [
    ("sector", "Sector"), ("membership_status", "Membership status"), ("meeting_type", "Meeting or event type"),
    ("document_type", "Document type"), ("requirement_source", "Requirement source"),
    ("contribution_type", "Contribution type"), ("stakeholder_type", "Stakeholder type"),
    ("engagement_type", "Engagement type"), ("state", "State"), ("tag", "Free tag"),
    ("vertical", "CII vertical or office"), ("region", "Region"), ("activity_type", "CII activity type"),
    ("platform", "Platform"),
]


class Lookup(models.Model):
    """Drop-down values the Secretariat can edit without code changes."""
    category = models.CharField(max_length=40, choices=LOOKUP_CATEGORIES)
    name = models.CharField(max_length=120)
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "order", "name"]
        constraints = [models.UniqueConstraint(fields=["category", "name"], name="uniq_lookup")]
        verbose_name = "list value"

    def __str__(self):
        return self.name


def lookup(category, **kw):
    kw.setdefault("blank", True)
    return models.ForeignKey(Lookup, on_delete=models.PROTECT, null=True, related_name="+",
                             limit_choices_to={"category": category}, **kw)


class CustomField(models.Model):
    """Extra fields added by an administrator; values are kept in Record.extra."""
    KINDS = [("text", "Text"), ("number", "Number"), ("date", "Date"), ("yesno", "Yes / no"), ("choice", "Drop-down")]
    entity = models.CharField(max_length=40)
    label = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=KINDS, default="text")
    choices = models.CharField(max_length=500, blank=True, help_text="Drop-down only: values separated by ;")
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["entity", "label"], name="uniq_custom_field")]

    def __str__(self):
        return f"{self.entity}: {self.label}"


class Record(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(User, null=True, blank=True, editable=False,
                                   on_delete=models.SET_NULL, related_name="+")
    extra = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        abstract = True

    def get_absolute_url(self):
        return reverse("detail", args=[self._meta.model_name, self.pk])


class Approvable(Record):
    """Needs a reviewer's approval. Editing an approval_fields value sends it back to draft (None = any field)."""
    APPROVAL = [("draft", "Draft"), ("submitted", "Awaiting approval"), ("approved", "Approved")]
    approval = models.CharField("approval status", max_length=10, choices=APPROVAL, default="draft", editable=False)
    approved_by = models.ForeignKey(User, null=True, blank=True, editable=False, on_delete=models.SET_NULL,
                                    related_name="+")
    approval_fields = None
    needs_approval = True

    class Meta:
        abstract = True


class StatusValue(models.Model):
    """A status the Secretariat adds. It behaves as one of the built-in ones in colours, counts and reminders."""
    ENTITIES = {"deliverable": "Workplan items", "actionitem": "Actions", "commitment": "Commitments"}
    entity = models.CharField(max_length=20, choices=list(ENTITIES.items()))
    label = models.CharField("name", max_length=60)
    behaves_as = models.CharField("counts as", max_length=14)
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["entity", "order", "label"]
        constraints = [models.UniqueConstraint(fields=["entity", "label"], name="uniq_status_value")]
        verbose_name = "status value"

    def __str__(self):
        return self.label


def status_display(obj):
    if obj.status_extra_id:
        return obj.status_extra.label
    return dict(obj.STATUS).get(obj.status, obj.status)


class CustomStatus(models.Model):
    status_extra = models.ForeignKey(StatusValue, null=True, blank=True, editable=False, on_delete=models.PROTECT,
                                     related_name="+")

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        # anything that moves the record to another built-in status drops the added name
        if self.status_extra_id and self.status_extra.behaves_as != self.status:
            self.status_extra = None
        if kwargs.get("update_fields") and "status" in kwargs["update_fields"]:
            kwargs["update_fields"] = [*kwargs["update_fields"], "status_extra"]
        super().save(*args, **kwargs)


class Member(Record):
    name = models.CharField("company name", max_length=200, unique=True)
    sector = lookup("sector")
    status = lookup("membership_status", verbose_name="membership status")
    headquarters = models.CharField(max_length=200, blank=True)
    operating_locations = models.TextField(blank=True)
    principal_representative = models.CharField("CEO / principal representative", max_length=200, blank=True)
    date_joined = models.DateField("date of joining", null=True, blank=True)
    aliases = models.TextField("also known as", blank=True,
                               help_text="Short names and abbreviations, one per line. Used to hide names in reports.")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Contact(Record):
    CONSENT = [("unknown", "Not recorded"), ("given", "Given"), ("withdrawn", "Withdrawn")]
    name = models.CharField(max_length=200)
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.CASCADE, related_name="contacts")
    role = models.CharField("role / designation", max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    is_nodal_officer = models.BooleanField("nodal officer", default=False)
    consent = models.CharField("communication consent", max_length=10, choices=CONSENT, default="unknown")
    consent_date = models.DateField(null=True, blank=True)
    consent_purpose = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.member})" if self.member_id else self.name


class Workstream(Record):
    name = models.CharField(max_length=200, unique=True)
    lead = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Meeting(Record):
    MINUTES = [("draft", "Draft"), ("submitted", "Awaiting approval"), ("approved", "Approved"),
               ("circulated", "Circulated")]
    title = models.CharField(max_length=250)
    meeting_type = lookup("meeting_type", verbose_name="type")
    workstream = models.ForeignKey(Workstream, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="meetings")
    start = models.DateTimeField("date and time")
    end = models.DateTimeField(null=True, blank=True)
    venue = models.CharField(max_length=250, blank=True)
    online_link = models.URLField(blank=True)
    organisers = models.ManyToManyField(User, blank=True, related_name="+")
    agenda = models.TextField(blank=True)
    ai_excluded = models.BooleanField("closed door: never process with AI", default=False)
    minutes = models.TextField(blank=True, editable=False)
    minutes_status = models.CharField(max_length=12, choices=MINUTES, default="draft", editable=False)
    minutes_version = models.PositiveIntegerField(default=0, editable=False)
    approved_by = models.ForeignKey(User, null=True, blank=True, editable=False,
                                    on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-start"]
        verbose_name = "meeting or event"
        verbose_name_plural = "meetings and events"

    def __str__(self):
        return f"{self.title} ({timezone.localtime(self.start):%d %b %Y})"


class Attendance(models.Model):
    RSVP = [("", "No reply"), ("yes", "Accepted"), ("no", "Declined"), ("maybe", "Tentative")]
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="attendance")
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="attendance")
    guest_name = models.CharField(max_length=200, blank=True)
    invited = models.BooleanField(default=True)
    rsvp = models.CharField(max_length=5, choices=RSVP, blank=True)
    attended = models.BooleanField(default=False)

    class Meta:
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(fields=["meeting", "contact"], name="uniq_attendance")]

    @property
    def name(self):
        return str(self.contact) if self.contact_id else (self.guest_name or "(erased contact)")


class MinutesCirculation(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="circulations")
    version = models.PositiveIntegerField()
    sent_at = models.DateTimeField(auto_now_add=True)
    sent_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    recipients = models.TextField()
    text = models.TextField()

    class Meta:
        ordering = ["-sent_at"]


class Decision(Record):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="decisions")
    text = models.TextField("decision")

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.text[:80]


class Deliverable(CustomStatus, Record):
    get_status_display = status_display
    KINDS = [("activity", "Activity"), ("deliverable", "Deliverable"), ("milestone", "Milestone")]
    STATUS = [("not_started", "Not started"), ("in_progress", "In progress"), ("under_review", "Under review"),
              ("revision", "Revision"), ("completed", "Completed"), ("on_hold", "On hold"), ("delayed", "Delayed")]
    title = models.CharField(max_length=250)
    kind = models.CharField("item type", max_length=12, choices=KINDS, default="deliverable")
    workstream = models.ForeignKey(Workstream, on_delete=models.PROTECT, related_name="deliverables")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children",
                               verbose_name="part of", help_text="The activity or deliverable this item belongs to.")
    description = models.TextField(blank=True)
    source = lookup("requirement_source", verbose_name="source of requirement")
    depends_on = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="needed_by")
    owner = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewer = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=14, choices=STATUS, default="not_started")
    percent_complete = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(100)])
    version = models.CharField(max_length=20, blank=True)
    final_file = models.ForeignKey("Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["due_date", "title"]
        verbose_name = "workplan item"

    def __str__(self):
        return self.title

    def clean(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValidationError({"due_date": "The due date is before the start date."})
        seen, above = {self.pk}, self.parent if self.parent_id else None
        while above:
            if above.pk in seen:
                raise ValidationError({"parent": "An item cannot be part of itself or of its own sub-items."})
            seen.add(above.pk)
            above = above.parent
        if self.parent_id and self.parent.workstream_id != self.workstream_id:
            raise ValidationError({"parent": "Choose an item in the same workstream."})
        if self.pk and self.workstream_id and self.children.exclude(workstream=self.workstream_id).exists():
            raise ValidationError({"workstream": "Move or detach the sub-items first."})

    @property
    def rag(self):
        today = timezone.localdate()
        if self.status == "completed":
            return "green"
        if self.status == "delayed" or (self.due_date and self.due_date < today and self.status != "on_hold"):
            return "red"
        if self.status in ("on_hold", "revision") or (self.due_date and self.due_date <= today + timedelta(days=14)):
            return "amber"
        return "green" if self.due_date else "grey"


    @property
    def knock_on(self):
        """Titles of dependencies (direct or indirect) that put this item at risk."""
        if not self.pk or self.status == "completed":
            return []
        found, seen, queue = [], {self.pk}, list(self.depends_on.all())
        while queue:
            item = queue.pop()
            if item.pk in seen:
                continue
            seen.add(item.pk)
            queue.extend(item.depends_on.all())
            if item.status != "completed":
                overlaps = item.due_date and self.start_date and item.due_date > self.start_date
                if item.rag == "red" or overlaps:
                    found.append(item.title)
        return sorted(found)


class ReviewLog(Record):
    deliverable = models.ForeignKey(Deliverable, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    date = models.DateField(default=timezone.localdate)
    version = models.CharField("version reviewed", max_length=20, blank=True)
    comments = models.TextField()

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "review"

    def __str__(self):
        return f"Review of {self.deliverable} on {self.date}"


class ActionItem(CustomStatus, Record):
    get_status_display = status_display
    STATUS = [("open", "Open"), ("in_progress", "In progress"), ("done", "Done"), ("dropped", "Dropped")]
    CLOSED = ["done", "dropped"]
    description = models.TextField()
    owner = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                              verbose_name="Secretariat owner")
    owner_contact = models.ForeignKey("Contact", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="actions", verbose_name="external owner")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="actions")
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="open")
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="actions")
    deliverable = models.ForeignKey(Deliverable, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="actions")

    class Meta:
        ordering = ["due_date", "pk"]
        verbose_name = "action item"

    def __str__(self):
        return self.description[:80]

    @property
    def overdue(self):
        return bool(self.due_date and self.status not in self.CLOSED and self.due_date < timezone.localdate())

    @property
    def rag(self):
        if self.status in self.CLOSED:
            return "green"
        if self.overdue:
            return "red"
        return "amber" if self.due_date and self.due_date <= timezone.localdate() + timedelta(days=7) else "grey"


class Commitment(CustomStatus, Record):
    get_status_display = status_display
    STATUS = [("proposed", "Proposed"), ("committed", "Committed"), ("in_progress", "In progress"),
              ("achieved", "Achieved"), ("lapsed", "Lapsed")]
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="commitments")
    description = models.TextField()
    target_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="committed")
    evidence_note = models.TextField("evidence (attach files from this page)", blank=True)

    class Meta:
        ordering = ["target_date", "pk"]

    def __str__(self):
        return f"{self.member}: {self.description[:60]}"


class Contribution(Record):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="contributions")
    contribution_type = lookup("contribution_type", verbose_name="type")
    date = models.DateField(default=timezone.localdate)
    description = models.TextField()
    link = models.URLField(blank=True)
    workstream = models.ForeignKey(Workstream, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="contributions")
    city = models.CharField("city / district / cluster", max_length=150, blank=True)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "member contribution"

    def __str__(self):
        return f"{self.member}: {self.description[:60]}"


class Stakeholder(Record):
    organisation = models.CharField(max_length=250, unique=True)
    stakeholder_type = lookup("stakeholder_type", verbose_name="type")
    jurisdiction = models.CharField(max_length=200, blank=True)
    contacts = models.TextField("key contacts", blank=True)

    class Meta:
        ordering = ["organisation"]

    def __str__(self):
        return self.organisation


class Engagement(Approvable):
    approval_fields = ["subject", "reference_number", "stakeholder", "member", "direction", "date", "engagement_type"]

    DIRECTION = [("out", "Outgoing"), ("in", "Incoming"), ("meet", "Meeting / in person")]
    RESPONSE = [("none", "No response needed"), ("awaited", "Awaiting response"), ("received", "Response received"),
                ("to_reply", "We need to reply"), ("closed", "Closed")]
    subject = models.CharField(max_length=300)
    engagement_type = lookup("engagement_type", verbose_name="type")
    direction = models.CharField(max_length=5, choices=DIRECTION, default="out")
    date = models.DateField(default=timezone.localdate)
    reference_number = models.CharField(max_length=100, blank=True)
    stakeholder = models.ForeignKey(Stakeholder, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="engagements")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="engagements")
    response_status = models.CharField(max_length=10, choices=RESPONSE, default="none")
    outcome = models.TextField(blank=True)
    follow_up = models.TextField(blank=True)
    follow_up_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "correspondence or engagement"
        verbose_name_plural = "correspondence and engagements"

    @property
    def needs_approval(self):
        return self.direction == "out"

    def get_approval_display(self):
        return dict(self.APPROVAL)[self.approval] if self.needs_approval else "Not needed"

    def __str__(self):
        return self.subject


def upload_path(instance, filename):
    return f"{timezone.localdate():%Y/%m}/{filename}"


class Document(Record):
    CONFIDENTIALITY = [("internal", "Internal"), ("restricted", "Restricted"), ("shareable", "Shareable")]
    IMAGES = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
    title = models.CharField(max_length=250)
    file = models.FileField(upload_to=upload_path, max_length=400, blank=True)
    external_link = models.URLField("or link to existing cloud storage", max_length=1000, blank=True)
    document_type = lookup("document_type")
    confidentiality = models.CharField(max_length=12, choices=CONFIDENTIALITY, default="internal")
    date = models.DateField("document date", default=timezone.localdate)
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="documents")
    workstream = models.ForeignKey(Workstream, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="documents")
    deliverable = models.ForeignKey(Deliverable, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="documents")
    commitment = models.ForeignKey(Commitment, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="documents")
    engagement = models.ForeignKey(Engagement, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="documents")
    activity = models.ForeignKey("core.CiiActivity", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="documents", verbose_name="CII activity")
    result = models.ForeignKey("core.Result", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="documents")
    media_coverage = models.ForeignKey("core.MediaCoverage", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="documents", verbose_name="clipping of")
    content_item = models.ForeignKey("core.ContentItem", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="documents")
    case_study = models.ForeignKey("core.CaseStudy", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="documents")
    archived = models.BooleanField(default=False, editable=False)
    members = models.ManyToManyField(Member, blank=True, related_name="documents")
    state = lookup("state")
    city = models.CharField("city / district / cluster", max_length=150, blank=True)
    sector = lookup("sector")
    tags = models.ManyToManyField(Lookup, blank=True, related_name="+", limit_choices_to={"category": "tag"})
    caption = models.CharField(max_length=300, blank=True)
    photo_credit = models.CharField(max_length=150, blank=True)
    usage_consent = models.BooleanField("consent and usage rights cleared", default=False)
    ai_excluded = models.BooleanField("never process with AI", default=False)
    series = models.ForeignKey("self", null=True, blank=True, editable=False, on_delete=models.SET_NULL,
                               related_name="+")
    version = models.PositiveIntegerField(default=1, editable=False)
    is_approved = models.BooleanField("latest approved version", default=False, editable=False)
    text = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.title} (v{self.version})"

    def clean(self):
        if not self.file and not self.external_link:
            raise ValidationError("Choose a file or give a link.")

    @property
    def is_image(self):
        return Path(self.file.name).suffix.lower() in self.IMAGES

    def versions(self):
        root = self.series_id or self.pk
        return Document.objects.filter(models.Q(pk=root) | models.Q(series_id=root)).order_by("-version")


class KeyDate(Record):
    KINDS = [("meeting", "Forum meeting"), ("reporting", "Reporting deadline"), ("grant", "Grant milestone"),
             ("window", "Policy or seasonal window"), ("other", "Other")]
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=KINDS, default="other")
    date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["date", "pk"]
        verbose_name = "key date"

    def __str__(self):
        return self.title


class AuditLog(models.Model):
    at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=20)
    entity = models.CharField(max_length=40, blank=True)
    object_id = models.CharField(max_length=20, blank=True)
    label = models.CharField(max_length=300, blank=True)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-at", "-pk"]


class TwoFactor(models.Model):
    """Authenticator-app enrolment. Never included in exports."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="two_factor")
    secret = models.CharField(max_length=64)
    confirmed = models.BooleanField(default=False)
    last_counter = models.BigIntegerField(default=0)
    recovery_codes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "two-factor enrolment"

    def __str__(self):
        return f"Two-factor: {self.user}"


class LoginThrottle(models.Model):
    key = models.CharField(max_length=200, unique=True)
    failures = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


from .models_extra import *  # noqa: E402,F401,F403  (registers the Phase 2 and 3 records)
