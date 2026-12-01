"""TLS SMTP delivery and a durable, explicitly approved outbox."""

import json
import re
import smtplib
import ssl
from contextlib import suppress
from datetime import date, datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from threading import Lock

from workspace_store import sql_page, yes
from workspace_inbox import Inbox


class HoldFollowup(Exception):
    pass


def email_address(value):
    return bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value))


class Outbox:
    def __init__(self, store):
        self.store = store
        self.lock = Lock()
        self.password = ""
        self.inbox = Inbox(store)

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
            columns = {row["name"] for row in db.execute("PRAGMA table_info(outbound)")}
            if "parent_id" not in columns:
                db.execute("ALTER TABLE outbound ADD COLUMN parent_id INTEGER")
            if "due_at" not in columns:
                db.execute("ALTER TABLE outbound ADD COLUMN due_at TEXT")
            if "finished_at" not in columns:
                db.execute("ALTER TABLE outbound ADD COLUMN finished_at TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS outbound_parent ON outbound(parent_id,state)")
            db.execute("UPDATE outbound SET state='Uncertain', detail=? WHERE state='Sending'",
                       ("Interrupted during delivery. Check with your provider before contacting this recipient again.",))
        self.inbox.setup()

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
            db.execute("UPDATE outbound SET state='Cancelled', detail='Mailbox disconnected' WHERE state IN ('Queued','Deferred')")
            self.password = ""
        self.inbox.disconnect()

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

    def history(self, page=1):
        with self.store.connection() as db:
            return sql_page(db, "SELECT COUNT(*) FROM outbound", """SELECT * FROM outbound ORDER BY
                              CASE WHEN kind='Follow-up' AND state IN ('Queued','Deferred') THEN 0 ELSE 1 END,
                              CASE WHEN kind='Follow-up' AND state IN ('Queued','Deferred') THEN due_at END,
                              id DESC""", page, 20)

    def organization_progress(self, lead_id):
        with self.store.connection() as db:
            research = db.execute("""SELECT state,detail FROM job WHERE kind='Research' AND payload=?
                                     ORDER BY id DESC LIMIT 1""", (str(lead_id),)).fetchone()
            delivery = db.execute("""SELECT state FROM outbound WHERE lead_id=?
                                     ORDER BY id DESC LIMIT 1""", (lead_id,)).fetchone()
        return research, delivery

    def health(self):
        with self.lock, self.store.connection() as db:
            account = self.account(db)
            key = json.dumps(account)
            test = db.execute("""SELECT * FROM outbound WHERE account=? AND kind='Test'
                                ORDER BY id DESC LIMIT 1""", (key,)).fetchone()
            last = db.execute("""SELECT * FROM outbound WHERE account=?
                                AND state IN ('Accepted','Failed','Uncertain','Bounced')
                                ORDER BY COALESCE(finished_at,created_at) DESC,id DESC LIMIT 1""", (key,)).fetchone()
            paused, unlocked = self.paused(db), bool(self.password)
        _, fresh, detail = self.inbox.status(account)
        return {"account": account, "unlocked": unlocked, "paused": paused, "test": test, "last": last,
                "inbox_fresh": fresh, "inbox_detail": detail, "inbox_last_success": self.inbox.last_success()}

    def recent_replies(self, page=1):
        with self.store.connection() as db:
            return sql_page(db, "SELECT COUNT(*) FROM inbox_event JOIN outbound ON outbound.id=inbox_event.original_id",
                            """SELECT event.*, original.lead_id, original.recipient
                              FROM inbox_event AS event JOIN outbound AS original ON original.id=event.original_id
                              ORDER BY event.id DESC""", page, 15)

    def conversation(self, lead_id):
        with self.store.connection() as db:
            originals = db.execute("""SELECT * FROM outbound WHERE lead_id=? AND kind='Outreach'
                                     AND state='Accepted' ORDER BY id DESC""", (lead_id,)).fetchall()
            return [(original,
                     db.execute("SELECT * FROM outbound WHERE parent_id=? ORDER BY id DESC", (original["id"],)).fetchall(),
                     db.execute("SELECT * FROM inbox_event WHERE original_id=? ORDER BY id DESC", (original["id"],)).fetchall())
                    for original in originals]

    def check_followup(self, db, original, due_at=None):
        row = self.store.read(original["lead_id"], db)
        if yes(row.get("replied")) or yes(row.get("opted_out")):
            raise ValueError("A reply or opt-out has stopped follow-ups for this lead.")
        for record in db.execute("SELECT data FROM lead"):
            related = json.loads(record[0])
            if (yes(related.get("opted_out")) and original["recipient"].casefold() in
                    {related.get(key, "").strip().casefold() for key in ("email", "draft_recipient")}):
                raise ValueError("The recipient has opted out.")
        events = db.execute("SELECT kind,received_at FROM inbox_event WHERE original_id=?", (original["id"],)).fetchall()
        if any(event["kind"] != "Out of office" for event in events):
            raise ValueError("An inbox response has stopped follow-ups for this conversation.")
        if due_at and any(event["received_at"] >= due_at for event in events):
            raise ValueError("An out-of-office response requires a new follow-up time.")

    def schedule(self, original_id, time, body):
        try:
            due = datetime.strptime(time, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
        except ValueError as error:
            raise ValueError("Choose a follow-up date and time in UTC.") from error
        if due <= datetime.now(timezone.utc) or not body.strip():
            raise ValueError("Choose a future time and enter the follow-up message.")
        with self.lock, self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            original = db.execute("SELECT * FROM outbound WHERE id=? AND kind='Outreach' AND state='Accepted'",
                                  (original_id,)).fetchone()
            account = self.account(db)
            if not original or json.loads(original["account"]) != account:
                raise ValueError("Follow-ups require an accepted original email from the current mailbox.")
            if self.inbox.config(db).get("account") != account:
                raise ValueError("Connect the matching inbox in Settings before scheduling.")
            self.check_followup(db, original)
            if db.execute("""SELECT 1 FROM outbound WHERE parent_id=?
                          AND state IN ('Queued','Sending','Accepted','Uncertain','Bounced')""", (original_id,)).fetchone():
                raise ValueError("This conversation already has an active, sent, or uncertain follow-up.")
            db.execute("UPDATE outbound SET state='Cancelled',detail='Replaced by a new time' WHERE parent_id=? AND state='Deferred'",
                       (original_id,))
            subject = original["subject"]
            if not subject.lower().startswith("re:"):
                subject = "Re: " + subject
            identifier = make_msgid(domain=account["sender"].split("@", 1)[1])
            db.execute("""INSERT INTO outbound(lead_id,kind,account,recipient,subject,body,message_id,parent_id,due_at)
                          VALUES(?, 'Follow-up', ?,?,?,?,?,?,?)""",
                       (original["lead_id"], original["account"], original["recipient"], subject, body.strip(),
                        identifier, original_id, due.strftime("%Y-%m-%d %H:%M:%S")))

    def cancel(self, message_id):
        with self.store.connection() as db:
            db.execute("UPDATE outbound SET state='Cancelled', detail='Cancelled in the workspace' WHERE id=? AND state IN ('Queued','Deferred')",
                       (message_id,))

    def run_once(self):
        with self.lock, self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self.account(db)
            password = self.password
            if not account or not password:
                return False
            job = db.execute("""SELECT * FROM outbound WHERE state='Queued'
                             AND (kind='Test' OR ?=0)
                             AND (kind!='Follow-up' OR (?=1 AND due_at<=CURRENT_TIMESTAMP))
                             ORDER BY id LIMIT 1""", (self.paused(db), self.inbox.fresh(account, db))).fetchone()
            if not job:
                return False
            parent = None
            try:
                if json.loads(job["account"]) != account:
                    raise ValueError("Mailbox settings changed. Review and queue a new send.")
                if job["kind"] == "Outreach":
                    self.check_lead(db, job["lead_id"], {key: job[key] for key in ("recipient", "subject", "body")})
                elif job["kind"] == "Follow-up":
                    parent = db.execute("SELECT * FROM outbound WHERE id=?", (job["parent_id"],)).fetchone()
                    if not parent or parent["state"] != "Accepted":
                        raise ValueError("The original email is unavailable.")
                    self.check_followup(db, parent, job["due_at"])
            except ValueError as error:
                db.execute("UPDATE outbound SET state='Cancelled',detail=? WHERE id=?", (str(error), job["id"]))
                return True
            db.execute("UPDATE outbound SET state='Sending' WHERE id=?", (job["id"],))

        def before_submit():
            if parent and not self.inbox.sync(account):
                raise HoldFollowup("Follow-up held until the inbox catches up.")
            with self.lock, self.store.connection() as db:
                if self.account(db) != account or self.password != password:
                    raise ValueError("Mailbox settings changed during connection.")
                if job["kind"] == "Outreach":
                    if self.paused(db):
                        raise ValueError("Outreach was paused before submission.")
                    self.check_lead(db, job["lead_id"], {key: job[key] for key in ("recipient", "subject", "body")})
                elif parent:
                    if self.paused(db) or not self.inbox.fresh(account, db):
                        raise HoldFollowup("Follow-up held while sending is paused or the inbox is stale.")
                    if db.execute("SELECT state FROM outbound WHERE id=?", (job["id"],)).fetchone()[0] != "Sending":
                        raise ValueError("An inbox response stopped or deferred this follow-up.")
                    self.check_followup(db, parent, job["due_at"])

        parent_message = parent["message_id"] if parent else ""
        state, detail = deliver(account, password, job, before_submit, parent_message)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""UPDATE outbound SET state=?,detail=?,
                          finished_at=CASE WHEN ?='Queued' THEN NULL ELSE CURRENT_TIMESTAMP END
                          WHERE id=? AND (state='Sending' OR ?='Accepted')""", (state, detail, state, job["id"], state))
            if state == "Accepted" and job["lead_id"] is not None:
                row = self.store.read(job["lead_id"], db)
                if not row.get("contacted_on"):
                    row.update(contacted_on=date.today().isoformat(), channel="email")
                self.store.write(db, job["lead_id"], row)
        return True


def deliver(account, password, job, before_submit, parent_message=""):
    """Commit 'Sending' before calling this function. Never retry ambiguous SMTP outcomes."""
    smtp = None
    submitting = False
    try:
        message = EmailMessage()
        message["From"] = account["sender"]
        message["To"] = job["recipient"]
        message["Subject"] = job["subject"]
        message["Message-ID"] = job["message_id"]
        if parent_message:
            message["In-Reply-To"] = parent_message
            message["References"] = parent_message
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
        except HoldFollowup as error:
            return "Queued", str(error)
        except ValueError as error:
            return "Cancelled", str(error)
        submitting = True
        smtp.send_message(message)
        return "Accepted", "Accepted by the SMTP server."
    except smtplib.SMTPRecipientsRefused as error:
        if parent_message and any(500 <= code < 600 for code, _ in error.recipients.values()):
            return "Bounced", "The mail server permanently refused this recipient."
        return "Failed", "The SMTP server rejected the recipient."
    except smtplib.SMTPResponseException:
        return "Failed", "The SMTP server rejected the connection, credentials, or message."
    except (OSError, smtplib.SMTPException, ValueError):
        if submitting:
            return "Uncertain", "Connection lost during submission. Check your provider before contacting this recipient again."
        return "Failed", "Could not establish an authenticated TLS SMTP connection."
    finally:
        if smtp is not None:
            with suppress(OSError, smtplib.SMTPException):
                smtp.close()
