"""Storage and background research for the local outreach workspace."""

import csv
import io
import ipaddress
import json
import socket
import sqlite3
from dataclasses import dataclass
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import requests
from ddgs import DDGS

import outreach
from fill_websites import pick_website
from find_emails import EMAIL_COLUMNS, find_emails_for
from lead_pipeline import domain_of, fetch_npi, parse_record
from config import ICPS


TRACKING = (
    "channel", "checked_by_hand", "contacted_on", "reached", "replied",
    "interested", "opted_out", "notes",
)


def public_url(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
            return False
        return bool(parsed.hostname.strip("."))
    except ValueError:
        return False


class PublicSession(requests.Session):
    """Apply public-address checks to the initial request and every redirect."""

    def __init__(self):
        super().__init__()
        self.trust_env = False

    def send(self, request, **kwargs):
        if not public_url(request.url):
            raise requests.exceptions.InvalidURL("Expected a public HTTP or HTTPS address")
        url = urlsplit(request.url)
        try:
            addresses = socket.getaddrinfo(url.hostname, url.port, type=socket.SOCK_STREAM)
        except (OSError, ValueError) as error:
            raise requests.ConnectionError(str(error)) from error
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise requests.exceptions.InvalidURL("Research is limited to public websites")
        return super().send(request, **kwargs)


def research(row):
    if not row.get("website"):
        rejected = {domain_of(site) for site in row.get("rejected_websites", [])}
        queries = [f'"{row["name"]}" {row.get("city", "")} {row.get("state", "")}']
        if row.get("phone"):
            queries.append(f'"{row["phone"]}" {row.get("city", "")}')
        with DDGS(timeout=8) as search:
            for query in queries:
                try:
                    results = search.text(query, max_results=8)
                except Exception as error:
                    if "no results" not in str(error).lower():
                        raise
                    continue
                site, _, title = pick_website(
                    row, [result for result in results if domain_of(result.get("href", "")) not in rejected]
                )
                if site:
                    return {"proposed_website": site, "website_title": title,
                            "research_status": "Website match needs review"}
        return {"research_status": "No matching website found"}

    if not row.get("website_verified"):
        return {"research_status": "Confirm the website before contact research"}

    candidate = dict(row, **dict.fromkeys(EMAIL_COLUMNS, ""))
    with PublicSession() as session:
        find_emails_for(candidate, session)
        report = outreach.inspect_routes(row["website"], fetch=session.get)
    status = "Research ready for review" if report["pages"] else "Website research failed"
    return {"contact_candidate": {key: candidate[key] for key in EMAIL_COLUMNS},
            "report": report, "research_status": status}


@dataclass(frozen=True)
class Page:
    number: int
    size: int
    total: int

    @classmethod
    def of(cls, total, requested, size):
        last = max(1, (total + size - 1) // size)
        return cls(min(max(1, requested), last), size, total)

    @property
    def last(self):
        return max(1, (self.total + self.size - 1) // self.size)

    @property
    def offset(self):
        return (self.number - 1) * self.size

    @property
    def end(self):
        return min(self.offset + self.size, self.total)


def sql_page(db, count_sql, select_sql, requested, size):
    db.execute("BEGIN")
    page = Page.of(db.execute(count_sql).fetchone()[0], requested, size)
    return db.execute(select_sql + " LIMIT ? OFFSET ?", (page.size, page.offset)).fetchall(), page


class Store:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def setup(self):
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS lead (
                    id INTEGER PRIMARY KEY, identity TEXT UNIQUE NOT NULL, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS setting (name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS job (
                    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'Queued', detail TEXT NOT NULL DEFAULT '',
                    batch INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL, kind TEXT NOT NULL,
                    payload TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS campaign (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE
                );
                CREATE TABLE IF NOT EXISTS campaign_member (
                    lead_id INTEGER PRIMARY KEY REFERENCES lead(id),
                    campaign_id INTEGER NOT NULL REFERENCES campaign(id)
                );
            """)
            if "campaign_id" not in {row["name"] for row in db.execute("PRAGMA table_info(job)")}:
                db.execute("ALTER TABLE job ADD COLUMN campaign_id INTEGER REFERENCES campaign(id)")
            if db.execute("SELECT 1 FROM lead WHERE json_extract(data,'$.pilot')=1 LIMIT 1").fetchone():
                pilot = self.campaign_id(db, "Pilot")
                db.execute("""INSERT OR IGNORE INTO campaign_member
                              SELECT id, ? FROM lead WHERE json_extract(data,'$.pilot')=1""", (pilot,))
            db.execute("UPDATE job SET state='Queued' WHERE state='Running'")

    @staticmethod
    def campaign_id(db, name):
        name = name.strip()
        if not name:
            return None
        if len(name) > 100:
            raise ValueError("Campaign names must be 100 characters or fewer.")
        db.execute("INSERT OR IGNORE INTO campaign(name) VALUES(?)", (name,))
        return db.execute("SELECT id FROM campaign WHERE name=?", (name,)).fetchone()[0]

    def campaign_members(self):
        with self.connection() as db:
            return {row["lead_id"]: row["name"] for row in db.execute("""
                SELECT member.lead_id, campaign.name
                FROM campaign_member AS member JOIN campaign ON campaign.id=member.campaign_id
            """)}

    def campaign_names(self):
        with self.connection() as db:
            return [row[0] for row in db.execute("SELECT name FROM campaign ORDER BY name")]

    @staticmethod
    def key(row):
        return "|".join(row.get(field, "").strip().casefold() for field in ("name", "city", "phone"))

    def import_rows(self, rows, pilot=False, campaign="", campaign_id=None):
        added = updated = 0
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            campaign_id = campaign_id or self.campaign_id(db, campaign or ("Pilot" if pilot else ""))
            existing = {record["identity"]: record["id"] for record in db.execute("SELECT id,identity FROM lead")}
            by_key = {}
            for record in db.execute("SELECT id,data FROM lead"):
                by_key.setdefault(self.key(json.loads(record["data"])), []).append(record["id"])
            for row in rows:
                if not row.get("name"):
                    continue
                row = {k: v or "" for k, v in row.items() if k is not None}
                key = self.key(row)
                identity = row["npi"] if row.get("npi") else f"manual:{key}"
                match = existing.get(identity)
                matches = by_key.get(key, [])
                if not match and len(matches) == 1 and not row.get("npi"):
                    match = matches[0]
                if match:
                    current = self.read(match, db)
                    reviewed = bool(current.get("website_verified"))
                    for field, value in row.items():
                        if value and not current.get(field) and not (reviewed and field in {"website", "email"}):
                            current[field] = value
                    if pilot:
                        current["pilot"] = True
                        if yes(row.get("opted_out")):
                            current["opted_out"] = "Yes"
                            current["approval"] = {}
                    self.write(db, match, current)
                    updated += 1
                else:
                    row["pilot"] = pilot
                    cursor = db.execute("INSERT INTO lead(identity,data) VALUES(?,?)", (identity, json.dumps(row)))
                    existing[identity] = cursor.lastrowid
                    by_key.setdefault(key, []).append(cursor.lastrowid)
                    added += 1
                    match = cursor.lastrowid
                if campaign_id:
                    db.execute("INSERT OR IGNORE INTO campaign_member VALUES(?,?)", (match, campaign_id))
        return added, updated

    def import_text(self, raw, pilot=False, campaign=""):
        reader = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")))
        if not reader.fieldnames or "name" not in reader.fieldnames:
            raise ValueError("CSV needs a name column. Use the existing leads or pilot header.")
        return self.import_rows(reader, pilot, campaign=campaign)

    def rows(self):
        with self.connection() as db:
            return [(r["id"], json.loads(r["data"])) for r in db.execute("SELECT id,data FROM lead ORDER BY id")]

    def read(self, lead_id, db=None):
        if db is None:
            with self.connection() as connection:
                return self.read(lead_id, connection)
        row = db.execute("SELECT data FROM lead WHERE id=?", (lead_id,)).fetchone()
        if row is None:
            raise ValueError("Organization not found.")
        return json.loads(row["data"])

    @staticmethod
    def write(db, lead_id, row):
        db.execute("UPDATE lead SET data=? WHERE id=?", (json.dumps(row), lead_id))

    def settings(self):
        with self.connection() as db:
            return {row["name"]: row["value"] for row in db.execute("SELECT * FROM setting")}

    def save_settings(self, values):
        with self.connection() as db:
            db.executemany("INSERT OR REPLACE INTO setting VALUES(?,?)", values.items())

    def enqueue(self, kind, items, campaign=""):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            items = list(items)
            if kind == "Research":
                active = {json.loads(row[0]) for row in db.execute(
                    "SELECT payload FROM job WHERE kind='Research' AND state IN ('Queued','Running')"
                )}
                items = [item for item in dict.fromkeys(items) if item not in active]
            if not items:
                return 0
            batch = db.execute("SELECT COALESCE(MAX(batch),0)+1 FROM job").fetchone()[0]
            campaign_id = self.campaign_id(db, campaign)
            db.executemany("INSERT INTO job(kind,payload,batch,campaign_id) VALUES(?,?,?,?)",
                           [(kind, json.dumps(item), batch, campaign_id) for item in items])
            if campaign_id and kind == "Research":
                db.executemany("INSERT OR IGNORE INTO campaign_member VALUES(?,?)",
                               [(item, campaign_id) for item in items])
            return len(items)

    def jobs(self, page=1):
        with self.connection() as db:
            return sql_page(db, "SELECT COUNT(*) FROM job",
                            """SELECT job.*,campaign.name AS campaign_name,
                                      lead.id AS lead_id,json_extract(lead.data,'$.name') AS organization_name FROM job
                               LEFT JOIN campaign ON campaign.id=job.campaign_id
                               LEFT JOIN lead ON job.kind='Research' AND lead.id=CAST(job.payload AS INTEGER)
                               ORDER BY job.id DESC""", page, 20)

    def run_job(self):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT * FROM job WHERE state='Queued' ORDER BY id LIMIT 1").fetchone()
            if job is None:
                return False
            db.execute("UPDATE job SET state='Running' WHERE id=?", (job["id"],))
        state = "Done"
        try:
            payload = json.loads(job["payload"])
            if job["kind"] == "Research":
                original = self.read(payload)
                result = research(original)
                with self.connection() as db:
                    db.execute("BEGIN IMMEDIATE")
                    current = self.read(payload, db)
                    if any(current.get(key) != original.get(key) for key in ("website", "website_verified")):
                        raise ValueError("The website changed during research. Run it again using the current site.")
                    self.write(db, payload, dict(current, **result))
                    db.execute("UPDATE job SET state='Done', detail=? WHERE id=?",
                               (result["research_status"], job["id"]))
                return True
            specialty, state_code, city = payload
            taxonomy, code = ICPS[specialty]
            records = fetch_npi(taxonomy, state_code, city or None, strict=True)
            rows = (parse_record(record, specialty, code) for record in records)
            added, updated = self.import_rows((row for row in rows if row), campaign_id=job["campaign_id"])
            detail = f"{added} added, {updated} matched"
        except Exception as error:
            state, detail = "Failed", str(error)[:400]
        with self.connection() as db:
            db.execute("UPDATE job SET state=?, detail=? WHERE id=?", (state, detail, job["id"]))
        return True


def yes(value):
    return str(value).strip().casefold() in {"yes", "y", "true", "1"}
