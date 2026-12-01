"""Run the Revvix browser workspace on this computer."""

import csv
import io
import json
import re
import secrets
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import outreach
import workspace_backup as backup
from config import ICPS
from workspace_store import Store, public_url, yes
from workspace_mail import Outbox

ROOT = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(32)
PORT = 8765
OPPORTUNITIES = outreach.catalog()
NAV = {
    "review": "Review Queue",
    "leads": "Organizations",
    "campaigns": "Campaigns",
    "outreach": "Outreach",
    "analytics": "Analytics",
    "settings": "Settings",
}


def h(value):
    return escape(str(value or ""), quote=True)


def link(url, label=None):
    return (
        f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer">{h(label or url)}</a>'
        if public_url(url)
        else ""
    )


def field(label, name, value="", kind="text"):
    return f'<label>{h(label)}<input name="{name}" type="{kind}" value="{h(value)}"></label>'


def area(label, name, value="", rows=4):
    return f'<label>{h(label)}<textarea name="{name}" rows="{rows}">{h(value)}</textarea></label>'


def select(label, name, options, current=""):
    items = "".join(
        f'<option value="{h(key)}" {"selected" if str(key) == str(current) else ""}>'
        f"{h(value)}</option>"
        for key, value in options
    )
    return f'<label>{h(label)}<select name="{name}">{items}</select></label>'


def form(action, fields, label, lead_id="", secondary=False, confirm=""):
    style = ' class="secondary"' if secondary else ""
    confirmation = f' data-confirm="{h(confirm)}"' if confirm else ""
    return (
        f'<form method="post"{confirmation}><input type="hidden" name="token" value="{TOKEN}">'
        f'<input type="hidden" name="action" value="{action}">'
        f'<input type="hidden" name="id" value="{lead_id}">{fields}'
        f"<button{style}>{h(label)}</button></form>"
    )


def status(row):
    if yes(row.get("opted_out")):
        return "Opted out"
    if row.get("contacted_on"):
        return "Contacted"
    if row.get("approval"):
        return "Approved"
    if row.get("draft_body"):
        return "Draft"
    return row.get("research_status") or ("Pilot" if row.get("pilot") else "Unreviewed")


def status_badge(state):
    tone = {
        "Running": "working",
        "Sending": "working",
        "Queued": "waiting",
        "Failed": "error",
        "Bounced": "error",
        "Uncertain": "warning",
        "Held": "warning",
        "Deferred": "warning",
        "Cancelled": "neutral",
        "Done": "success",
        "Accepted": "success",
        "Approved": "success",
        "Contacted": "success",
    }.get(state, "neutral")
    spinner = (
        '<span class="spinner" aria-hidden="true"></span>' if tone == "working" else ""
    )
    return f'<span class="badge badge-{tone}" data-state="{h(state)}">{spinner}{h(state)}</span>'


def eligible(row, mode):
    if mode == "missing":
        return not row.get("website") and not row.get("proposed_website")
    if mode == "verified":
        return bool(row.get("website_verified"))
    return True


def list_page(section, rows, query, selected=None, members=None):
    search, specialty = query.get("q", ""), query.get("specialty", "")
    page = max(1, int(query.get("page", "1")))
    campaign = query.get("campaign", "")
    if campaign:
        rows = [(i, r) for i, r in rows if (members or {}).get(i, "") == campaign]
    if section == "review":
        rows = [
            (i, r)
            for i, r in rows
            if not yes(r.get("opted_out"))
            and not r.get("contacted_on")
            and (
                r.get("pilot")
                or r.get("proposed_website")
                or r.get("website_verified")
                or r.get("draft_body")
            )
        ]
    elif section == "outreach":
        rows = [
            (i, r)
            for i, r in rows
            if r.get("pilot")
            or r.get("contacted_on")
            or r.get("approval")
            or yes(r.get("opted_out"))
        ]
    rows = [
        (i, r)
        for i, r in rows
        if (not specialty or r.get("icp") == specialty)
        and (
            not search
            or search.casefold()
            in " ".join(
                r.get(k, "") for k in ("name", "city", "email", "npi")
            ).casefold()
        )
    ]
    scope = (
        f'<p>Campaign · {h(campaign)} · <a href="/?view={section}">Clear campaign</a></p>'
        if campaign
        else ""
    )
    filters = (
        f'{scope}<form method="get" class="filters"><input type="hidden" name="view" value="{section}">'
        f'<input type="hidden" name="campaign" value="{h(campaign)}">'
        f'{field("Search", "q", search)}{select("Specialty", "specialty", [("", "All specialties"), *((k, k) for k in ICPS)], specialty)}'
        '<button class="secondary">Filter</button></form>'
    )
    base = f"/?view={section}&amp;q={quote(search)}&amp;specialty={quote(specialty)}&amp;campaign={quote(campaign)}"
    start = (page - 1) * 30
    items = []
    for lead_id, row in rows[start : start + 30]:
        state = status(row)
        active = ' class="active" aria-current="true"' if selected == lead_id else ""
        location = ", ".join(filter(None, (row.get("city"), row.get("state"))))
        items.append(
            f'<a{active} href="{base}&amp;page={page}&amp;id={lead_id}">'
            f'<strong>{h(row["name"])}</strong><small>{h(row.get("icp"))} · {h(location)}</small>'
            f"{status_badge(state)}</a>"
        )
    pages = f'<a href="{base}&amp;page={page - 1}">Previous</a>' if page > 1 else ""
    if start + 30 < len(rows):
        pages += f'<a href="{base}&amp;page={page + 1}">Next</a>'
    return (
        f'<section class="queue"><h2 data-live="organization-count">{len(rows):,} organizations</h2>{filters}'
        f'<div data-live="organizations"><div class="queue-items">{"".join(items) or "<p>No organizations match these filters.</p>"}</div>'
        f'<div class="pager">{pages}</div></div></section>'
    )


def details(lead_id, row, outbox=None):
    site = row.get("website", "")
    proposed = row.get("proposed_website", "")
    contact = row.get("contact_candidate") or {}
    report = row.get("report") or {}
    evidence = "".join(
        f'<article class="evidence"><strong>{item["number"]:02d} · {h(OPPORTUNITIES[item["number"]])}</strong>'
        f'<blockquote>{h(item["excerpt"])}</blockquote>{link(item["url"], "Open evidence")}</article>'
        for item in report.get("evidence", [])
    )
    routes = "".join(f"<li>{link(url)}</li>" for url in report.get("routes", []))
    errors = "".join(f"<li>{h(error)}</li>" for error in report.get("errors", []))
    website_label = (
        "Confirmed website" if row.get("website_verified") else "Website to check"
    )
    site_fields = field("Website URL", "website", site or proposed, "url")
    site_help = h(row.get("website_title")) if proposed else ""
    identity = " · ".join(
        str(v)
        for v in (
            row.get("address"),
            row.get("city"),
            row.get("state"),
            row.get("phone"),
        )
        if v
    )
    website_box = (
        f"<h2>Website and contact</h2><p>{h(identity)}</p><p>{website_label} · "
        f'{link(site or proposed) or "No match yet"}</p><p>{site_help}</p>'
        + form("website", site_fields, "Confirm website", lead_id)
        + (
            form("reject_website", "", "Reject candidate", lead_id, True)
            if proposed
            else ""
        )
        + form("research", "", "Run research", lead_id, True)
    )
    contact_fields = (
        field(
            "Email to use", "email", contact.get("email") or row.get("email"), "email"
        )
        + field(
            "Email source URL",
            "email_found_on",
            (
                contact.get("email_found_on")
                if contact.get("email")
                else row.get("email_found_on")
            ),
            "url",
        )
        + field(
            "Contact form URL",
            "contact_form_url",
            contact.get("contact_form_url") or row.get("contact_form_url"),
            "url",
        )
    )
    research = (
        f'<section class="panel">{website_box}<hr><p>{h(contact.get("email_status") or row.get("email_status"))} '
        f'{link(contact.get("email_found_on") or row.get("email_found_on"), "Open email source")}</p>'
        f'{form("contact", contact_fields, "Save contact", lead_id)}'
        f'<hr><h2>Opportunity evidence</h2><p>{h(row.get("research_status"))}</p>'
        f'{evidence or "<p>No matching public evidence recorded. You can choose an opportunity for discovery.</p>"}'
        f"<ul>{routes}</ul><ul>{errors}</ul></section>"
    )
    draft_fields = select(
        "Opportunity",
        "opportunity",
        [("none", "None"), *OPPORTUNITIES.items()],
        row.get("opportunity") or "none",
    ) + area("Verified observation (optional)", "observation", row.get("observation"))
    editor = (
        field(
            "Draft recipient",
            "recipient",
            row.get("draft_recipient") or row.get("email"),
            "email",
        )
        + field("Subject", "subject", row.get("draft_subject"))
        + area("Email body", "body", row.get("draft_body"), 10)
    )
    if row.get("draft_body"):
        editor += '<label class="check"><input type="checkbox" name="approve" value="yes"> Approve this draft</label>'
    send = ""
    approved = row.get("approval")
    account = outbox.account() if outbox else {}
    if (
        approved
        and account
        and not row.get("contacted_on")
        and not yes(row.get("opted_out"))
    ):
        send_fields = (
            f'<input type="hidden" name="sender" value="{h(account["sender"])}">'
            f'<input type="hidden" name="approved" value="{h(json.dumps(approved, sort_keys=True))}">'
            f'<p>From <strong>{h(account["sender"])}</strong> to <strong>{h(approved["recipient"])}</strong></p>'
            f'<p>Approved subject · {h(approved["subject"])}</p>'
        )
        send = form(
            "send_mail",
            send_fields,
            "Queue approved email",
            lead_id,
            confirm=f'Queue the approved email to {approved["recipient"]}?',
        )
    tracked = (
        select(
            "Channel",
            "channel",
            [(v, v.title()) for v in ("email", "phone", "form")],
            row.get("channel"),
        )
        + field("Contacted on", "contacted_on", row.get("contacted_on"))
        + area("Notes", "notes", row.get("notes"))
    )
    for key in ("reached", "replied", "interested", "opted_out"):
        checked = "checked" if yes(row.get(key)) else ""
        tracked += f'<label class="check"><input type="checkbox" name="{key}" value="yes" {checked}> {h(key.replace("_", " ").title())}</label>'
    generate = form(
        "generate",
        draft_fields,
        "Generate draft",
        lead_id,
        confirm="Replace the current saved draft?" if row.get("draft_body") else "",
    )
    return (
        f'<div class="detail" data-live="organization"><header>{status_badge(status(row))}<h2>{h(row["name"])}</h2>'
        f'<p>{h(row.get("icp"))} · {h(row.get("city"))}</p></header>{research}'
        f'<section class="panel"><h2>Draft</h2>{generate}'
        f'{form("draft", editor, "Save draft", lead_id, True)}'
        f'{send}<p>{h(row.get("draft_short"))}</p></section>'
        f'<section class="panel"><h2>Outreach history</h2>{form("track", tracked, "Save outcome", lead_id)}</section>'
        f'{conversation_panel(outbox, lead_id) if outbox else ""}</div>'
    )


def conversation_panel(outbox, lead_id):
    threads = []
    for original, followups, events in outbox.conversation(lead_id):
        replies = "".join(
            f'<article class="evidence"><strong>{h(event["kind"])} · {h(event["sender"])}</strong>'
            f'<p>{h(event["subject"])}</p><pre class="mail-copy">{h(event["excerpt"])}</pre></article>'
            for event in events
        )
        upcoming = "".join(
            f'<p>{status_badge(item["state"])} {h(item["due_at"])} UTC · {h(item["detail"])}</p>'
            for item in followups
        )
        form_fields = field("Send at (UTC)", "due_at", kind="datetime-local") + area(
            "Follow-up message", "body"
        )
        blocked = any(event["kind"] != "Out of office" for event in events)
        pending = any(
            item["state"] in {"Queued", "Sending", "Accepted", "Uncertain", "Bounced"}
            for item in followups
        )
        schedule = (
            form(
                "followup_mail",
                form_fields,
                "Schedule follow-up",
                original["id"],
                confirm=f'Schedule an email to {original["recipient"]} in this conversation?',
            )
            if not (blocked or pending)
            else ""
        )
        threads.append(
            f'<article><h3>{h(original["subject"])}</h3><p>Sent to {h(original["recipient"])}</p>'
            f'<details><summary>View original email</summary><pre class="mail-copy">{h(original["body"])}</pre></details>'
            f'{replies or "<p>No matched replies yet.</p>"}{upcoming}{schedule}</article>'
        )
    return f'<section class="panel"><h2>Email conversations</h2>{"".join(threads) or "<p>Conversations appear after an email is accepted by your mail server.</p>"}</section>'


def campaigns(store):
    types = [(name, name) for name in ICPS]
    name = '<label>Campaign name (optional)<input name="campaign" list="campaign-names" maxlength="100"></label>'
    known = "".join(
        f'<option value="{h(value)}"></option>' for value in store.campaign_names()
    )
    registry = (
        name
        + select("Specialty", "specialty", types)
        + field("State", "state", "TX")
        + field("City (optional)", "city")
    )
    batch = (
        name
        + select("Specialty", "specialty", [("", "All specialties"), *types])
        + select(
            "Research target",
            "mode",
            [
                ("missing", "Retry organizations without websites"),
                ("verified", "Find contacts and evidence on confirmed sites"),
            ],
        )
        + field("Batch size (1–25)", "limit", "25", "number")
    )
    items = "".join(
        f'<tr><td>{job["batch"]}</td><td>{h(job["campaign_name"] or "Unassigned")}</td>'
        f'<td>{h(job["kind"])}</td><td>{status_badge(job["state"])}</td>'
        f'<td>{h(job["detail"])}</td><td>'
        f'{form("retry", "", "Retry", job["id"], True) if job["state"] == "Failed" else ""}</td></tr>'
        for job in store.jobs()
    )
    return (
        f'<datalist id="campaign-names">{known}</datalist>'
        f'<div class="cards"><section class="panel"><h2>Collect organizations</h2>{form("collect", registry, "Search NPI Registry")}</section>'
        f'<section class="panel"><h2>Research a batch</h2>{form("batch", batch, "Queue research")}</section></div>'
        f'<section class="panel" data-live="jobs"><h2>Background jobs</h2>'
        f"<table><thead><tr><th>Batch</th><th>Campaign</th><th>Work</th><th>Status</th><th>Result</th><th></th></tr></thead>"
        f'<tbody>{items or "<tr><td colspan=6>No jobs yet. Queue a registry search or research batch above.</td></tr>"}</tbody></table></section>'
    )


def mailbox_settings(outbox):
    account = outbox.account()
    with outbox.store.connection() as db:
        paused = outbox.paused(db)
        tested = bool(account) and outbox.tested(db, account)
    connection = (
        "Unlocked for this session"
        if outbox.ready()
        else (
            "Locked · enter your password again" if account else "No mailbox configured"
        )
    )
    fields = (
        field("SMTP hostname", "smtp_host", account.get("host"))
        + select(
            "Encryption",
            "smtp_port",
            [("465", "TLS · 465"), ("587", "STARTTLS · 587")],
            account.get("port", 465),
        )
        + field("Sender email", "smtp_sender", account.get("sender"), "email")
        + field("SMTP username", "smtp_user", account.get("username"))
        + field("SMTP password or app password", "smtp_password", kind="password")
    )
    controls = ""
    if account:
        controls = (
            form("test_mail", "", "Send test to my address", secondary=True)
            + form(
                "resume_mail" if paused else "pause_mail",
                "",
                "Resume outreach sending" if paused else "Pause outreach sending",
                secondary=True,
            )
            + form(
                "disconnect_mail",
                "",
                "Disconnect and cancel queued mail",
                secondary=True,
                confirm="Disconnect the mailbox and cancel all queued emails?",
            )
        )
    imap, fresh, sync_message = outbox.inbox.status(account)
    inbox_fields = (
        field("IMAP hostname (TLS · 993)", "imap_host", imap.get("host"))
        + field(
            "IMAP username",
            "imap_user",
            imap.get("username") or account.get("username"),
        )
        + field("IMAP password or app password", "imap_password", kind="password")
    )
    inbox = (
        (
            '<section class="panel"><h2>Reply sync</h2>'
            "<p>Connect the inbox that receives replies to your sending address. Your credential stays in memory for this session.</p>"
            f'{form("configure_inbox", inbox_fields, "Connect and sync inbox")}'
            f'{form("sync_inbox", "", "Sync inbox now", secondary=True) if imap else ""}'
            f'{form("disconnect_inbox", "", "Disconnect inbox", secondary=True) if imap else ""}'
            f'<div data-live="inbox-status"><p>{status_badge("Done" if fresh else "Held")} {h(sync_message)}</p></div></section>'
        )
        if account
        else ""
    )
    return (
        f'<section class="panel"><h2>SMTP mailbox</h2><p>{connection}</p>'
        f'<p>Test {"accepted" if tested else "pending"} · Outreach {"paused" if paused else "enabled"}</p>'
        "<p>Use the SMTP settings from your provider. The password is held in memory for this session.</p>"
        f'{form("configure_mail", fields, "Save and unlock mailbox")}{controls}'
        '<a href="/?view=outreach">View the outbox</a></section>' + inbox
    )


def settings_page(store, outbox=None):
    settings = store.settings()
    identity = field("Sender name", "sender", settings.get("sender") or "Nouman K.")
    import_fields = (
        select(
            "File type",
            "type",
            [("leads", "Master leads"), ("pilot", "Pilot / outreach tracker")],
        )
        + field("Campaign name (optional)", "campaign")
        + area("Paste CSV, including the header row", "csv", rows=7)
    )
    return (
        f'<div class="settings-stack"><div class="cards"><section class="panel"><h2>Sender identity</h2>{form("settings", identity, "Save settings")}'
        "<p>Used in generated drafts.</p></section>"
        f'<section class="panel"><h2>Import or export</h2>{form("import", import_fields, "Merge CSV")}'
        "<p>Imports fill gaps and retain existing edits. Opt-outs from pilot files are applied immediately.</p>"
        '<a href="/export">Export organizations and outreach</a></section></div>'
        + ((mailbox_settings(outbox) + mailbox_health(outbox)) if outbox else "")
        + backup_panel(store)
        + "</div>"
    )


def mailbox_health(outbox):
    health = outbox.health()
    test, last = health["test"], health["last"]
    smtp = (
        ("Unlocked" if health["unlocked"] else "Locked")
        if health["account"]
        else "Not configured"
    )
    test_label = test["state"] if test else "No test sent"
    last_label = (
        f'{last["state"]} · {last["finished_at"] or last["created_at"]} UTC · {last["detail"]}'
        if last
        else "No delivery result recorded"
    )
    sync = (
        f'{health["inbox_last_success"]} UTC'
        if health["inbox_last_success"]
        else "No completed sync this session"
    )
    return (
        '<section class="panel" data-live="mailbox-health">'
        "<h2>Mailbox health</h2>"
        '<dl class="mailbox-health-grid">'
        f"<dt>SMTP session</dt><dd>{smtp}</dd>"
        f'<dt>Outreach sending</dt><dd>{"Paused" if health["paused"] else "Enabled"}</dd>'
        f"<dt>Latest mailbox test</dt><dd>{h(test_label)}</dd>"
        f"<dt>Latest delivery result</dt><dd>{h(last_label)}</dd>"
        f'<dt>Inbox sync</dt><dd>{h(health["inbox_detail"])}</dd>'
        f"<dt>Last completed inbox sync</dt><dd>{h(sync)}</dd>"
        f'<dt>Scheduled follow-ups</dt><dd>{"Inbox check available" if health["inbox_fresh"] else "Held until inbox sync completes"}</dd>'
        "</dl></section>"
    )


def backup_panel(store):
    restored = store.settings().get("restored_at")
    pending = backup.staged_path(store).exists()
    upload = '<label>Workspace backup<input name="backup_file" type="file" accept=".sqlite3,.db" required></label>'
    staged = (
        (
            f'<p role="status">Restore staged. Restart Revvix to apply it.</p>'
            f'{form("cancel_restore", "", "Cancel staged restore", secondary=True)}'
        )
        if pending
        else ""
    )
    history = f"<p>Last restored {h(restored)}.</p>" if restored else ""
    return (
        '<section class="panel"><h2>Backup and restore</h2><p><a href="/backup">Download workspace backup</a></p>'
        "<p>The backup includes lead records, drafts, mail history, replies, and opt-outs. Store it privately.</p>"
        f"{history}{staged}"
        "<p>A staged restore replaces workspace records on restart. Revvix makes a safety copy first and pauses mail.</p>"
        f'{form("restore_backup", upload, "Stage restore", confirm="Stage this backup to replace the workspace at the next restart?")}'
        "</section>"
    )


def outbox_panel(outbox):
    messages = []
    _, fresh, sync_message = outbox.inbox.status(outbox.account())
    for item in outbox.history():
        cancel = (
            form("cancel_mail", "", "Cancel", item["id"], True)
            if item["state"] in {"Queued", "Deferred"}
            else ""
        )
        state = (
            "Held"
            if item["kind"] == "Follow-up" and item["state"] == "Queued" and not fresh
            else item["state"]
        )
        due = (
            f'<br><small>Due {h(item["due_at"])} UTC</small>' if item["due_at"] else ""
        )
        messages.append(
            f'<tr><td>{h(item["kind"])}</td><td>{h(item["recipient"])}</td><td>{h(item["subject"])}</td>'
            f'<td>{status_badge(state)}{due}<br>{h(item["detail"])}'
            f'<br><small>{h(item["message_id"])}</small></td><td>{cancel}</td></tr>'
        )
    content = (
        (
            f"<table><thead><tr><th>Type</th><th>To</th><th>Subject</th><th>Delivery</th><th>Action</th></tr>"
            f'</thead><tbody>{"".join(messages)}</tbody></table>'
        )
        if messages
        else "<p>No messages queued yet.</p>"
    )
    replies = "".join(
        f'<li><a href="/?view=outreach&amp;id={item["lead_id"]}">{h(item["subject"] or item["recipient"])}</a> '
        f'· {h(item["kind"])} · {h(item["sender"])}</li>'
        for item in outbox.recent_replies()
    )
    return (
        '<section class="panel" data-live="outbox"><h2>Outbox</h2>'
        '<p><a href="/?view=settings">Mailbox settings</a></p>'
        f"<p>{h(sync_message)}</p>"
        f"{content}<h2>Recent inbox activity</h2>"
        f'{f"<ul>{replies}</ul>" if replies else "<p>No matched inbox activity yet.</p>"}</section>'
    )


def mutate_mail(outbox, data):
    action = data["action"]
    if action == "configure_inbox":
        outbox.inbox.configure(
            outbox.account(),
            data.get("imap_host", ""),
            data.get("imap_user", ""),
            data.get("imap_password", ""),
        )
        return "settings", "Inbox connection saved. Sync requested."
    if action == "sync_inbox":
        outbox.inbox.requested.set()
        return "settings", "Inbox sync requested."
    if action == "disconnect_inbox":
        outbox.inbox.disconnect()
        return "settings", "Inbox disconnected. Scheduled follow-ups are held."
    if action == "followup_mail":
        outbox.schedule(int(data["id"]), data.get("due_at", ""), data.get("body", ""))
        return "outreach", "Follow-up scheduled."
    if action == "configure_mail":
        outbox.configure(data)
        return "settings", "Mailbox unlocked for this session."
    if action == "disconnect_mail":
        outbox.disconnect()
        return "settings", "Mailbox disconnected. Queued mail was cancelled."
    if action in {"pause_mail", "resume_mail"}:
        paused = action == "pause_mail"
        outbox.store.save_settings({"mail_paused": "yes" if paused else "no"})
        return "settings", (
            "Outreach sending paused." if paused else "Outreach sending enabled."
        )
    if action == "cancel_mail":
        outbox.cancel(int(data["id"]))
        return "outreach", "Cancellation requested for queued mail."
    if action == "test_mail":
        outbox.queue()
    else:
        outbox.queue(int(data["id"]), data.get("sender", ""), data.get("approved", ""))
    return "outreach", "Email queued. Refresh the outbox to see the delivery result."


def analytics(rows, store=None):
    values = [row for _, row in rows]
    measures = {
        "Organizations": len(values),
        "Confirmed websites": sum(bool(row.get("website_verified")) for row in values),
        "Email addresses": sum(bool(row.get("email")) for row in values),
        "Contacted": sum(bool(row.get("contacted_on")) for row in values),
        "Replies": sum(yes(row.get("replied")) for row in values),
        "Interested": sum(yes(row.get("interested")) for row in values),
    }
    cards = "".join(
        f'<article class="metric"><span>{label}</span><strong>{value:,}</strong></article>'
        for label, value in measures.items()
    )
    breakdown = ""
    for specialty in ICPS:
        group = [
            row
            for row in values
            if row.get("icp") == specialty and row.get("contacted_on")
        ]
        replies = sum(yes(row.get("replied")) for row in group)
        rate = f"{replies / len(group):.0%}" if group else "—"
        breakdown += f"<tr><td>{h(specialty)}</td><td>{len(group)}</td><td>{replies}</td><td>{rate}</td></tr>"
    return (
        f'<div class="metrics">{cards}</div><section class="panel"><h2>Results by specialty</h2>'
        f"<table><thead><tr><th>Specialty</th><th>Contacted</th><th>Replies</th><th>Reply rate</th></tr></thead>"
        f"<tbody>{breakdown}</tbody></table></section>"
        + (campaign_report(store, rows) if store else "")
    )


def campaign_report(store, rows):
    members = store.campaign_members()
    groups = {name: [] for name in store.campaign_names()}
    unassigned = []
    for lead_id, row in rows:
        groups.get(members.get(lead_id), unassigned).append(row)
    lines = []
    for name, leads in [*groups.items(), (None, unassigned)]:
        label = (
            f'<a href="/?view=leads&amp;campaign={quote(name)}">{h(name)}</a>'
            if name
            else "Unassigned"
        )
        contacted = [lead for lead in leads if lead.get("contacted_on")]
        replied = sum(yes(lead.get("replied")) for lead in contacted)
        rate = f"{replied / len(contacted):.0%}" if contacted else "—"
        counts = (
            len(leads),
            sum(bool(lead.get("website_verified")) for lead in leads),
            sum(bool(lead.get("email")) for lead in leads),
            len(contacted),
            replied,
            sum(yes(lead.get("interested")) for lead in contacted),
            rate,
        )
        lines.append(
            f'<tr><th scope="row">{label}</th>{"".join(f"<td>{count}</td>" for count in counts)}</tr>'
        )
    return (
        '<section class="panel"><h2>Results by campaign</h2>'
        "<p>An organization counts toward its first named campaign. Reply rate uses contacted organizations.</p>"
        "<table><thead><tr><th>Campaign</th><th>Organizations</th><th>Confirmed sites</th><th>Emails</th>"
        "<th>Contacted</th><th>Replies</th><th>Interested</th><th>Reply rate</th></tr></thead>"
        f'<tbody>{"".join(lines)}</tbody></table></section>'
    )


def render(section, body, notice, error=False):
    nav = "".join(
        f'<a href="/?view={key}" {"aria-current=page" if key == section else ""}>{title}</a>'
        for key, title in NAV.items()
    )
    tone = "notice-error" if error else ""
    role = "alert" if error else "status"
    flash = (
        f'<p class="notice {tone}" role="{role}" data-feedback>{h(notice)}</p>'
        if notice
        else ""
    )
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{NAV[section]} · Revvix</title><link rel="stylesheet" href="/workspace.css">'
        '<script src="/workspace.js" defer></script><body>'
        '<a class="skip-link" href="#main">Skip to content</a>'
        '<aside class="sidebar"><a class="brand" href="/">Revvix<span>Outreach workspace</span></a>'
        f'<nav aria-label="Workspace">{nav}</nav></aside><main id="main" tabindex="-1">'
        f'<h1>{NAV[section]}</h1>{flash}<div id="interaction-feedback"></div>'
        '<div class="live-toolbar" hidden><span id="refresh-state"></span>'
        '<button class="secondary" type="button" id="refresh-now">Refresh now</button>'
        '<button class="secondary" type="button" id="refresh-toggle" aria-pressed="false">Pause auto-refresh</button></div>'
        '<p class="sr-only" id="live-announcement" role="status"></p>'
        f"{body}</main></body></html>"
    )


def mutate(store, data):
    action = data.get("action")
    lead_id = int(data.get("id") or 0)
    if action in {"collect", "batch", "retry"}:
        if action == "collect":
            specialty, region = data["specialty"], data["state"].upper()
            if specialty not in ICPS or not re.fullmatch(r"[A-Z]{2}", region):
                raise ValueError("Choose a specialty and a two-letter state code.")
            store.enqueue(
                "Registry",
                [(specialty, region, data.get("city", ""))],
                data.get("campaign", ""),
            )
        elif action == "batch":
            limit = int(data["limit"])
            if not 1 <= limit <= 25 or data["mode"] not in {"missing", "verified"}:
                raise ValueError(
                    "Choose a research target and a batch size between 1 and 25."
                )
            with store.connection() as db:
                attempted = {
                    json.loads(r[0]): r[1]
                    for r in db.execute(
                        "SELECT payload,state FROM job WHERE kind='Research' ORDER BY id"
                    )
                }
            campaign = data.get("campaign", "").strip()
            members = store.campaign_members() if campaign else {}
            queue = [
                i
                for i, row in store.rows()
                if eligible(row, data["mode"])
                and (not data["specialty"] or row.get("icp") == data["specialty"])
                and (i not in members or members[i].casefold() == campaign.casefold())
                and not yes(row.get("opted_out"))
                and attempted.get(i) not in {"Queued", "Running"}
                and (
                    attempted.get(i) != "Done"
                    or (data["mode"] == "verified" and not row.get("report"))
                )
            ]
            store.enqueue("Research", queue[:limit], campaign)
            return "campaigns", f"Queued {len(queue[:limit])} organizations."
        else:
            with store.connection() as db:
                db.execute(
                    "UPDATE job SET state='Queued', detail='' WHERE id=? AND state='Failed'",
                    (lead_id,),
                )
        return "campaigns", "Job queued."
    if action == "settings":
        store.save_settings({"sender": data.get("sender", "").strip() or "Nouman K."})
        return "settings", "Sender settings saved."
    if action == "import":
        added, matched = store.import_text(
            data.get("csv", ""), data.get("type") == "pilot", data.get("campaign", "")
        )
        return (
            "settings",
            f"Imported {added} new records and matched {matched} existing records.",
        )
    if action == "research":
        store.read(lead_id)
        store.enqueue("Research", [lead_id])
        return "campaigns", "Research queued."

    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = store.read(lead_id, db)
        if action == "website":
            website = data.get("website", "")
            if not public_url(website):
                raise ValueError("Enter a full HTTP or HTTPS website URL.")
            if website != row.get("website"):
                row.update(
                    report={},
                    contact_candidate={},
                    approval={},
                    email="",
                    email_status="",
                    email_found_on="",
                    contact_form_url="",
                )
            row.update(
                website=website,
                website_verified=True,
                proposed_website="",
                research_status="Website confirmed",
            )
        elif action == "reject_website":
            proposed = row.get("proposed_website")
            if proposed:
                rejected = row.get("rejected_websites", [])
                row.update(
                    proposed_website="",
                    research_status="Website candidate rejected",
                    rejected_websites=[*rejected, proposed],
                )
        elif action == "contact":
            for key in ("email_found_on", "contact_form_url"):
                if data.get(key) and not public_url(data[key]):
                    raise ValueError(
                        "Contact source links must be full HTTP or HTTPS URLs."
                    )
            row.update(
                {
                    key: data.get(key, "")
                    for key in ("email", "email_found_on", "contact_form_url")
                }
            )
            row.update(contact_candidate={}, approval={})
        elif action == "generate":
            number = (
                "none" if data["opportunity"] == "none" else int(data["opportunity"])
            )
            if number != "none" and number not in OPPORTUNITIES:
                raise ValueError("Select a valid opportunity.")
            settings = store.settings()
            observation = "" if number == "none" else data.get("observation", "")
            subject, body, short = outreach.compose(
                number,
                row["name"],
                observation,
                settings.get("sender") or "Nouman K.",
                icp=row.get("icp"),
            )
            row.update(
                opportunity=number,
                observation=observation,
                draft_subject=subject,
                draft_body=body,
                draft_short=short,
                draft_recipient=row.get("email", ""),
                approval={},
            )
        elif action == "draft":
            recipient = data.get("recipient", "").strip()
            subject, body = data.get("subject", ""), data.get("body", "")
            approval = {}
            if yes(data.get("approve")):
                if not all((recipient, subject, body)):
                    raise ValueError(
                        "An approved draft needs a recipient, subject, and body."
                    )
                if yes(row.get("opted_out")):
                    raise ValueError("This organization has opted out.")
                for saved in db.execute("SELECT data FROM lead"):
                    other = json.loads(saved[0])
                    if yes(other.get("opted_out")) and recipient.casefold() in {
                        other.get(k, "").casefold()
                        for k in ("email", "draft_recipient")
                    }:
                        raise ValueError("This recipient has opted out.")
                approval = {"recipient": recipient, "subject": subject, "body": body}
            row.update(
                draft_recipient=recipient,
                draft_subject=subject,
                draft_body=body,
                approval=approval,
            )
        elif action == "track":
            previous_opt_out = yes(row.get("opted_out"))
            row.update(
                {
                    key: data.get(key, "")
                    for key in (
                        "channel",
                        "contacted_on",
                        "notes",
                        "reached",
                        "replied",
                        "interested",
                        "opted_out",
                    )
                }
            )
            if previous_opt_out or yes(row["opted_out"]):
                row.update(opted_out="Yes", approval={})
        else:
            raise ValueError("Unknown action.")
        store.write(db, lead_id, row)
        db.execute(
            "INSERT INTO activity(lead_id,kind,payload) VALUES(?,?,?)",
            (
                lead_id,
                action,
                json.dumps({k: v for k, v in data.items() if k != "token"}),
            ),
        )
    return f"review&id={lead_id}", "Saved."


class Handler(BaseHTTPRequestHandler):
    @property
    def store(self):
        return self.server.store

    def send_content(
        self, content, kind="text/html; charset=utf-8", code=200, filename=None
    ):
        payload = content.encode("utf-8") if isinstance(content, str) else content
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def local_request(self):
        if self.headers.get("Host") not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}:
            self.send_error(403)
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        url = urlsplit(self.path)
        if url.path == "/workspace.css":
            return self.send_content(
                (ROOT / "workspace.css").read_text(), "text/css; charset=utf-8"
            )
        if url.path == "/workspace.js":
            return self.send_content(
                (ROOT / "workspace.js").read_text(), "text/javascript; charset=utf-8"
            )
        if url.path == "/backup":
            return self.send_content(
                backup.download(self.store),
                "application/vnd.sqlite3",
                filename="revvix-workspace.sqlite3",
            )
        if url.path == "/export":
            rows = [r for _, r in self.store.rows()]
            keys = sorted({key for row in rows for key in row})
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=keys)
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: (
                            "'" + v
                            if isinstance(v, str)
                            and v.lstrip().startswith(("=", "+", "-", "@"))
                            else v
                        )
                        for k, v in row.items()
                    }
                )
            return self.send_content(output.getvalue(), "text/csv; charset=utf-8")
        if url.path != "/":
            return self.send_error(404)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        section = query.get("view", "review")
        if section not in NAV:
            return self.send_error(404)
        notice = query.get("notice", "")
        try:
            if section == "campaigns":
                body = campaigns(self.store)
            elif section == "settings":
                body = settings_page(self.store, self.server.outbox)
            else:
                rows = self.store.rows()
                if section == "analytics":
                    body = analytics(rows, self.store)
                else:
                    selected = int(query["id"]) if "id" in query else None
                    members = (
                        self.store.campaign_members() if query.get("campaign") else None
                    )
                    queue = list_page(section, rows, query, selected, members)
                    record = (
                        details(selected, self.store.read(selected), self.server.outbox)
                        if selected
                        else '<section class="empty"><h2>Choose an organization</h2><p>Review its website, evidence, draft, and outreach history here.</p></section>'
                    )
                    body = f'<div class="split">{queue}{record}</div>'
                    if section == "outreach":
                        body = outbox_panel(self.server.outbox) + body
        except ValueError as error:
            return self.send_content(
                render(section, "", str(error), error=True), code=400
            )
        self.send_content(render(section, body, notice))

    def do_POST(self):
        if not self.local_request():
            return
        interactive = self.headers.get("Accept") == "application/json"
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path == "/restore":
                if not secrets.compare_digest(
                    self.headers.get("X-CSRF-Token", ""), TOKEN
                ):
                    return self.send_error(403)
                if not 0 < size <= backup.MAX_BACKUP_BYTES:
                    raise ValueError("Choose a Revvix backup up to 64 MB.")
                totals = backup.stage(self.store, self.rfile.read(size))
                notice = (
                    f'Restore staged with {totals["lead"]:,} organizations, {totals["outbound"]:,} outbox entries, '
                    f'and {totals["inbox_event"]:,} inbox events. Restart Revvix to apply it.'
                )
                return self.send_content(
                    json.dumps({"location": f"/?view=settings&notice={quote(notice)}"}),
                    "application/json",
                )
            if not 0 < size <= 8_000_000:
                return self.send_error(413)
            data = {
                key: values[0]
                for key, values in parse_qs(
                    self.rfile.read(size).decode(), keep_blank_values=True
                ).items()
            }
            if not secrets.compare_digest(data.get("token", ""), TOKEN):
                return self.send_error(403)
            if data.get("action") == "cancel_restore":
                backup.staged_path(self.store).unlink(missing_ok=True)
                target, notice = "settings", "Staged restore cancelled."
            elif data.get("action") == "restore_backup":
                raise ValueError("Enable JavaScript to upload a workspace backup.")
            elif data.get("action") in {
                "configure_mail",
                "disconnect_mail",
                "pause_mail",
                "resume_mail",
                "cancel_mail",
                "test_mail",
                "send_mail",
                "configure_inbox",
                "disconnect_inbox",
                "sync_inbox",
                "followup_mail",
            }:
                target, notice = mutate_mail(self.server.outbox, data)
            else:
                target, notice = mutate(self.store, data)
        except (ValueError, KeyError) as error:
            if interactive:
                return self.send_content(
                    json.dumps({"error": str(error)}), "application/json", code=400
                )
            return self.send_content(
                render(
                    "review",
                    '<p><a href="/">Return to review</a></p>',
                    str(error),
                    error=True,
                ),
                code=400,
            )
        location = f"/?view={target}&notice={quote(notice)}"
        if interactive:
            return self.send_content(
                json.dumps({"location": location}), "application/json"
            )
        self.send_response(303)
        self.send_header("Location", location)
        self.end_headers()


def main():
    local = ROOT / ".revvix"
    local.mkdir(exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        store = Store(local / "workspace.sqlite3")
        backup.apply_pending(store)
        store.setup()
        if not store.settings().get("initialized"):
            for filename, pilot in (("leads.csv", False), ("pilot.csv", True)):
                path = ROOT / filename
                if path.exists():
                    store.import_text(path.read_text(encoding="utf-8"), pilot)
            store.save_settings({"initialized": "yes"})
        server.store = store
        outbox = server.outbox = Outbox(store)
        outbox.setup()
        stop = threading.Event()

        def worker():
            while not stop.is_set():
                if not store.run_job():
                    stop.wait(1)

        threading.Thread(target=worker, daemon=True).start()

        def mail_worker():
            while not stop.is_set():
                if not outbox.run_once():
                    stop.wait(1)

        threading.Thread(target=mail_worker, daemon=True).start()

        def inbox_worker():
            from workspace_inbox import SYNC_INTERVAL

            while not stop.is_set():
                outbox.inbox.requested.clear()
                outbox.inbox.sync(outbox.account())
                outbox.inbox.requested.wait(SYNC_INTERVAL)

        threading.Thread(target=inbox_worker, daemon=True).start()
        print(f"Revvix workspace: http://127.0.0.1:{PORT}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            stop.set()


if __name__ == "__main__":
    main()
