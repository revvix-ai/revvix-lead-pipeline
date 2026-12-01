"""Read mailbox replies without changing their read state."""

import imaplib
import json
import re
import ssl
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from threading import Event, Lock
from time import monotonic


SYNC_INTERVAL = 20
FRESH_SECONDS = 60
MESSAGE_ID = re.compile(r"<[^<>\s]+>")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def classify(message):
    references = " ".join(str(message.get(key, "")) for key in ("In-Reply-To", "References"))
    ids = MESSAGE_ID.findall(references)
    sender = parseaddr(str(message.get("From", "")))[1].casefold()
    subject = str(message.get("Subject", ""))[:300]
    report = message.get_param("report-type")
    failed_recipient = ""
    if report == "delivery-status":
        actions = set()
        for part in message.walk():
            for key in ("Message-ID", "Original-Message-ID"):
                if part is not message:
                    ids.extend(MESSAGE_ID.findall(str(part.get(key, ""))))
            if part.get_content_type() == "message/delivery-status":
                for block in part.get_payload():
                    ids.extend(MESSAGE_ID.findall(str(block.get("Original-Message-ID", ""))))
                    address = str(block.get("Final-Recipient", "")).split(";", 1)[-1].strip()
                    failed_recipient = failed_recipient or address.casefold()
                    if block.get("Action"):
                        actions.add(str(block["Action"]).strip().lower())
        if not actions or "failed" in actions:
            kind = "Bounce"
        else:
            kind = "Review needed" if "delayed" in actions else ""
    elif (str(message.get("Auto-Submitted", "")).lower().split(";")[0].strip() == "auto-replied"
          or re.search(r"\b(?:out of (?:the )?office|automatic reply|auto.?reply|vacation reply)\b", subject, re.I)):
        kind = "Out of office"
    elif str(message.get("Auto-Submitted", "no")).lower().strip() != "no":
        kind = "Review needed"
    else:
        kind = "Reply"
    return ids, sender, subject, kind, failed_recipient


class Inbox:
    def __init__(self, store):
        self.store = store
        self.password = ""
        self.lock = Lock()
        self.poll_lock = Lock()
        self.requested = Event()
        self.last_sync = 0
        self.last_success_utc = ""
        self.message = "Inbox has not synced in this session."
        self.generation = 0

    def setup(self):
        with self.store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS inbox_cursor (
                    mailbox TEXT PRIMARY KEY, uidvalidity TEXT NOT NULL, last_uid INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS inbox_event (
                    id INTEGER PRIMARY KEY, original_id INTEGER NOT NULL, mailbox TEXT NOT NULL,
                    uidvalidity TEXT NOT NULL, uid INTEGER NOT NULL, kind TEXT NOT NULL,
                    sender TEXT NOT NULL, subject TEXT NOT NULL, excerpt TEXT NOT NULL,
                    received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(mailbox, uidvalidity, uid)
                );
                CREATE INDEX IF NOT EXISTS inbox_event_original ON inbox_event(original_id,id);
            """)

    @staticmethod
    def config(db):
        row = db.execute("SELECT value FROM setting WHERE name='imap_account'").fetchone()
        return json.loads(row[0]) if row else {}

    def configure(self, account, host, username, password):
        host, username = host.strip().lower(), username.strip()
        if not account or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host) or not username:
            raise ValueError("Configure the SMTP mailbox first, then enter an IMAP hostname and username.")
        settings = {"host": host, "username": username, "account": account}
        with self.lock, self.store.connection() as db:
            if not password and (settings != self.config(db) or not self.password):
                raise ValueError("Enter the inbox password or app password.")
            db.execute("INSERT OR REPLACE INTO setting VALUES('imap_account',?)", (json.dumps(settings),))
            self.password = password or self.password
            self.invalidate()
        self.requested.set()

    def invalidate(self):
        self.generation += 1
        self.last_sync = 0
        self.last_success_utc = ""
        self.message = "Inbox needs a fresh sync."

    def disconnect(self):
        with self.lock, self.store.connection() as db:
            db.execute("DELETE FROM setting WHERE name='imap_account'")
            self.password = ""
            self.invalidate()

    def status(self, account):
        with self.lock, self.store.connection() as db:
            return self.config(db), self.fresh(account, db), self.message

    def last_success(self):
        with self.lock:
            return self.last_success_utc

    def fresh(self, account, db):
        return bool(account and self.config(db).get("account") == account and self.last_sync
                    and monotonic() - self.last_sync <= FRESH_SECONDS)

    def sync(self, account):
        with self.poll_lock:
            with self.lock, self.store.connection() as db:
                settings = self.config(db)
                password, generation = self.password, self.generation
                if not account or not password or settings.get("account") != account:
                    self.last_sync = 0
                    self.message = "Connect and unlock the inbox for the current SMTP mailbox."
                    return False
            try:
                caught_up = self.fetch(settings, password)
            except (imaplib.IMAP4.error, OSError, ValueError, UnicodeError):
                caught_up = False
                message = "Inbox sync failed. Check the IMAP host and credential."
            else:
                message = "Inbox is up to date." if caught_up else "Inbox is catching up."
            with self.lock:
                if generation != self.generation:
                    return False
                self.last_sync = monotonic() if caught_up else 0
                if caught_up:
                    self.last_success_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                self.message = message
            return caught_up

    def fetch(self, settings, password):
        smtp_key = json.dumps(settings["account"])
        mailbox = json.dumps([settings["host"], settings["username"], settings["account"]["sender"].casefold()])
        with self.store.connection() as db:
            tracked = db.execute("""SELECT * FROM outbound WHERE account=?
                                 AND kind IN ('Outreach','Follow-up')
                                 AND state IN ('Sending','Accepted','Uncertain')""", (smtp_key,)).fetchall()
            cursor = db.execute("SELECT * FROM inbox_cursor WHERE mailbox=?", (mailbox,)).fetchone()
        since = min((datetime.fromisoformat(row["created_at"]).date() for row in tracked),
                    default=datetime.now(timezone.utc).date()) - timedelta(days=1)
        imap_date = f"{since.day:02}-{MONTHS[since.month - 1]}-{since.year}"
        with imaplib.IMAP4_SSL(settings["host"], 993, ssl_context=ssl.create_default_context(), timeout=12) as client:
            client.login(settings["username"], password)
            if client.select("INBOX", readonly=True)[0] != "OK":
                raise ValueError("Cannot select inbox.")
            validity = client.response("UIDVALIDITY")[1][0]
            if not validity:
                raise ValueError("Mailbox did not provide UIDVALIDITY.")
            validity = validity.decode()
            last_uid = cursor["last_uid"] if cursor and cursor["uidvalidity"] == validity else 0
            code, payload = client.uid("SEARCH", None, "UID", f"{last_uid + 1}:*", "SINCE", imap_date)
            if code != "OK":
                raise ValueError("Inbox search failed.")
            uids = sorted(int(uid) for uid in payload[0].split() if int(uid) > last_uid)
            # Take this snapshot after UID SEARCH so recently submitted mail is also tracked.
            with self.store.connection() as db:
                tracked = db.execute("""SELECT * FROM outbound WHERE account=?
                                     AND kind IN ('Outreach','Follow-up')
                                     AND state IN ('Sending','Accepted','Uncertain')""", (smtp_key,)).fetchall()
            originals = {row["id"]: row for row in tracked if row["kind"] == "Outreach"}
            parents = {row["message_id"]: originals.get(row["parent_id"] or row["id"]) for row in tracked}
            for uid in uids[:50]:
                code, payload = client.uid("FETCH", str(uid), "(BODY.PEEK[]<0.131072>)")
                raw = next((item[1] for item in payload if isinstance(item, tuple)), None)
                if code != "OK" or not raw:
                    raise ValueError("Inbox fetch failed.")
                message = BytesParser(policy=policy.default).parsebytes(raw)
                ids, sender, subject, kind, failed_recipient = classify(message)
                parent = next((parents[msg_id] for msg_id in ids if parents.get(msg_id)), None)
                fallback = failed_recipient or sender
                if not parent and not ids and fallback:
                    matches = [row for row in originals.values() if row["recipient"].casefold() == fallback]
                    try:
                        message_date = parsedate_to_datetime(str(message.get("Date", ""))).astimezone(timezone.utc)
                    except (ValueError, TypeError, OverflowError):
                        message_date = None
                    if len(matches) == 1 and message_date and message_date > datetime.fromisoformat(
                            matches[0]["created_at"]).replace(tzinfo=timezone.utc):
                        parent = matches[0]
                        if kind == "Reply":
                            kind = "Review needed"
                with self.store.connection() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if self.config(db) != settings:
                        return False
                    if parent and kind:
                        self.record(db, parent, message, kind, mailbox, validity, uid, sender, subject)
                    db.execute("INSERT OR REPLACE INTO inbox_cursor VALUES(?,?,?)", (mailbox, validity, uid))
        return len(uids) <= 50

    def record(self, db, parent, message, kind, mailbox, validity, uid, sender, subject):
        part = message.get_body(preferencelist=("plain",))
        try:
            excerpt = (part.get_content() if part else "")[:4000].strip()
        except (LookupError, UnicodeError, KeyError, AttributeError):
            excerpt = ""
        written = db.execute("""INSERT OR IGNORE INTO inbox_event(original_id,mailbox,uidvalidity,uid,kind,sender,subject,excerpt)
                              VALUES(?,?,?,?,?,?,?,?)""",
                             (parent["id"], mailbox, validity, uid, kind, sender, subject, excerpt))
        if not written.rowcount:
            return
        row = self.store.read(parent["lead_id"], db)
        if kind == "Reply":
            row["replied"] = "Yes"
            newest = re.split(r"(?m)^(?:>|On .+wrote:)", excerpt, maxsplit=1)[0]
            if re.search(r"(?im)(?:^\s*(?:unsubscribe|stop)[.!]?\s*$|(?:^|[,.!]\s*)(?:please )?(?:unsubscribe me|remove me|do not contact me|stop emailing me)\b)", newest):
                row.update(opted_out="Yes", approval={})
            self.store.write(db, parent["lead_id"], row)
        state = "Deferred" if kind == "Out of office" else "Cancelled"
        db.execute("""UPDATE outbound SET state=?,detail=? WHERE parent_id=?
                      AND state IN ('Queued','Sending','Deferred')""",
                   (state, f"Inbox event · {kind}", parent["id"]))
