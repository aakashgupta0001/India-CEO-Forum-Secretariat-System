"""Log forwarded emails as correspondence.

From a mailbox (set FORUM_IMAP_HOST, FORUM_IMAP_USER, FORUM_IMAP_PASSWORD):   manage.py fetch_mail
From saved .eml files:                                                        manage.py fetch_mail --folder PATH
Only messages from known senders should be forwarded to this mailbox.
"""
import imaplib
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.mailin import import_email


class Command(BaseCommand):
    help = "Import forwarded emails into the correspondence log."

    def add_arguments(self, parser):
        parser.add_argument("--folder")

    def handle(self, folder, **options):
        added = 0
        if folder:
            for path in sorted(Path(folder).glob("*.eml")):
                added += bool(import_email(path.read_bytes()))
        else:
            host = os.environ.get("FORUM_IMAP_HOST")
            if not host:
                raise CommandError("No mailbox set. Set FORUM_IMAP_HOST, _USER and _PASSWORD, or use --folder.")
            box = imaplib.IMAP4_SSL(host)
            try:
                box.login(os.environ["FORUM_IMAP_USER"], os.environ["FORUM_IMAP_PASSWORD"])
                box.select("INBOX")
                for number in box.search(None, "UNSEEN")[1][0].split():
                    raw = box.fetch(number, "(BODY.PEEK[])")[1][0][1]
                    added += bool(import_email(raw))
                    box.store(number, "+FLAGS", "\\Seen")  # only after it was saved
            finally:
                box.logout()
        self.stdout.write(f"{added} message(s) logged")
