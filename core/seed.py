"""Starting values for the Phase 2 and 3 modules. Every item can be edited afterwards."""

LISTS = {
    "vertical": ["CII regional office", "CII sector council", "CII centre of excellence", "Other CII vertical"],
    "region": ["North", "South", "East", "West", "North-East"],
    "activity_type": ["Workshop", "Training", "Consultation", "Campaign", "Pilot", "Publication", "Site visit"],
    "platform": ["LinkedIn", "X", "YouTube", "Instagram", "Website", "Email"],
}
COMMON = "# {title}\nPeriod: {period}\n\n"
TEMPLATES = [
    ("Secretariat digest", "secretariat", ["Upcoming deadlines=deadlines", "Overdue actions=overdue_actions",
                                           "Pending approvals=approvals", "New submissions=submissions"]),
    ("Monthly update", "leadership", ["Activities=cross_vertical", "Meetings=meetings", "Deliverable status=deliverables",
                                      "Issues=issues", "Plan for next month=next_period"]),
    ("Quarterly progress report", "leadership", ["Progress against workplan=deliverables",
                                                 "Indicators=indicators", "Key outcomes=results", "Risks=risks"]),
    ("Funding-partner report", "funder", ["Results against the framework=indicators",
                                          "Evidence and attribution=results", "Government engagement=engagements",
                                          "Case studies=case_studies"]),
    ("Minutes and action summary", "participants", ["Decisions=decisions", "Actions=meeting_actions"]),
    ("Pre-meeting brief", "leadership", ["Agenda=agenda", "Status since last meeting=deliverables",
                                         "Action status=actions"]),
    ("Member engagement report", "leadership", ["Participation=participation", "Commitments=commitments",
                                                "Open actions=actions"]),
    ("Cross-vertical consolidated report", "leadership", ["Summary=cross_summary", "Activities=cross_vertical"]),
    ("Consolidated activity report", "leadership", ["Forum meetings=meetings", "Member participation=participation",
                                                    "Member contributions=contributions",
                                                    "CII activity summary=cross_summary", "CII activities=cross_vertical"]),
    ("Event report", "members", ["Summary=agenda", "Participants=participants", "Outcomes=decisions",
                                 "Photographs=photos", "Media coverage=media"]),
    ("Member newsletter", "members", ["Highlights=meetings", "Upcoming events=upcoming", "New knowledge products=knowledge"]),
    ("Annual and impact report", "members", ["Year in review=meetings", "Impact=indicators",
                                             "Case studies=case_studies", "Photographs=photos"]),
]
PUBLIC = ("Annual and impact report (public)", "public", TEMPLATES[-1][2])
TEMPLATES.append(PUBLIC)
RULES = {"secretariat": {}, "leadership": {}, "members": {"shareable_files_only": True}, "participants": {},
         "funder": {"anonymise_companies": True, "anonymise_partners": True, "anonymise_people": True,
                    "shareable_files_only": True},
         "public": {"anonymise_people": True, "shareable_files_only": True}}
SCORES = {"attended": 10, "contribution": 5, "commitment": 20, "action": 3, "engagement": 2, "inactive_days": 180}
GOVERNMENT = ["Commission", "Central board", "Ministry", "State pollution control board", "Urban local body"]
CHECKLIST = "Venue booked\nInvitations sent\nSpeakers confirmed\nCollateral ready\nAudio-visual tested\nHospitality arranged"
PORTAL_GROUPS = ["CII contributor", "Forum member"]


def body_for(sections):
    return COMMON + "\n\n".join("## {}\n[{}]".format(*s.split("=")) for s in sections)


def seed(get_model, group_model):
    lookup = get_model("core", "Lookup")
    for category, names in LISTS.items():
        if not lookup.objects.filter(category=category).exists():
            for order, name in enumerate(names):
                lookup.objects.create(category=category, name=name, order=order)
    template = get_model("core", "ReportTemplate")
    if not template.objects.exists():
        for name, audience, sections in TEMPLATES:
            template.objects.create(name=name, audience=audience, body=body_for(sections))
    rule = get_model("core", "AudienceRule")
    government = list(lookup.objects.filter(category="stakeholder_type", name__in=GOVERNMENT))
    for audience, flags in RULES.items():
        obj, created = rule.objects.get_or_create(audience=audience, defaults=flags)
        if government and not obj.government_types.exists():
            obj.government_types.set(government)
    score = get_model("core", "ScoreRule")
    for kind, value in SCORES.items():
        score.objects.get_or_create(kind=kind, defaults={"value": value})
    checklist = get_model("core", "ChecklistTemplate")
    if not checklist.objects.exists():
        checklist.objects.create(name="Standard event", items=CHECKLIST)
    for name in PORTAL_GROUPS:
        group_model.objects.get_or_create(name=name)
