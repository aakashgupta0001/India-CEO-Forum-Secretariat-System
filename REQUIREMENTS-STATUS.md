# Status against Requirements Brief v0.1

Updated 4 December 2026. 60 automated tests pass; Word, PowerPoint and Excel exports open in Microsoft Office.
No user acceptance testing has been done and no real data has been migrated.

"Done" means the function exists and was checked by us. It does not mean the Secretariat has accepted it.

## Summary

| Group | Done | Partial | Not built |
|---|---|---|---|
| Phase 1 "Must" (28) | 23 | 5 | 0 |
| Phase 1 "Should" (4) | 3 | 1 | 0 |
| Phase 2 (29) | 23 | 5 | 1 |
| Phase 3 (6) | 6 | 0 | 0 |

## Partial

| ID | What is missing |
|---|---|
| ME-06 Reminders and digest | Code works; no mail server is set up and `schedule.ps1` has not been run, so nothing is sent. |
| DB-02 Notifications | As above. Teams posting is written but untried. |
| DR-03 Full-text search | Not scanned pages, images, recordings or old .doc/.xls/.ppt. |
| DR-05 Confidentiality | Reports respect it. Restricting who can view a file needs network mode (sign-in). |
| DB-04 Audit trail | In no-sign-in mode every entry says `owner`. Settings changes are logged without old values. |
| DR-07 Upload from phone | A phone can connect only in network mode. |
| ME-07 Draft minutes | A draft is laid out from the meeting record. Nothing is made from a recording or transcript. |
| ME-08 Extract actions | Rule-based: only lines marked "Decision:" / "Action:" or bulleted under those headings. |
| CM-05 Draft copy | Fixed wording filled from the meeting record. CII Communications has not reviewed the wording. |
| CV-04 Focal point requests | First request is sent with a button, not on a schedule. Reminder is automatic once email and schedule are on. |
| RP-04 Export in CII formats | Word, PowerPoint and Excel accept templates; Excel loses template pictures. PDF is made with the browser's print. No CII templates have been supplied, so none is tested. |

## Section 4 roles

Reports, content items and outgoing letters have an approval step. For letters it is a record only.

## Not built

**RP-07 AI-assisted drafting**, and the AI parts of section 7: transcription, AI minutes, summaries, tag suggestions.
Hindi transcription (Phase 3 scope) is not built either.

Added at the user's request, outside the numbered items: a chat **Assistant** using a model on the host computer, which
proposes record changes for confirmation and writes free-form drafts, with voice input and spoken replies done on the same computer. It does not meet RP-07: its drafts do not trace each
statement to a source record. Using an outside AI service would need CII's written clearance.

Also added at the user's request: news about followed organisations from Google News, shown on the dashboard. This sends
organisation names to Google.

## Conditions on items marked done

- **CV-01 and MP-01 to MP-03** (submission form, member portal): work only in network mode, from devices that can reach
  this computer. People outside the office network cannot use them without hosting approved by CII IT.
- **RP-03 naming rules**: match recorded names and spellings only. Read each preview. Confirm the rules against the
  grant terms.
- **RP-02 standard reports**: all of Section 6 have a layout, which is our proposal and not an agreed CII format.
  Photographs are embedded (JPEG, PNG, GIF), except in Excel.
- **CM-03**: post metrics are typed in; none are fetched.
- **RP-06 consolidated report**: the city filter matches the text of venues, locations and city fields; the sector filter
  uses attendees and member companies. Untagged records drop out when a filter is set.

## Non-functional requirements (section 8)

| Area | State |
|---|---|
| Roles and two-factor | Built; off in single-user mode, on in network mode |
| CII single sign-on | Not built |
| Encryption in transit | HTTPS in network mode; not tested from a second computer |
| Encryption at rest | Depends on Windows device encryption |
| Data protection (DPDP) | Consent, correction and erasure built; old backups and issued reports keep earlier data. No legal review. |
| Data residency | Data stays on this computer |
| Ownership and exit | Full export built |
| Ease of use | Not tested with non-technical users |
| Self-maintenance | Users, fields, tags, lists and report templates without code. Status values can be added (each counts as a built-in one). |
| Backup and restore | Built and one restore tried; daily schedule not switched on |
| Performance and capacity | Measured with made-up data; see `docs/CAPACITY.md` |
| Documentation | User and administrator manuals in `docs`. No videos. |

## Integrations (section 10)

| System | State |
|---|---|
| Email and calendar | Invitations with calendar file; forwarding intake built, untried on a real mailbox; both need mail settings |
| Cloud storage | Import from a downloaded folder; documents can hold a link |
| Office templates | Word, PowerPoint and Excel |
| Meeting platforms (recordings, attendance) | Attendance from a downloaded CSV, tried on sample layouts only. No recordings or direct connection. |
| Social media metrics | Not built |
| WhatsApp | Not built; draft advice in `docs/WHATSAPP-ADVICE.md` (costs unverified) |

## Developer deliverables and acceptance (sections 11 to 15)

Not done: requirements workshop and confirmed requirements, written solution design, assessment of platform options,
wireframe review, user acceptance testing, data migration (the import tool exists), training and videos, handover,
support terms, quotation. Section 14 criteria have not been timed. All 12 points in section 15 are unconfirmed.

The brief says Phase 1 should be in active use before Phase 2 is built. Phases 2 and 3 were built early at your
request, so expect changes once real use shows which fields and reports matter.
