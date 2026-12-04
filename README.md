# India CEO Forum Secretariat system

Internal web application that runs on one office computer. Python 3.12, Django, SQLite.
Built against "Requirements Brief v0.1" (4 December 2026).

Manuals: [users](docs/USER-MANUAL.md), [administrators](docs/ADMIN-MANUAL.md). Also: [capacity](docs/CAPACITY.md), [WhatsApp advice](docs/WHATSAPP-ADVICE.md).

## Start

**Setting up on another laptop: follow [SETUP.md](SETUP.md)**, which covers every step from installing Python to moving
your data.

On a laptop that is already set up, double-click **start.cmd** (or run `.\run.ps1`). To install or update, double-click
**setup.cmd** (or run `.\setup.ps1`). To put a backup in place: `.\restore.ps1 <backup.zip>`.

Then open http://127.0.0.1:8000. **There is no sign-in**: this mode is for one person, accepts connections only from
this computer, and gives full access to anyone using it, so lock Windows when you step away. Records are saved
under an account called `owner` (add your email to it under Settings > Users to receive reminders).

## Colleagues on the office network (HTTPS)

```powershell
.\run.ps1 -Lan
```

Colleagues open `https://COMPUTER-NAME:8443` (the exact address is printed). Windows Firewall may ask you to
allow it: allow private networks only.

The first start creates a certificate with OpenSSL (installed with Git for Windows). Browsers will warn until
each device trusts `data\tls\forum-ca.crt`:

- Give colleagues that one file (USB or internal email). Never share `server.key`.
- On Windows: double-click it > Install Certificate > Current User > *Place all certificates in the following
  store* > **Trusted Root Certification Authorities**. Before accepting, check the thumbprint matches the one
  printed by `run.ps1`. Restart the browser. Firefox and phones have their own certificate settings.
- A managed office PC may need CII IT to do this.
- The certificate lasts 825 days. If the computer's name or IP address changes, or it is near expiry, the start-up
  message says so. `.\run.ps1 -Lan -NewCertificate` replaces it, and every device must trust the new file.
- **A certificate from CII IT is better:** save it as `data\tls\server.crt` (full chain) and `data\tls\server.key`
  (PEM, no passphrase), delete `forum-ca.crt`, and set `FORUM_HOSTS` to the name on the certificate.

## Users and roles (network mode only)

Everything from here to *Everyday use* applies only to `.\run.ps1 -Lan`, which requires sign-in. Before the first
network start, create your own account:

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

Settings (top right) > Users > Add. Then open the user, add an email address and one group:

| Group | Can |
|---|---|
| Secretariat administrator | Everything, including delete, approve, export all, configure. Also tick **Staff status** to open Settings. |
| Secretariat team member | Create and edit. No approvals, no restricted documents except their own uploads. |
| Reviewer / approver | View, approve minutes and document versions, see restricted documents. |

A user with no group sees nothing. Administrators can edit user accounts, so give the role only to trusted people.

## Signing in

- **Two-factor is compulsory.** At first sign-in each user adds the setup key to an authenticator app and saves
  8 recovery codes, each usable once. Ask new users to sign in soon: until they do, anyone with their password
  could enrol instead.
- **Lock-out:** 5 wrong passwords or codes pause that username on that computer for 15 minutes.
- **Lost phone:** use a recovery code. Otherwise an administrator deletes the user's entry under
  Settings > Two-factor enrolments. If the only administrator is stuck, run on the host computer:

```powershell
.\.venv\Scripts\python.exe manage.py reset_2fa USERNAME
```

- The host computer's clock must be correct (leave Windows automatic time on).
- Two-factor secrets are left out of **Export all** but are inside backups, so protect backup files.

## Everyday use

- **Meeting:** Meetings > New. Then *Invitations and attendance*, add decisions and actions from the meeting page,
  *Upload files / photos*, *Write minutes* > Submit > Approve > Circulate.
- **Workplan:** add items under a workstream; see them in Timeline and Calendar.
- **Lists, tags, status of membership, extra fields:** Settings > List values / Custom fields. No code needed.
  The workplan status values and the red-amber-green rule are fixed in the code, as set out in WP-03.
- **Red-amber-green:** red = delayed or past due; amber = on hold, in revision or due within 14 days.

## Assistant (local AI)

Needs Ollama running on the host computer with the model `qwen3:4b-instruct` (`ollama pull qwen3:4b-instruct`). Open **Assistant** in the
menu. Changes are made only after you press Confirm. **Speak** gives voice input (Windows speech recognition, offline). Details in [docs/ADMIN-MANUAL.md](docs/ADMIN-MANUAL.md#ai).

## News

Follow organisations under **Communications > Followed organisations**; their air pollution news from Google News pops up
on the dashboard. Needs internet. Timing and limits: [docs/USER-MANUAL.md](docs/USER-MANUAL.md#news-about-organisations).

## Email

Until a mail server is configured, nothing is sent: messages are saved as files in `data\outbox`.
To send, set these Windows environment variables and restart: `FORUM_SMTP_HOST`, `FORUM_SMTP_PORT` (587),
`FORUM_SMTP_USER`, `FORUM_SMTP_PASSWORD`, `FORUM_FROM_EMAIL`.

Automatic reminders, the Monday digest and daily backups need `.\schedule.ps1` to be run once.

## Bringing in existing records

Without `--commit` the command only checks. Column headings are the same as in the Excel export of each list.
Import in this order: member, contact, meeting, deliverable, actionitem.

```powershell
.\.venv\Scripts\python.exe manage.py import_data member "C:\path\members.xlsx" --create-lists
```

```powershell
.\.venv\Scripts\python.exe manage.py import_data files "C:\path\old-folder" --commit
```

## Backup, restore, exit

- Backup: `.\.venv\Scripts\python.exe manage.py backup --to "E:\forum-backups"` (use another disk or drive;
  the default `backups` folder is on the same disk).
- Restore: stop the system, rename `data` to `data-old`, create an empty `data` folder, unzip the backup into it,
  then start with `.\run.ps1`. Everyone signs in again.
- Full export (CSV and all files): **Export all** in the top bar, or `manage.py export_all out.zip`.
- Personal data: contacts can be corrected, or erased from their page. Old backups still hold earlier data.

## Tests

```powershell
.\.venv\Scripts\python.exe manage.py test core
```

## Not covered

See [REQUIREMENTS-STATUS.md](REQUIREMENTS-STATUS.md): report drafting with traceable sources and other AI features, CII single sign-on, social media and meeting
platform integrations, OCR, videos, and the developer deliverables in the brief.
