"""One entry per record type drives lists, forms, detail pages, search and export."""
from dataclasses import dataclass

from . import models as m


@dataclass
class Entity:
    model: type
    columns: list
    search: list
    filters: tuple = ()
    related: tuple = ()  # (entity key, field on that entity pointing back here)

    @property
    def key(self):
        return self.model._meta.model_name

    @property
    def title(self):
        name = str(self.model._meta.verbose_name_plural)
        return name[:1].upper() + name[1:]


_ENTITIES = [
    Entity(m.Member, ["name", "sector", "status", "principal_representative", "date_joined"],
           ["name", "headquarters", "operating_locations", "principal_representative", "notes"],
           ("sector", "status"),
           (("contact", "member"), ("commitment", "member"), ("contribution", "member"), ("actionitem", "member"),
            ("casestudy", "member"), ("portalupdate", "member"), ("newswatch", "member"),
            ("ciiactivity", "members"),
            ("engagement", "member"), ("document", "members"))),
    Entity(m.Contact, ["name", "member", "role", "email", "phone", "is_nodal_officer", "consent"],
           ["name", "role", "email", "phone", "member__name"], ("member", "consent")),
    Entity(m.Meeting, ["title", "meeting_type", "start", "venue", "workstream", "minutes_status"],
           ["title", "venue", "agenda", "minutes"], ("meeting_type", "workstream", "minutes_status"),
           (("decision", "meeting"), ("actionitem", "meeting"), ("document", "meeting"), ("checklistitem", "meeting"),
            ("contentitem", "meeting"), ("mediacoverage", "meeting"))),
    Entity(m.ActionItem, ["description", "owner", "owner_contact", "member", "due_date", "status", "meeting"],
           ["description"], ("status", "owner", "member")),
    Entity(m.Workstream, ["name", "lead", "period_start", "period_end"], ["name"], ("lead",),
           (("deliverable", "workstream"), ("meeting", "workstream"), ("document", "workstream"))),
    Entity(m.Deliverable, ["title", "kind", "parent", "workstream", "owner", "due_date", "status", "percent_complete"],
           ["title", "description", "version"], ("workstream", "owner", "status", "kind"),
           (("deliverable", "parent"), ("openissue", "deliverable"), ("result", "deliverable"), ("reviewlog", "deliverable"), ("actionitem", "deliverable"),
            ("document", "deliverable"))),
    Entity(m.Document, ["title", "document_type", "confidentiality", "date", "version", "is_approved", "meeting"],
           ["title", "caption", "city", "text", "members__name", "tags__name"],
           ("document_type", "confidentiality", "workstream", "meeting", "members", "state", "sector")),
    Entity(m.Stakeholder, ["organisation", "stakeholder_type", "jurisdiction"],
           ["organisation", "jurisdiction", "contacts"], ("stakeholder_type",), (("engagement", "stakeholder"),)),
    Entity(m.Engagement, ["date", "subject", "reference_number", "stakeholder", "engagement_type", "response_status",
                          "approval"],
           ["subject", "reference_number", "outcome", "follow_up", "stakeholder__organisation"],
           ("engagement_type", "stakeholder", "response_status", "approval"), (("document", "engagement"),)),
    Entity(m.KeyDate, ["date", "end_date", "title", "kind"], ["title", "notes"], ("kind",)),
    Entity(m.Commitment, ["member", "description", "target_date", "status"], ["description", "evidence_note"],
           ("member", "status"), (("document", "commitment"), ("result", "commitment"))),
    Entity(m.Contribution, ["member", "date", "contribution_type", "description"], ["description"],
           ("member", "contribution_type", "workstream"), (("result", "contribution"),)),
    Entity(m.Decision, ["meeting", "text"], ["text"], ("meeting",)),
    Entity(m.ReviewLog, ["deliverable", "date", "reviewer", "version", "comments"], ["comments"], ("deliverable",)),
]
_ENTITIES += [
    Entity(m.OpenIssue, ["description", "deliverable", "waiting_for", "owner", "status"], ["description"],
           ("status", "waiting_for", "deliverable")),
    Entity(m.ContentItem, ["title", "kind", "platform", "planned_date", "approval", "published_on", "impressions",
                           "engagement"], ["title", "copy"], ("kind", "platform", "approval"),
           (("document", "content_item"),)),
    Entity(m.MediaCoverage, ["date", "publication", "headline", "mention_type", "link"], ["publication", "headline"],
           ("mention_type",), (("document", "media_coverage"),)),
    Entity(m.Recommendation, ["policy_topic", "recommendation", "stakeholder", "status"],
           ["policy_topic", "recommendation"], ("status", "stakeholder")),
    Entity(m.CiiActivity, ["title", "date", "vertical", "region", "location", "activity_type", "approval"],
           ["title", "location", "partners", "outputs"], ("vertical", "region", "sector", "theme", "approval"),
           (("document", "activity"), ("result", "activity"))),
    Entity(m.FocalPoint, ["name", "email", "vertical", "active", "last_requested"], ["name", "email"], ("vertical",)),
    Entity(m.Indicator, ["name", "level", "unit", "baseline", "target", "frequency"], ["name", "definition"],
           ("level", "workstream"), (("result", "indicator"), ("casestudy", "indicator"))),
    Entity(m.Result, ["description", "indicator", "date", "quantity", "attribution"], ["description"],
           ("indicator", "attribution"), (("document", "result"),)),
    Entity(m.CaseStudy, ["title", "date", "member", "indicator", "approval"], ["title", "narrative"],
           ("approval", "member"), (("document", "case_study"),)),
    Entity(m.Report, ["title", "template", "period_start", "period_end", "approval", "version"], ["title", "content"],
           ("template", "approval")),
    Entity(m.ReportTemplate, ["name", "audience"], ["name"], ("audience",)),
    Entity(m.AudienceRule, ["audience", "anonymise_companies", "anonymise_people", "anonymise_partners",
                            "shareable_files_only"], ["also_hide"]),
    Entity(m.ScoreRule, ["kind", "value"], []),
    Entity(m.ChecklistTemplate, ["name", "meeting_type"], ["name", "items"]),
    Entity(m.ChecklistItem, ["item", "meeting", "owner", "done"], ["item"], ("meeting",)),
    Entity(m.RetentionRule, ["document_type", "keep_years", "note"], ["note"]),
    Entity(m.NewsWatch, ["name", "member", "stakeholder", "active", "last_checked"], ["name", "other_names"],
           ("active",), (("newsitem", "watch"),)),
    Entity(m.NewsItem, ["published", "title", "watch", "source", "seen"], ["title", "source"], ("watch", "seen")),
    Entity(m.PortalUpdate, ["member", "commitment", "action", "proposed_status", "status", "note"], ["note"],
           ("status", "member")),
]
# Settings-like records: only administrators may change them.
ADMIN_ONLY = {"reporttemplate", "audiencerule", "scorerule", "checklisttemplate", "retentionrule"}
ENTITIES = {e.key: e for e in _ENTITIES}
