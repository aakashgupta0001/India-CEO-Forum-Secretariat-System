# User manual

For Secretariat staff and reviewers. Contributors and member companies: see the last two sections.

Open the system (on the host computer, http://127.0.0.1:8000). The menu is on the left; **Search everything** is at the
top. Every list has a search box, filters and Excel / CSV buttons. Every record page has **Edit**, and shows the
records linked to it.

## The rule: enter once

Record a meeting once. Its attendance, decisions, actions and files then appear on the member pages, the action
tracker, the dashboard and the reports. Do not retype them.

## Assistant

**Assistant** in the menu is a chat run by an AI model on the host computer. You can ask it to:

- create a meeting, add a member, contact, action, decision, workplan item or key date, or change an action's status;
- look up records ("what is overdue?");
- write a letter, invitation or note.

Nothing is saved until you press **Confirm** on the card that shows exactly what will be saved. Read the card: the model
can mishear a date or name. It cannot delete or send anything, and cannot edit other fields of existing records (use the
record's own page). Written drafts are not saved or approved by themselves: copy them where they belong and check every
fact. It does not see closed-door meetings or uploaded documents. Press **Clear conversation** to start afresh.

**Voice:** press **Speak**, talk, then press **Stop** (it stops by itself after two minutes). The words appear in the
message box: correct them, especially names, then press **Send**. Tick **Read replies aloud** to hear answers. Voice
works in Edge or Chrome (allow the microphone when asked), and is understood as US English, so speak clearly and spell
unusual names by typing them. Recognition is done by Windows on the host computer; the recording is deleted at once.

## News about organisations

**Communications > Followed organisations > New**: type the organisation's name (and other names it appears under,
such as "UltraTech" for UltraTech Cement). Air pollution news about it is looked up on Google News and shown on the
dashboard: new items open in a pop-up; **Mark as read** stops them popping up again. **Communications > News** lists all
of it; **Check now** there looks straight away.

A news item is kept only when its headline names the organisation and is about pollution, emissions, air, climate,
fuel or similar. When many outlets report one story it is shown once, with "+N more reports". Mistakes happen both ways,
so open the article before using it.

How the timing works (the system runs only while the app is running on this computer):

| What happens | Result |
|---|---|
| You follow a new organisation | The next dashboard visit looks back 30 days. |
| App running, you open the dashboard | Checked if the last check was over 3 hours ago. The check runs in the background; the dashboard shows "New news found" when it finishes. |
| Laptop off or app stopped | Nothing is checked, and nothing is lost: news found earlier stays in the database. |
| You start again after some days | The first dashboard visit looks back over the whole time since the last check, plus one day, up to 30 days. News published while the laptop was off then appears as new. |
| Off for more than 30 days | Only the last 30 days are fetched; older news from the gap is missed. |
| No internet | The check fails quietly and is tried again 3 hours later (or press **Check now**). |

News items are never deleted automatically. Delete them from the News list if you need to.

## Members and contacts

- **Members** > New, then add contacts from the member page. Record consent for each contact.
- Add other spellings or abbreviations of a company under **Also known as**. Reports use them to hide the name.
- The member page shows score, participation rate, last contact, open actions and a timeline.
- **Engagement** (menu) ranks members, marks inactive ones and shows the pipeline by membership status.

## Meetings

1. **Meetings** > New.
2. **Invitations and attendance**: invite, record replies and who attended; print the attendance list. For online
   meetings, **Import from Teams / Zoom / Webex file**: choose the downloaded CSV, check the matches, confirm.
3. **Add checklist**: logistics tasks for this type of event. Edit each item to set an owner or tick it done.
4. **Draft invitation / social post / press note**: a fixed-wording first draft from the meeting record. Fill every
   [bracket], then submit it for approval. This is not AI writing.
5. Upload agenda, slides, photographs and recordings from the meeting page.
6. **Write minutes** > Submit > Approve > Circulate. The version, date and recipients are recorded.
7. **Extract decisions and actions** reads your minutes for lines like these, then asks you to confirm:

```
Decision: Publish the toolkit in March
Action: Share monitoring data / Asha Rao / 20 Jan 2027
```

It also reads bullet points under a heading "Decisions:" or "Actions:". Other sentences are not detected.

## Workplan

- **Workplan** holds activities, deliverables and milestones. Use **Parent** for sub-items.
- **Depends on** records what must finish first. A late item flags the ones waiting on it.
- Add **open issues** and **review comments** from a deliverable's page.
- **Timeline** and **Calendar** show dates, with filters.

## Documents and photographs

- **Documents** > New, or **Upload several**. Tag by meeting, workstream, member, place, sector, type and date.
- A document can be a file, or an **external link** to a file kept in cloud storage.
- Confidentiality: **Restricted** files are never used in reports. Reports for members, funders and the public mention
  only **Shareable** files.
- Photographs appear in reports only when **usage consent** is ticked.
- **Add new version** keeps the history; **Approve** marks the latest approved version.
- Text inside PDF, Word, PowerPoint, Excel and text files is searchable. Scanned pages and recordings are not.

## Correspondence, government and communications

- **Correspondence**: letters and meetings with members and government stakeholders, with outcome and follow-up.
  Outgoing letters: **Submit for approval**, and a reviewer approves before you send. The system does not send the
  letter or stop you sending it. Changing the subject, recipient, date or reference asks for approval again;
  replacing the attached file does not.
- **Recommendations**: each Forum recommendation, who it went to and whether it was acknowledged or adopted.
- **Content and posts**: the content calendar. Submit for approval; after publishing add the date, link,
  impressions and engagement. Upload visuals from the item's page.
- **Media coverage**: publication, date, link and type. Upload the clipping from its page.

## Activities across CII

- **Activities**: submissions from other verticals and offices. **Edit** one to link the member companies involved.
  When returning a submission, type the reason; the contributor sees it.
- To approve one: open it, check it, **Submit for approval** (if it is not already awaiting approval); a reviewer
  approves. Only approved activities appear in reports and totals. Editing an approved record returns it to draft.
- **Consolidated view**: approved activities by vertical, region, sector and theme.
- **Focal points** > **Request activities** emails all active focal points (needs email set up). Those who send nothing
  are reminded after seven days by the scheduled reminders.

## Results and case studies

1. **Indicators**: add each output or outcome indicator with baseline and target.
2. **Results** > Record a result: choose the indicator, link the meeting, deliverable, contribution, commitment or CII
   activity that produced it, set quantity and attribution (direct, contributory, enabling).
3. Upload evidence from the result's page. A result without evidence shows "[evidence missing]" in reports.

Totals and progress are counted from these records. **Case studies** need approval before they appear in reports.

## Reports

1. **Reports** > New: choose a layout, period and, if relevant, a meeting, member, workstream, sector or city. Choose a
   meeting for the minutes summary, pre-meeting brief and event report. For one member's version, choose the member.
2. The draft is filled from records when saved. **Edit text** to add narrative. **Rebuild from records** replaces your
   edits.
3. **Preview and export** applies the audience's naming rules. Read the preview before sending anything: a name that is
   spelled differently from the record is not recognised.
4. **Submit for approval**, then a reviewer approves.
5. Export to **Word**, **PowerPoint** or **Excel**, or **Print / save as PDF**. Unapproved exports say DRAFT.
6. **Record issue** with the recipients (optionally emailing the Word file). The issued text is kept.

Photographs with usage consent appear as lines like `[photo 12] caption`; the preview, Word, PowerPoint and PDF show
the picture. Delete a line to leave one out. Excel has captions only. A photograph not cleared for the audience is
replaced by a notice. Naming rules cannot hide names or logos **inside** a picture, so look at each one.

Workplan sections list every unfinished item, however old, so reports do not hide overdue work. When you filter a
report by city or workstream, a member contribution appears only if those are filled in on it.

"[no records for this section]" means nothing matched. Either add the records or write the section yourself.

## Contributors (other CII verticals and offices)

Sign in, then **Report a clean-air activity**: fill the form, attach photographs and press **Send**. The page lists your
submissions and whether each is approved. Until it is approved you can **Edit or add files**; saving sends it again.
If it was returned, the reason is shown.

## Member companies

Sign in to see your company profile, commitments, actions, participation and shared papers. **Update** beside a
commitment or action sends a new status, a note and evidence. Nothing changes until the Secretariat accepts it.
