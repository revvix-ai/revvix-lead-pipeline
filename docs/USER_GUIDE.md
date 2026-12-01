# Revvix user guide

**Start in Organizations if you already have leads. Start in Campaigns if you want to collect more.** From there, the workflow is to find and confirm a website, verify a contact and an opportunity, approve a draft, send it, and track the conversation.

## 1. Open Revvix and set up your mailbox

If the workspace is already running, open [Revvix](http://127.0.0.1:8765/). Otherwise, run this once from the project folder:

```sh
venv/bin/python workspace.py
```

On first launch, Revvix imports `leads.csv` and `pilot.csv` into its local database. If you’ve updated your pilot in Google Sheets, bring in the latest CSV under **Settings → Import or export → Pilot / outreach tracker**. Paste it with the header row and click **Merge CSV**. The import fills blank fields and applies opt-outs. Check existing dates or notes that conflict with the CSV before contacting those leads again.

In **Settings**, check these three cards:

| Card | What to do |
|---|---|
| **Sender identity** | Confirm the name used in new drafts. The default signature is **Nouman K. · Revvix AI**. |
| **SMTP mailbox** | Enter your provider’s outgoing mail settings, then click **Save and unlock mailbox**. Use **Send test to my address**, confirm it arrives, and click **Resume outreach sending** when ready. Since your live test passed, you can check the existing result under **Mailbox health**. |
| **Reply sync** | Enter the IMAP settings for the inbox that receives replies. Click **Connect and sync inbox**. Check for **Inbox is up to date**. |

SMTP sends mail. IMAP reads replies. Revvix saves the connection settings and keeps the passwords in memory, so after a server restart you unlock both connections again with your existing credentials.

## 2. Collect leads

1. Open **Campaigns → Collect organizations**.
2. Choose a **Specialty**, enter a two-letter **State**, and optionally enter a **City**. For example, choose **ABA**, `TX`, and `Austin`.
3. Optionally give the search a **Campaign name**, such as `Austin ABA`.
4. Click **Search NPI Registry** and watch **Background jobs**. Once it finishes, open **Organizations** to find the results. You can also open them by clicking the campaign name in **Analytics**.

**What happens behind the scenes:** Revvix queries the US NPI Registry for organization records, checks that their primary specialty matches your selection, and saves details like name, phone, address, and NPI. Repeat searches match existing records by NPI. A named campaign gives you a group to report on later. Each organization counts toward its first named campaign.

## 3. Find the website, contact, and evidence

Research happens in **two passes**, with your website confirmation in between.

### Pass 1 — Find and confirm the website

1. In **Campaigns → Research a batch**, choose **Retry organizations without websites**. Filter by specialty or campaign if helpful, enter a batch size from **1 to 25**, and click **Queue research**.
2. When a candidate appears, open the organization in **Review Queue** or **Organizations**. Under **Website and contact**, open the suggested site and compare the clinic name, phone, or address to the record.
3. Click **Confirm website** if it matches. Use **Reject candidate** if it belongs to another business. If you already know the correct site, paste it into **Website URL** and confirm it directly.

**What happens behind the scenes:** The search uses the organization’s name and location, then tries its phone number when available. Revvix filters directory results and proposes a likely match. If a completed batch found nothing, open that particular organization and click **Run research** to try it again.

### Pass 2 — Find the email and check the workflow

1. Once the site is confirmed, click **Run research** on the organization. The record stays open and **Opportunity evidence** shows the job’s progress. Use **View background jobs** for the full list. For several confirmed sites, use **Campaigns → Research a batch → Find contacts and evidence on confirmed sites**.
2. On the organization record, check the suggested **Email to use**. Click **Open email source** where available and confirm that the address is appropriate. Click **Save contact** to use it in drafts.
3. Under **Opportunity evidence**, read the excerpt and click **Open evidence**. Follow any relevant external form or booking link. If the workflow already works well, choose another angle.

**What happens behind the scenes:** Revvix looks for published business emails and contact forms on the confirmed site. Its rules can suggest public evidence for **8 of the 48 opportunities**. You can manually choose any of the 48. For example, a page that tells referring offices to fax a packet and call to confirm supports a conversation about referral receipt. The site alone can’t tell you how much work those calls create.

## 4. Generate, approve, and send a draft

Open the organization’s **Draft** section and choose the right mode:

| Situation | What to select | What Revvix writes |
|---|---|---|
| You verified something specific | Choose the opportunity and type one fact into **Verified observation (optional)** | An email that starts with your observation, explains why it could matter, and offers a small next step. |
| You want to ask about a specific workflow | Choose the opportunity and leave the observation blank | A discovery email with one focused question. |
| You want a general first email | Choose **None** in the **Opportunity** list | A default email suited to the lead’s specialty, such as intake for ABA or referral acknowledgment for home health. |

Click **Generate draft**. Review **Draft recipient**, **Subject**, and **Email body**. Make any edits, check **Approve this draft**, then click **Save draft**. When you’re ready, click **Queue approved email** and confirm the recipient.

Open **Outreach → Outbox** to see what happened:

- **Queued / Sending** means Revvix is waiting to send or is submitting the email.
- **Accepted** means the SMTP provider accepted it. Revvix records the contact date.
- **Failed** means the attempt returned an error. Check the result before retrying.
- **Uncertain** means Revvix couldn’t confirm what happened. Check your provider using the displayed **Message-ID** before contacting that address again.

For a phone call or contact form, use the organization’s **Outreach history** instead. Select the channel, enter **Contacted on**, record the outcome or any opt-out, and click **Save outcome**.

## 5. Read replies and schedule a follow-up

1. Go to **Outreach → Recent inbox activity** and click a message. This opens the associated organization and its **Email conversations** section. Use **View original email** to see what you sent.
2. To follow up on an accepted Revvix email, enter **Send at (UTC)** and write the **Follow-up message**, then click **Schedule follow-up**. For example, enter **10:00 UTC** if you want it sent at **3:00 p.m. in Karachi**.
3. Check **Outreach → Outbox** for the due time. Use **Cancel** there if you change your mind.

**What happens behind the scenes:** Revvix checks the inbox about every 20 seconds and links replies to the original email’s thread. A reply, opt-out, or bounce stops the pending follow-up. An out-of-office notice defers it so you can choose a new time. If inbox sync is stale, Revvix holds the send and checks the inbox again before submitting. Keep the server running and both connections unlocked when a follow-up is due.

## What each code module does

| Module | Responsibility |
|---|---|
| [workspace.py](../workspace.py) | Serves the browser screens and handles button clicks, form submissions, approval, and reporting. |
| [workspace.js](../workspace.js) and [workspace.css](../workspace.css) | Provide loading feedback, live updates, edit protection, and the visual layout. |
| [workspace_store.py](../workspace_store.py) | Stores leads, campaign membership, and background jobs in SQLite. Runs the research jobs. |
| [config.py](../config.py) and [lead_pipeline.py](../lead_pipeline.py) | Define the available specialties and turn NPI Registry results into usable organization records. |
| [fill_websites.py](../fill_websites.py) and [find_emails.py](../find_emails.py) | Supply website-matching rules and extract published emails and contact form URLs. |
| [outreach.py](../outreach.py) | Checks public pages for evidence and generates drafts from templates. You supply the clinic-specific observation. |
| [workspace_mail.py](../workspace_mail.py) and [workspace_inbox.py](../workspace_inbox.py) | Handle SMTP sends, the outbox, due follow-ups, IMAP scanning, and reply matching. |
| [workspace_backup.py](../workspace_backup.py) | Downloads a consistent database backup and applies a staged restore on restart. |

**For your next session:** Open **Organizations**, pick one clinic, confirm the website, run research, and save the contact. Generate a draft, review it, then check the Outbox after sending. That takes you through the full daily workflow with one organization before you move on to batches.
