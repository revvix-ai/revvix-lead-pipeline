# Healthcare Lead Pipeline

## Local outreach workspace

The jobs, outbox, and organization views refresh in the background. Use **Pause auto-refresh** or **Refresh now** to control updates. The workspace holds changes to a panel while you’re editing or focused there, and keeps your inputs when a form submission returns an error.

With dependencies installed, run `venv/bin/python workspace.py` and open **http://127.0.0.1:8765**. On first launch the app reads the existing lead and pilot CSVs into `.revvix/workspace.sqlite3`. If you tracked outreach separately, merge your latest pilot CSV under **Settings** before reviewing drafts. Imports fill blank fields and apply opt-outs. Review any conflicting activity dates or notes in the organization record.

Use **Campaigns** to search the registry or queue website research. Confirm candidate sites in **Review Queue**, then run contact and evidence research. Pick an opportunity and generate, edit, and approve a draft. **Outreach** shows message delivery and recorded outcomes. **Analytics** summarizes recorded results. Job progress appears under **Campaigns** and unfinished research resumes when you reopen the app.

### Send an approved email

1. In **Settings**, enter your provider's SMTP hostname, port, sender address, username, and SMTP credential. The app supports SMTP authentication over TLS on port 465 or STARTTLS on port 587. It keeps the password in memory. Unlock the mailbox again after a restart.
2. Click **Send test to my address** and check the **Outbox** under **Outreach**. Verify the test arrived in your own inbox. When ready, enable outreach sending in **Settings**.
3. Open the clinic's draft, fill in the signature, review the recipient and content, check **Approve this draft**, and save. Click **Queue approved email** after confirming the displayed sender and recipient.
4. Use the outbox to cancel queued messages or check the delivery result. **Accepted** means the SMTP server took the message and the workspace recorded the contact date. If the state is **Uncertain**, check your provider using the shown Message-ID. The app blocks another send to that recipient while the outcome is uncertain. Pausing stops queued outreach and the app also checks the pause before SMTP submission.

### Sync replies and schedule a follow-up

1. In **Settings → Reply sync**, enter the IMAP hostname, username, and credential for the inbox that receives replies to your sending address. Revvix connects to IMAP over TLS on port 993. Click **Connect and sync inbox** and check the sync status. Unlock both mail connections again after restarting the app.
2. Open **Outreach → Recent inbox activity** and select a message to see the original email and matched replies on the organization record. Revvix matches message headers to mail it sent. When a recent message has only an address match, it shows **Review needed** and stops the follow-up pending review.
3. On an accepted email’s conversation, enter the follow-up text and a future **UTC** date and time. The **Outbox** shows the due time and delivery status. Follow-ups use the original message’s thread headers.
4. Replies, opt-outs, and bounce notices stop follow-ups. An out-of-office message defers the follow-up. Open the conversation to set a new time if appropriate. A follow-up stays held when inbox sync is stale or disconnected. Revvix checks the inbox again before submitting a due follow-up.

Keep the local workspace running with both mail connections unlocked when a follow-up is due. Inbox sync reads the Inbox folder with a read-only IMAP connection. It checks every 20 seconds and holds scheduled sending when the last completed sync is more than 60 seconds old.

### Reports and recovery

- Give a registry search, research batch, or CSV import a **Campaign name**. An organization counts toward its first named campaign. **Analytics → Results by campaign** shows website, contact, and outreach results. Select a campaign name to see its organizations. Existing pilot members are attributed to **Pilot**.
- **Settings → Mailbox health** shows the unlocked or locked status, latest SMTP test and delivery outcome, and the last completed inbox sync for the session.
- **Settings → Backup and restore** downloads a consistent SQLite snapshot. To restore, select a Revvix backup file, stage it, and restart the workspace. Revvix saves a `pre-restore-*.sqlite3` safety copy in `.revvix`, pauses outbound mail, and cancels restored queued sends. Reconcile mailbox activity since the backup before resuming outreach.
- SMTP and IMAP app passwords are held in process memory and are absent from backups. Enter the same credentials again after a restart to unlock the saved account settings.

**Working through your pilot?** Use `python outreach.py list` to see 48 business opportunities, `python outreach.py scan URL` to find public evidence candidates for eight of them, and `python outreach.py draft` with an opportunity number and clinic name to generate an email or short message. Add a verified observation when available. See the [step-by-step example](START_HERE.md#turn-a-business-opportunity-into-a-message) and [email and phone scripts](docs/outreach_scripts.md).

This is a first-stage lead sourcing and qualification pipeline for US healthcare organizations.

## 1. Install

```bash
pip install -r requirements.txt
```

## 2. Configure

Edit only `config.py`.

### States

```python
STATES = ["TX"]
```

Multiple states:

```python
STATES = ["TX", "FL", "CA"]
```

### Cities

For a whole state:

```python
CITIES = []
```

For selected cities:

```python
CITIES = [
    ("Austin", "TX"),
    ("Houston", "TX"),
    ("Dallas", "TX"),
]
```

When CITIES is not empty, the city searches are used instead of the whole-state searches.

### ICPs

```python
ICPS = {
    "ABA": ("Behavior Analyst", "103K00000X"),
    "Speech": ("Speech-Language Pathologist", "235Z00000X"),
}
```

Each entry is:

```text
Your label -> NPI taxonomy search name + taxonomy code
```

### Website lookup

```python
FIND_WEBSITES = True
```

Set to `False` if you only want NPI data.

### Output

```python
OUTPUT_FILE = "leads.csv"
```

## 3. Run

```bash
python lead_pipeline.py
```

## What it does

```text
NPI Registry
    ↓
Organizations
    ↓
Primary taxonomy filter
    ↓
Deduplicate by NPI
    ↓
Website discovery
    ↓
Website inspection
    ↓
Basic lead scoring
    ↓
leads.csv
```

## Important

The score is only a FIRST-PASS qualification score. It should not be treated as a final sales score.

The next version can add:

- email discovery
- LinkedIn discovery
- Instagram/Facebook discovery
- website quality analysis
- decision-maker enrichment
- company size
- social activity
- AI personalization
- stronger lead scoring
- CRM export
- outreach status

## 4. Find emails

Run this after `fill_websites.py`. It only reads rows whose `website_status` is "ok",
and skips websites that do not belong to the business (directory sites).

```bash
python find_emails.py 20
python find_emails.py
```

The first command tests the next 20 rows. The second does all of them. Safe to stop
and run again; it continues where it stopped. New columns: `email`, `email_type`,
`other_emails`, `email_found_on`, `contact_form_url`, `email_status`.

## 5. Make the pilot list

```bash
python make_pilot.py
python make_pilot.py results
```

The first command makes `pilot.csv` (email list plus 25 calls per lead type, set by
PILOT_CALLS_PER_ICP in config.py). It never overwrites an existing pilot.csv.
Fill in the tracking columns by hand. The second command prints reply rates per lead type.
