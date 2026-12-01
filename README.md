# Healthcare Lead Pipeline

## Local outreach workspace

With dependencies installed, run `venv/bin/python workspace.py` and open **http://127.0.0.1:8765**. On first launch the app reads the existing lead and pilot CSVs into `.revvix/workspace.sqlite3`. If you tracked outreach separately, merge your latest pilot CSV under **Settings** before reviewing drafts. Imports fill blank fields and apply opt-outs. Review any conflicting activity dates or notes in the organization record.

Use **Campaigns** to search the registry or queue website research. Confirm candidate sites in **Review Queue**, then run contact and evidence research. Pick an opportunity and generate, edit, and approve a draft. Send it from your mailbox and record the outcome in **Outreach**. **Analytics** summarizes recorded results. Job progress appears under **Campaigns** and unfinished work resumes when you reopen the app.

This increment uses a local single-user database. Mailbox connections, in-app sending, reply sync, and scheduled follow-ups are later milestones.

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
