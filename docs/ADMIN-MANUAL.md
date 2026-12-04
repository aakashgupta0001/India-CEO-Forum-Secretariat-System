# Administrator manual

Installation, network access, sign-in, email basics, import, backup and restore are in [README](../README.md).
This manual covers configuration.

**Settings** (top right) is the account and list administration. The **Setup** group in the left menu holds report
and scoring rules; only administrators can change them.

## Lists, fields and users

- **Settings > List values**: sectors, states, types, tags, verticals, regions, activity types, platforms, membership
  stages. Untick *Active* to retire a value without losing history.
- **Settings > Custom fields**: add a field to any record type.
- **Settings > Status values**: add your own statuses for workplan items, actions and commitments. Each **counts as**
  a built-in one, which decides its colour, reminders, filters and totals. To retire one, untick *Active*. The built-in
  ones stay. The member portal and file import use the built-in ones only.
- **Settings > Users**: add a user, an email address and a group.

## Report layouts (Setup > Report templates)

The layout is plain text. `# ` and `## ` make headings, `{title}` and `{period}` are replaced, and a line holding only a
block name is filled from records:

| Block | Content |
|---|---|
| `[meetings]` `[upcoming]` | Meetings in the period; next meetings |
| `[agenda]` `[participants]` `[decisions]` `[meeting_actions]` | The chosen meeting |
| `[actions]` `[overdue_actions]` | Action tracker |
| `[deliverables]` `[deadlines]` `[next_period]` `[issues]` `[risks]` | Workplan |
| `[approvals]` `[submissions]` | Waiting for approval; new CII submissions |
| `[indicators]` `[results]` `[case_studies]` | Results framework |
| `[participation]` `[commitments]` `[contributions]` | Members |
| `[cross_vertical]` `[cross_summary]` | Approved CII activities |
| `[engagements]` `[media]` `[files]` `[photos]` | Government engagement, coverage, documents, photographs |
| `[knowledge]` | Documents of type Report, Policy brief, Toolkit or Guidance. Renaming those types stops them appearing. |

`[photos]` inserts JPEG, PNG and GIF pictures (not WEBP or HEIC), up to 30. Large originals make large files.

**CII format:** upload a `.docx` as the template's *Word template*. Its styles, header, footer and page setup are kept
and its body is replaced. Use the styles Heading 1, Heading 2 and List Bullet in it.

- *PowerPoint template* (`.pptx`): its design and layouts are used and its sample slides removed. Include a
  *Title and Content* layout.
- *Excel template* (`.xlsx`): the report is written below what is on the first sheet. **Pictures, logos and charts
  in the template are lost**; use text headings, colours and page headers.

Open an export from each new template and check it before relying on it.

**Annual and impact report (public)** is the public version. Public reports leave out closed-door meetings and their
photographs. They do not hide company names unless you set that in the Public naming rule.

## Naming rules (Setup > Naming rules)

One rule per audience: hide companies, people or non-government partners; which stakeholder types count as government;
other names to hide; mention only shareable files. CAQM, CPCB and MoEFCC always count as government.

The rules match names recorded in the system. **Confirm the funder rule against the grant agreement and test it with
real data before sending a report.**

## Scoring, checklists, retention

- **Score rules**: points per attendance, contribution, achieved commitment, completed action and engagement over the
  last year; days without contact before a member is marked inactive.
- **Checklists**: one item per line, optionally per meeting type.
- **Retention rules**: years to keep each document type. **Due for archive** lists older files; archiving hides them
  from the document list and reports. Nothing is deleted.

## Contributor and member logins (network mode only)

The **Portal access** page has been removed, so a new contributor or member login can no longer be linked to its
member company or vertical, and such a login sees nothing. Logins linked before the removal keep working. To give
portal logins again, the page must be put back.

The portal is reachable only from devices that can reach the host computer. Other CII offices and member companies
cannot use it over the internet; that needs hosting approved by CII IT, which is not set up. Do not expose this computer
to the internet.

## Email intake

Forward messages to a mailbox used only for this purpose, then set (as Windows user environment variables)
`FORUM_IMAP_HOST`, `FORUM_IMAP_USER`, `FORUM_IMAP_PASSWORD` and run `.\schedule.ps1` (checks every 30 minutes).
Saved messages can also be imported:

```powershell
.\.venv\Scripts\python.exe manage.py fetch_mail --folder "C:\path\emails"
```

Anything arriving in that mailbox is logged, so restrict who can send to it. Logged files are *Internal*. Not yet tried
against a real mailbox. The mailbox must allow IMAP with a password; many organisation accounts do not.

## Teams notifications

Set `FORUM_TEAMS_WEBHOOK` to a Teams incoming-webhook address. Each scheduled reminder run posts counts only (no names
or titles). Get CII IT approval first. Not tried against a real Teams channel.

## News (internet use)

For each followed organisation, the system sends its names and search words to Google News
(`news.google.com/rss/search`), at most every 3 hours and only while the app runs and someone opens the dashboard or
presses **Check now**. No personal data, record or file is sent. Headlines, links, publisher names and dates come back
and are stored in the database (so also in backups). Articles are not downloaded and the AI assistant does not read
them. Google News search feeds have no published service promise or licence; if CII needs one, replace the source.
Following no organisation means no request is made.

## AI

The **Assistant** page uses [Ollama](https://ollama.com) with the model `qwen3:4b-instruct`, both on the host computer. The
application only calls `127.0.0.1:11434`; no record is sent to an outside service, so nothing is used for training. No
external AI is connected: the brief requires CII's written clearance for that.

- What the model is given: your messages, the last few turns, and, when it looks something up, names, contact details,
  meetings, actions, workplan items and key dates. Never uploaded documents, or meetings marked *closed door*.
- Conversations are kept in the login session in the database (so also in backups) until **Clear conversation** or the
  session ends. Confirmed changes are in the audit log, marked as made through the assistant.
- Install on another computer: install Ollama, then run `ollama pull qwen3:4b-instruct`. Another model can be chosen with the
  `FORUM_AI_MODEL` environment variable. Do not choose a model whose name ends in `cloud`: those run on outside servers.
- Voice: speech is turned into text by the recogniser built into Windows (`System.Speech`, US English) on the host
  computer. The browser sends the recording to this system only; it is written to a temporary file, read and deleted.
  Replies are read aloud only with voices installed on the computer (Windows voices such as Microsoft Heera); online
  browser voices are never used. The browser's own voice typing is not used because it sends audio to Google or
  Microsoft. In network mode, colleagues' recordings travel over HTTPS to the host computer.
- Ollama starts when you sign in to Windows and checks the internet for its own updates. To stop it, quit it from the
  taskbar; the rest of the system works without it.
