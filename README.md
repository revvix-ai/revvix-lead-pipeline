# Healthcare Lead Pipeline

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
