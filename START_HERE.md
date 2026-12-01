# Returning to the Revvix lead project

For the browser workflow, open the [Revvix user guide](docs/USER_GUIDE.md). It covers mailbox setup, lead research, outreach, follow-ups, and what each code module does.

**Start with [pilot.csv](pilot.csv) and the [outreach scripts](docs/outreach_scripts.md).** The research has already produced a list you can work through. You can start reviewing clinics today without running any Python.

## What this project does

Revvix helps healthcare businesses improve booking, intake, and referrals. This project uses the public US National Provider Identifier (NPI) Registry to find organizations, searches for their websites, checks their homepages for possible problems, and looks for published emails and contact forms. You review the findings, contact clinics yourself, and track what you learn.

The current configuration covers Texas and four groups: applied behavior analysis (ABA), speech therapy, occupational therapy, and home health. The files call each target group an `icp`, short for *ideal customer profile*.

## Where to find your leads

A CSV is a plain-text spreadsheet. The first row contains column names. Each following row represents a record.

| File | What you’ll find | When to use it |
|---|---|---|
| [leads.csv](leads.csv) | The master research list. Each row has an organization’s NPI, registry details, and whatever website, score, and contact information the scripts found. | Look up a business, check the source of an email, or choose more prospects. |
| [pilot.csv](pilot.csv) | A smaller contact list with email or phone as the assigned channel and blank columns for outreach tracking. | Pick whom to contact and record what happens. |

At the November 2026 review, the master list held **2,691 organizations**. The scripts found 81 websites, opened 79, recorded an email for 43 organizations, and found a contact form for 12 more without an email. The pilot held **141 contacts**: 41 email rows and 100 phone rows. The pilot filters out organizations such as schools and hospitals, deduplicates the selected email addresses, then samples up to 25 additional phone leads per group. Phone leads may have no website listed.

### Reading a row

- **`owner_name` and `owner_title`** come from the registry’s authorized official record. Read the title before calling someone the owner.
- **`website_confidence`** estimates how well the website matches the organization. Confirm the name and location when you open it. “No website” means the search found no matching site.
- **`signals`, `lead_score`, and `priority`** summarize a homepage inspection. A higher score can reflect a missing mobile viewport, an old copyright year, or no detected booking link or form. Click through the site before using any finding in outreach.
- **`email_found_on`** in the master list points to the page where an address was found. Check it if the address looks unfamiliar. **`contact_form_url`** can give you another way to reach the clinic.

## Use Google Sheets for day-to-day outreach

1. Create a blank Google spreadsheet named **Revvix Outreach Pilot**.
2. Open **File → Import → Upload**, choose `pilot.csv`, and insert it as a new sheet. If offered automatic conversion of text to numbers and dates, turn it off to preserve phone numbers as written.
3. Freeze the first row and create a filter. For a manageable first batch, select `channel = email` and `icp = ABA`. The reviewed pilot had 28 such rows. Pick five to review.
4. Track your work in that sheet. You can import `leads.csv` as a separate reference tab later if you want the full research details.

Importing creates a copy. Edits in Sheets do not sync to the project folder. To use the Python results report later, select the outreach tab in Sheets, download it as CSV, back up the local `pilot.csv`, and put the downloaded copy in the project folder under that filename. Keep the original column headers so the report can read them.

## Work through one clinic

1. **Check prior contact.** Look at the tracking columns and any earlier outreach records. At the review, the local pilot had no dates recorded. Fill in any earlier contacts you remember and skip anyone marked `opted_out`.
2. **Verify the clinic and the observation.** Check the name, location, and contact details. If the script flagged missing online intake, try the homepage menu, appointments page, and referral page. Mark `checked_by_hand` after reviewing.
3. **Make contact.** Use the [email or phone script](docs/outreach_scripts.md). Mention one observation you confirmed. For a phone lead with little website information, ask how new families or referring offices currently get started.
4. **Log the outcome.** Enter `contacted_on` when you actually send or call. Use `reached`, `replied`, `interested`, and `notes` as you learn more. Record opt-outs in `opted_out` and stop contacting those leads. The scripts include one follow-up for an unanswered email.
5. **Compare results.** After working through a batch, review replies by group and channel. Read the notes for actual intake problems before deciding which group to research next.

## Turn a business opportunity into a message

Open a clinic from your pilot. From the project folder, use these commands while reviewing its website.

1. Run `venv/bin/python outreach.py list` to see the [48 business opportunities](docs/outreach_signals.md).
2. Optionally run `venv/bin/python outreach.py scan "https://clinic.example"`, replacing the example URL with the clinic’s website. The scanner looks for evidence for eight opportunities across the homepage and up to five linked pages. Verify each candidate in context and open any relevant external routes by hand.
3. Pick one opportunity. If the clinic tells providers to call after faxing a referral, choose opportunity 7 and describe what you saw.

```sh
venv/bin/python outreach.py draft 7 --clinic "Example Clinic" --observation "Your referral page asks providers to call after faxing a referral."
```

With a verified observation, the draft describes a problem that could follow from what you saw and asks if the clinic would like a specific example or mockup. Leave out `--observation` to ask one discovery question about the workflow. If the clinic already handles the workflow well, look for another opportunity. Review the draft, replace the signature placeholders, and log any outreach you send in your tracker.

## Running the project

Open this project folder in VS Code, then choose **Terminal → New Terminal**. The repository already has a `venv` folder. In a new terminal on this Mac, activate it with:

```sh
source venv/bin/activate
```

On a fresh checkout where that folder is missing, create it first with `python3 -m venv venv`. After activation, run `python -m pip install -r requirements.txt` to install the dependencies on first setup or if packages are missing.

| Command | What it does |
|---|---|
| `python lead_pipeline.py` | Starts a fresh registry search with the settings in [config.py](config.py). Collects organizations by primary specialty, removes duplicate NPIs, and optionally searches and scores websites. **Back up your enriched master list first** because this command rewrites the configured output file. |
| `python fill_websites.py` | Updates the existing master list. Filters out rows outside the configured states, checks domain matches, searches eligible rows, and saves progress. Rows previously marked `none found` are skipped. |
| `python find_emails.py 20` | Processes the next 20 eligible websites that loaded successfully. Checks likely contact pages and saves the best email, its source, and any contact form found. |
| `python find_emails.py` | Processes all remaining eligible websites and updates the master list. |
| `python make_pilot.py` | Creates a pilot from the master list. If `pilot.csv` already exists, it exits to protect your tracking notes. Rename and retain the existing pilot if you intentionally need a new one. |
| `python make_pilot.py results` | Reads the local pilot and prints contacted, reached, replied, interested, and reply rate by group and channel. Only rows with a date in `contacted_on` count. Use `yes` for positive outcomes. |

For a fresh collection, the usual order is configuration, registry collection, website checks, email discovery, then pilot creation. For the existing pilot, you can go directly to outreach.

## Where to change things

- [config.py](config.py) controls states, cities, specialties, website lookup, output filenames, and calls per group. Selected cities take precedence over whole-state searches.
- [README.md](README.md) gives configuration examples. The older [setup notes](docs/setup.md) mention `find_leads.py`. The current collection entry point is [lead_pipeline.py](lead_pipeline.py).
- [Outreach scripts](docs/outreach_scripts.md) contains the first email, follow-up, phone script, and voicemail. Keep it open alongside your pilot while contacting clinics.
