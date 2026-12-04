"""One line at the top of every page saying what the page is for."""

# Record types: shown on their list, detail, new, edit and delete pages.
RECORDS = {
    "member": "Member companies of the Forum: sector, membership status, locations and principal representative. "
              "Open a member to see its contacts, meetings, commitments and contributions in one place.",
    "contact": "People at member companies and partners, with their role, contact details and communication consent.",
    "meeting": "Forum meetings, roundtables, workshops and other events. From a meeting you record attendance, "
               "minutes, decisions, actions and files.",
    "actionitem": "Tasks agreed at meetings or set by the Secretariat: who does what, by when, and whether it is done.",
    "workstream": "The Forum's areas of work. Each groups its own workplan items, meetings and files.",
    "deliverable": "The workplan: outputs and milestones, with owner, due date, status and progress. "
                   "Red means delayed or late; amber means on hold or due within 14 days.",
    "document": "Files and links: reports, letters, photographs, minutes and more, with confidentiality and versions.",
    "stakeholder": "Government bodies, regulators and other organisations the Forum works with.",
    "engagement": "Letters, submissions and meetings with government and other stakeholders, and their responses.",
    "keydate": "Important dates to plan around: deadlines, events, holidays and reporting dates.",
    "commitment": "Pledges made by member companies, with target dates and progress.",
    "contribution": "What member companies have contributed: funding, data, expertise, hosting and similar.",
    "decision": "Decisions taken at meetings.",
    "reviewlog": "Reviews of workplan items: who reviewed which version, when, and their comments.",
    "openissue": "Problems holding up workplan items, and who the Secretariat is waiting for.",
    "contentitem": "Planned and published social posts, newsletters, announcements, invitations and press releases, "
                   "with approval before anything goes out.",
    "mediacoverage": "News articles and other coverage that mention the Forum or its members.",
    "recommendation": "Policy recommendations the Forum has made, who they went to, and what happened to them.",
    "ciiactivity": "Clean air activities run by other CII verticals and regional offices, collected for one "
                   "consolidated picture.",
    "focalpoint": "The contact person in each CII vertical or office who reports their activities.",
    "indicator": "The measures used to track the Forum's results, with baseline, target and how often they are "
                 "reported.",
    "result": "Measured results against indicators, with evidence and how far the Forum can claim them.",
    "casestudy": "Short stories of what changed because of the Forum's work, for reports and communications.",
    "report": "Reports built from the records here: choose a template and period, review, approve, then export to "
              "Word, PowerPoint or Excel.",
    "reporttemplate": "Report layouts: which sections each report has and the Word, PowerPoint or Excel files it "
                      "uses.",
    "audiencerule": "Naming rules: which names are hidden or kept when a report is made for each audience.",
    "scorerule": "Points used to score member participation, for example for attending a meeting.",
    "checklisttemplate": "Standard checklists for preparing each type of meeting.",
    "checklistitem": "Checklist tasks for a particular meeting.",
    "retentionrule": "How long each type of file is kept before it is listed for archive.",
    "newswatch": "Organisations whose air pollution work you follow. News about them is looked up on Google News "
                 "every few hours and appears on the dashboard.",
    "newsitem": "News found about the organisations you follow. Headlines link to the original article; check it "
                "before you rely on it or record it as media coverage.",
    "portalupdate": "Changes proposed by member companies through their portal, waiting for the Secretariat to "
                    "accept or turn down.",
}

# Other pages, by the name of their address.
PAGES = {
    "dashboard": "Your starting point: what is overdue, what is due soon, upcoming meetings and items waiting for "
                 "approval.",
    "search": "Search across all records and the text of uploaded files.",
    "timeline": "Workplan items laid out over time, to see what overlaps and what is late.",
    "calendar": "Meetings, workplan due dates and key dates, month by month.",
    "gallery": "Photographs from meetings and events, with captions and whether they are cleared for use.",
    "bulk_upload": "Upload many files at once and link them to a meeting, workstream or member.",
    "attendance": "Who was invited to this meeting, who replied and who came.",
    "attendance_list": "The attendance list for this meeting, ready to print or export.",
    "attendance_import": "Bring attendance in from a spreadsheet or a meeting platform's attendance report.",
    "invite": "Send the invitation for this meeting to the invited contacts.",
    "minutes": "Write the minutes of this meeting, then submit them for approval.",
    "extract": "Turn the decisions and actions written in the minutes into records.",
    "draft_content": "A draft post or announcement filled in from this meeting's record, for you to edit and approve.",
    "new_version": "Upload a new version of this file. The earlier version is kept.",
    "erase_contact": "Remove this person's personal details, for example when they ask to be forgotten.",
    "assistant": "Ask in plain words, typed or spoken: create meetings, add contacts and actions, look things up, "
                 "or get a draft letter. Nothing is saved until you confirm it.",
    "results": "Results gathered against each indicator, compared with targets.",
    "cross": "All clean air activities across CII in one view, by vertical, region and theme.",
    "engagement_view": "Government engagement at a glance: letters sent, responses awaited and outcomes.",
    "retention": "Files whose retention period has passed, to be archived or kept.",
    "request_activities": "Ask the focal points in CII verticals and offices to report their recent activities.",
    "report_content": "Edit the text of this report before it is approved.",
    "report_preview": "How this report will read, before you export it.",
    "report_issue": "Record that this report was sent, to whom and when.",
    "two_factor_setup": "Set up a second sign-in step with an authenticator app on your phone.",
    "two_factor_verify": "Enter the code from your authenticator app to finish signing in.",
    "password_change": "Change your password.",
    "portal": "Your page for the Forum: send updates on your activities and commitments, and download files shared "
              "with you.",
    "portal_activity": "Report an activity to the Forum Secretariat. It is reviewed before it is used.",
    "portal_activity_edit": "Correct an activity you reported. It is reviewed again before it is used.",
    "portal_update": "Propose a change to a commitment or action. The Secretariat accepts it or turns it down.",
}


def context(request):
    match = getattr(request, "resolver_match", None)
    if not match:
        return {}
    key = match.kwargs.get("key")
    text = RECORDS.get(key) if key and match.url_name in ("list", "new", "detail", "edit", "delete") \
        else PAGES.get(match.url_name)
    return {"page_purpose": text} if text else {}
