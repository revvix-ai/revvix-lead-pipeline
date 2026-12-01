"""TLS SMTP delivery and a durable, explicitly approved outbox."""

import json
import re
import smtplib
import ssl
from contextlib import suppress
from datetime import date
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from threading import Lock

from workspace_store import yes


def email_address(value):
    return bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value))


class Outbox:
    def __init__(self, store):
        self.store = store
        self.lock = Lock()
        self.password = ""

    def setup(self):
        with self.store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS outbound (
                    id INTEGER PRIMARY KEY, lead_id INTEGER, kind TEXT NOT NULL,
                    account TEXT NOT NULL, recipient TEXT COLLATE NOCASE NOT NULL,
                    subject TEXT NOT NULL, body TEXT NOT NULL, message_id TEXT UNIQUE NOT NULL,
                    state TEXT NOT NULL DEFAULT 'Queued', detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS outbound_recipient ON outbound(recipient,state);
            """)
            db.execute("UPDATE outbound SET state='Uncertain', detail=? WHERE state='Sending'",
                       ("Interrupted during delivery. Check with your provider before contacting this recipient again.",))

    def account(self, db=None):
        if db is None:
            with self.store.connection() as connection:
                return self.account(connection)
        item = db.execute("SELECT value FROM setting WHERE name='smtp_account'").fetchone()
        return json.loads(item[0]) if item else {}

    def configure(self, data):
        host = data.get("smtp_host", "").strip()
        port = data.get("smtp_port", "")
        sender = data.get("smtp_sender", "").strip()
        username = data.get("smtp_user", "").strip()
        password = data.get("smtp_password", "")
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host) or port not in {"465", "587"}:
            raise ValueError("Enter an SMTP hostname and choose port 465 or 587.")
        if not email_address(sender) or not username:
            raise ValueError("Enter a valid sender address and SMTP username.")
        account = {"host": host, "port": int(port), "sender": sender, "username": username}
        with self.lock:
            if not password and (not self.password or self.account() != account):
                raise ValueError("Enter your SMTP password or app password.")
            self.store.save_settings({"smtp_account": json.dumps(account)})
            self.password = password or self.password

    def disconnect(self):
        with self.lock, self.store.connection() as db:
            db.execute("DELETE FROM setting WHERE name='smtp_account'")
            db.execute("UPDATE outbound SET state='Cancelled', detail='Mailbox disconnected' WHERE state='Queued'")
            self.password = ""

    def ready(self):
        with self.lock:
            return bool(self.password)

    @staticmethod
    def paused(db):
        row = db.execute("SELECT value FROM setting WHERE name='mail_paused'").fetchone()
        return not row or row[0] != "no"

    @staticmethod
    def tested(db, account):
        return bool(db.execute("SELECT 1 FROM outbound WHERE kind='Test' AND account=? AND state='Accepted'",
                               (json.dumps(account),)).fetchone())

    def check_lead(self, db, lead_id, approved):
        row = self.store.read(lead_id, db)
        if not approved or row.get("approval") != approved:
            raise ValueError("Save and approve the current draft before sending.")
        if row.get("contacted_on") or yes(row.get("opted_out")):
            raise ValueError("This lead was already contacted or has opted out.")
        recipient = approved["recipient"].strip()
        if not email_address(recipient) or "\n" in approved["subject"] or "\r" in approved["subject"]:
            raise ValueError("Use a valid recipient address and a single-line subject.")
        if any(placeholder in approved["body"] for placeholder in ("[Your name]", "[Postal address]")):
            raise ValueError("Fill in the signature placeholders before sending.")
        for record in db.execute("SELECT data FROM lead"):
            related = json.loads(record[0])
            if recipient.casefold() in {related.get(key, "").strip().casefold() for key in ("email", "draft_recipient")}:
                if yes(related.get("opted_out")) or related.get("contacted_on"):
                    raise ValueError("This email address has an opt-out or prior outreach record.")
        return recipient

    def queue(self, lead_id=None, expected_sender="", expected_approval=""):
        with self.lock, self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self.account(db)
            if not account or not self.password:
                raise ValueError("Connect or unlock the SMTP mailbox in Settings.")
            if lead_id is None:
                if db.execute("SELECT 1 FROM outbound WHERE kind='Test' AND state IN ('Queued','Sending')").fetchone():
                    raise ValueError("A mailbox test is already pending.")
                recipient, subject, body = account["sender"], "Revvix mailbox test", "This test confirms Revvix can submit mail through this SMTP account."
                kind = "Test"
            else:
                if self.paused(db):
                    raise ValueError("Outreach sending is paused. Resume it in Settings.")
                if not self.tested(db, account):
                    raise ValueError("Send a successful test from this account first.")
                approved = self.store.read(lead_id, db).get("approval")
                if account["sender"] != expected_sender or json.dumps(approved, sort_keys=True) != expected_approval:
                    raise ValueError("The mailbox or draft changed. Review the send details and try again.")
                recipient = self.check_lead(db, lead_id, approved)
                if db.execute("""SELECT 1 FROM outbound WHERE kind='Outreach'
                              AND (lead_id=? OR recipient=?) AND state IN ('Queued','Sending','Accepted','Uncertain')""",
                              (lead_id, recipient)).fetchone():
                    raise ValueError("An active, accepted, or uncertain send already exists for this lead or recipient.")
                subject, body, kind = approved["subject"], approved["body"], "Outreach"
            identifier = make_msgid(domain=account["sender"].split("@", 1)[1])
            db.execute("""INSERT INTO outbound(lead_id,kind,account,recipient,subject,body,message_id)
                        VALUES(?,?,?,?,?,?,?)""",
                       (lead_id, kind, json.dumps(account), recipient, subject, body, identifier))

    def history(self):
        with self.store.connection() as db:
            return db.execute("SELECT * FROM outbound ORDER BY id DESC LIMIT 100").fetchall()

    def cancel(self, message_id):
        with self.store.connection() as db:
            db.execute("UPDATE outbound SET state='Cancelled', detail='Cancelled in the workspace' WHERE id=? AND state='Queued'",
                       (message_id,))

    def run_once(self):
        with self.lock, self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self.account(db)
            password = self.password
            if not account or not password:
                return False
            job = db.execute("""SELECT * FROM outbound WHERE state='Queued' AND (kind='Test' OR ?=0)
                             ORDER BY id LIMIT 1""", (self.paused(db),)).fetchone()
            if not job:
                return False
            try:
                if json.loads(job["account"]) != account:
                    raise ValueError("Mailbox settings changed. Review and queue a new send.")
                if job["kind"] == "Outreach":
                    self.check_lead(db, job["lead_id"], {key: job[key] for key in ("recipient", "subject", "body")})
            except ValueError as error:
                db.execute("UPDATE outbound SET state='Cancelled',detail=? WHERE id=?", (str(error), job["id"]))
                return True
            db.execute("UPDATE outbound SET state='Sending' WHERE id=?", (job["id"],))

        def before_submit():
            with self.lock, self.store.connection() as db:
                if self.account(db) != account or self.password != password:
                    raise ValueError("Mailbox settings changed during connection.")
                if job["kind"] == "Outreach":
                    if self.paused(db):
                        raise ValueError("Outreach was paused before submission.")
                    self.check_lead(db, job["lead_id"], {key: job[key] for key in ("recipient", "subject", "body")})

        state, detail = deliver(account, password, job, before_submit)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE outbound SET state=?,detail=? WHERE id=?", (state, detail, job["id"]))
            if state == "Accepted" and job["lead_id"] is not None:
                row = self.store.read(job["lead_id"], db)
                if not row.get("contacted_on"):
                    row.update(contacted_on=date.today().isoformat(), channel="email")
                self.store.write(db, job["lead_id"], row)
        return True


def deliver(account, password, job, before_submit):
    """Commit 'Sending' before calling this function. Never retry ambiguous SMTP outcomes."""
    smtp = None
    submitting = False
    try:
        message = EmailMessage()
        message["From"] = account["sender"]
        message["To"] = job["recipient"]
        message["Subject"] = job["subject"]
        message["Message-ID"] = job["message_id"]
        message["Date"] = formatdate()
        message.set_content(job["body"])
        context = ssl.create_default_context()
        if account["port"] == 465:
            smtp = smtplib.SMTP_SSL(account["host"], 465, timeout=15, context=context)
        else:
            smtp = smtplib.SMTP(account["host"], 587, timeout=15)
            smtp.starttls(context=context)
        smtp.login(account["username"], password)
        try:
            before_submit()
        except ValueError as error:
            return "Cancelled", str(error)
        submitting = True
        smtp.send_message(message)
        return "Accepted", "Accepted by the SMTP server."
    except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused):
        return "Failed", "The SMTP server rejected the connection, credentials, or message."
    except (OSError, smtplib.SMTPException, ValueError):
        if submitting:
            return "Uncertain", "Connection lost during submission. Check your provider before contacting this recipient again."
        return "Failed", "Could not establish an authenticated TLS SMTP connection."
    finally:
        if smtp is not None:
            with suppress(OSError, smtplib.SMTPException):
                smtp.close()
