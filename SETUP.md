# Setting up on a new Windows laptop

Follow the steps in order. Steps 1 to 4 are required (about 15 minutes); the rest are optional.
Commands go in **Windows PowerShell** (Start menu > type "PowerShell" > open it) unless the step says to double-click.

## What you need

| | |
|---|---|
| Windows | Windows 10 or 11, with an account you sign in to |
| Disk | 1 GB for the application; 4 GB more if you add the AI assistant |
| Memory | 8 GB is enough; the AI assistant is happier with 16 GB |
| Internet | For setup, for news, and to download the AI model. Daily use works offline (except news). |

## 1. Install Python

1. Open https://www.python.org/downloads/windows/ and download the latest **Python 3.12** or newer
   "Windows installer (64-bit)".
2. Run it. On the first screen tick **Add python.exe to PATH**, then click **Install Now**.
3. Close PowerShell if it is open, open a new one and check:

```powershell
py --version
```

It must say `Python 3.12` or higher.

## 2. Get the code

**With Git** (recommended, makes updates easy). Install Git from https://git-scm.com/download/win (default options),
open a new PowerShell, then:

```powershell
git clone https://github.com/aakashgupta0001/India-CEO-Forum-Secretariat-System.git C:\ForumSecretariat
```

**Without Git:** on the GitHub page click **Code > Download ZIP**, extract it to `C:\ForumSecretariat`, then unblock the
files so Windows lets the scripts run:

```powershell
Get-ChildItem C:\ForumSecretariat -Recurse | Unblock-File
```

Use a plain folder such as `C:\ForumSecretariat`. Avoid OneDrive, Desktop or Documents if they sync to OneDrive:
syncing a live database can corrupt it.

## 3. Install the application

Open the folder `C:\ForumSecretariat` in File Explorer and double-click **setup.cmd**. Or in PowerShell:

```powershell
cd C:\ForumSecretariat
```

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

It creates a private Python environment (`.venv`), installs the packages listed in `requirements.txt`, creates the
database in the `data` folder and fills in the starting lists. It ends with **Ready**. It may also say the Assistant is
not ready; that is step 5 and is optional.

Running setup again later is safe: it keeps your data.

## 4. Start and open it

Double-click **start.cmd** (or run `.\run.ps1`). A window opens and shows `Open http://127.0.0.1:8000`.
Open that address in Edge or Chrome. **Keep the window open** while you use the system; closing it (or Ctrl+C) stops
the system. Your data stays in the `data` folder either way.

There is no sign-in in this mode: it accepts connections only from this laptop. Lock Windows (Windows key + L)
when you step away.

Tip, to start it automatically when you sign in: press Windows key + R, type `shell:startup`, press Enter, and put a
shortcut to `start.cmd` in the folder that opens.

## 5. AI assistant (optional)

The **Assistant** page uses an AI model that runs on the laptop itself; nothing goes to the internet.

1. Download and install Ollama from https://ollama.com/download/windows (about 2 GB). It starts by itself and sits in
   the taskbar, and it starts again whenever you sign in.
2. Download the model (2.5 GB):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -AI
```

It ends with `Assistant: ready`. Replies take 5 to 45 seconds on an ordinary laptop; the first one after a pause is the
slowest. If the Assistant page says "The local AI is not running", open **Ollama** from the Start menu.

**Voice** (the Speak button) uses the speech recogniser built into Windows (US English) and needs nothing extra. Use
Edge or Chrome and allow the microphone when asked. Spoken replies use voices installed in Windows.

## 6. Move your data from the old laptop (optional)

GitHub holds only the program. Your records and files are in the old laptop's `data` folder and in its backups.

On the **old** laptop, in its project folder, make a fresh backup onto a USB drive (here `E:`):

```powershell
.\.venv\Scripts\python.exe manage.py backup --to E:\
```

On the **new** laptop, stop the system (close its window), then restore, using the file name the backup printed:

```powershell
powershell -ExecutionPolicy Bypass -File .\restore.ps1 "E:\forum-backup-20261204-154213.zip"
```

Start it again with start.cmd. Whatever was in the new laptop's `data` folder is kept, renamed to
`data-before-restore-<date>`; delete that folder once you are happy.

After moving, **use only one laptop**. Two copies do not merge: anything entered on the old one later will not appear
on the new one.

The backup holds the database (all records, including followed organisations and news) and the uploaded files.
It does not hold laptop settings, so set these again on the new laptop: the AI model (step 5), the scheduled tasks
(step 7) and email (step 8).

## 7. Daily backups and reminders (optional, recommended)

```powershell
powershell -ExecutionPolicy Bypass -File .\schedule.ps1
```

This registers Windows tasks that run while you are signed in: a backup every day at 1 pm (into the `backups` folder,
last 30 kept), reminders at 9 am Tuesday to Sunday, and a digest on Monday at 9 am. Copy backups to another drive now
and then: the `backups` folder is on the same disk as the data.

## 8. Email (optional)

Until this is set, nothing is emailed: invitations and reminders are saved as files in `data\outbox`. Ask your IT team
for the mail server details, then run (with your values) and restart the system:

```powershell
[Environment]::SetEnvironmentVariable("FORUM_SMTP_HOST", "smtp.example.org", "User")
[Environment]::SetEnvironmentVariable("FORUM_SMTP_PORT", "587", "User")
[Environment]::SetEnvironmentVariable("FORUM_SMTP_USER", "secretariat@example.org", "User")
[Environment]::SetEnvironmentVariable("FORUM_SMTP_PASSWORD", "the-password", "User")
[Environment]::SetEnvironmentVariable("FORUM_FROM_EMAIL", "secretariat@example.org", "User")
```

To receive reminders yourself, add your email to the `owner` account under **Settings > Users**.

## 9. Colleagues on the office network (optional)

```powershell
.\run.ps1 -Lan
```

This turns on sign-in, two-factor codes and HTTPS on port 8443. Allow it when the Windows firewall asks (private
networks only). Create accounts under **Settings > Users**; details in the README.

## Updating to a newer version

1. Stop the system (close its window).
2. Make a backup:

```powershell
.\.venv\Scripts\python.exe manage.py backup
```

3. Get the new code. With Git:

```powershell
git pull
```

   Without Git: download the ZIP again and copy its contents over the folder, leaving `data`, `backups` and `.venv`
   alone, then unblock the files as in step 2.
4. Double-click **setup.cmd** (it updates the packages and the database), then start again with **start.cmd**.

## If something goes wrong

| Problem | What to do |
|---|---|
| "running scripts is disabled on this system" | Use the `.cmd` files, or put `powershell -ExecutionPolicy Bypass -File` before the script, as shown above. |
| "Python 3.12 or newer was not found" | Install Python (step 1) with **Add python.exe to PATH** ticked, then open a new PowerShell window. |
| Typing `python` opens the Microsoft Store | Ignore it: setup uses `py`. Or turn off Settings > Apps > Advanced app settings > App execution aliases > python. |
| Package installation failed | Check the internet connection (and proxy, if your office uses one), then run setup again. |
| "port 8000 is already in use" or the page does not open | The system may already be running in another window. Or start it on another port: `.\run.ps1 -Port 8001`, then open http://127.0.0.1:8001 |
| "Not set up yet" | Run setup.cmd first (step 3). |
| Assistant: "The local AI is not running" | Open Ollama from the Start menu. If the model is missing, run step 5 again. |
| Speak button: microphone blocked | Click the lock icon in the browser address bar > Microphone > Allow. |
| Speak button: "Windows speech recognition is not available" | Settings > Time & language > Speech: add English (United States) speech. |
| No news appears | It needs internet. News is checked when you open the dashboard (at most every 3 hours) or with **Check now** on the News page. |
| Windows Security blocks a file | Smart App Control or antivirus may block Python packages on some laptops. Allow the project folder, or ask IT. |
| Something else | Run the checks: `.\.venv\Scripts\python.exe manage.py test core` (all should pass), and read the window where the system runs for error lines. |

## What is in the project folder

| Item | What it is | In GitHub? |
|---|---|---|
| `core`, `config`, `templates` | The program | Yes |
| `setup.cmd` / `setup.ps1` | Install or update | Yes |
| `start.cmd` / `run.ps1` | Start the system | Yes |
| `restore.ps1` | Put a backup in place | Yes |
| `schedule.ps1` | Daily backups and reminders | Yes |
| `docs` | User and administrator manuals | Yes |
| `data` | **Your database, uploaded files and secret key** | No, never |
| `backups` | Backup zip files | No, never |
| `.venv` | Python packages, made by setup | No |
