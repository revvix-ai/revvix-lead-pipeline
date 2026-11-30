## The simple version

Think of it like fishing:

- **Open-source tools and free public data** are your net. This is where the 10K comes from.
- **Clay, Apollo and Apify free tiers** are a fishing rod. They're good for catching a few specific fish, but they can't get you to 10K.
- **AI (Claude)** is the person who builds the net and sorts the catch. It shouldn't be the net itself.

**Why the free tiers can't get you to 10K:**
- Apollo free gives you only 10 export credits and 5 mobile credits a month.
- Clay free gives you 100 Data Credits and 500 Actions a month, with tables capped at 200 rows.
- Apify free gives you $5 of credit a month, which buys roughly 1,000 Google Maps places.

Combined, that's around 1,000 records a month at best.

**Why "ask AI to scrape the internet" doesn't work:** Chat AIs read a handful of pages per request and can invent emails that look real. Use AI to *write* the scraper, not to *be* the scraper.

## What "10K leads" actually means

These numbers are my rough estimates. Your real ratios will show up in week 1.

```
10,000  raw records    name, website, city      (easy, free)
 6,000  usable         website works, truly in your ICP
 2,000  qualified      shows a visible problem you can fix
 1,200  contactable    email, contact form, or DM found
    50  Tier A         worth a custom prototype
```

Collecting 10K raw records takes about two weeks. Turning them into about 2,000 qualified leads is where the real work is.

## 4 ICPs × 2,500 leads, and where each comes from

| ICP | Main free source | Extra source | Where contact comes from |
|---|---|---|---|
| Dental clinics | OSM via Overpass (`amenity=dentist`) + Overture Maps | Apify monthly credit (Google Maps) | Email on their website, or contact form |
| Law firms | OSM (`office=lawyer`) + Overture | UK Companies House API (SIC 69102) | Website email or contact form |
| Real estate agencies | OSM (`office=estate_agent`) + Overture | Companies House (SIC 68310) | Website email or contact form |
| Coaches and consultants | SearXNG searches on Linktree, Stan, Beacons + Scout | YouTube Data API, Podcast Index | Link-in-bio page, website, or DM |

You can swap hospitality in for any of these. OSM coverage varies by city, so spend 5 minutes testing each target city in Overpass Turbo before you commit. Overture fills the gaps.

## The roadmap

This assumes about 1 to 2 hours a day alongside your job and studies.

**Phase 0: Setup (2 to 3 days)**
- Install Claude Code, Python and Docker. You'll need Docker for SearXNG.
- Create one master Google Sheet or Notion database with these columns: ICP, business, website, city, source, email, email status, signals, score, tier, outreach status.
- Write your scoring rules (Phase 4) *before* scraping, so you collect the right data the first time.

**Phase 1: Pilot (week 1), 300 leads per ICP**
Run the whole pipeline on a small batch: collect, enrich, score, then contact 50 per ICP. If an ICP gets zero replies from that batch, you don't need 2,500 of them. This step alone can save you weeks.

**Phase 2: Bulk collection (weeks 2 to 3)**
- **Local ICPs (7,500):** Run Overpass and Overture queries city by city, then remove duplicates by website domain and phone number.
- **Coaches (2,500):** Use SearXNG footprint searches to build a list of link-in-bio URLs, then run Scout or Scrapling on them.

**Phase 3: Enrichment (weeks 3 to 4)**
One Scrapling script visits every website and records:
- any email on the homepage or contact page
- whether a booking tool is present
- the copyright year
- whether the site uses HTTPS

Then:
- Run Lighthouse mobile scores only on the qualified subset, because it's slow.
- For coaches, count how many separate tools their link-in-bio sends people to.
- Verify emails with Scout's SMTP check or Reacher.

**Phase 4: Score and tier (week 4)**
This is plain Python with a simple points system, so no AI is needed. Example rules:

```
LOCAL BUSINESS                    COACHES
+2 mobile score under 50          +1 per tool beyond 2 in link-in-bio
+2 no online booking visible      +2 no own website
+1 copyright 2021 or older        +1 active podcast or YouTube
+1 no HTTPS                       +1 email found
+1 email found
Remove: dead site or closed business

Tier A = 6+ points → full research doc + prototype
Tier B = 3 to 5    → message with one specific observation
Tier C = under 3   → park for later
```

Businesses with no website at all go to Tier C. They're often your lowest-budget leads.

**Phase 5: Monthly top-ups (ongoing)**
- Spend the Apify $5 credit on Google Maps listings for cities where OSM coverage is weak.
- Use Apollo free to look up the owner's name for Tier A firms inside the app. Don't plan around exports.
- Use the Instant Data Scraper Chrome extension (free) for one-off directory pages.
- Skip Clay for now and learn it once you have budget.

## Spending your $20 Claude plan wisely

Your Pro plan covers Claude Code, but the usage limit is shared between this chat and Claude Code.

- **Use Claude for:** writing and fixing scripts, designing scoring rules, and Tier A research and outreach copy.
- **Don't use Claude for:** checking 10K rows one by one. That would burn your limit in a day. Let Python do the bulk work and Claude handle the top 5%.
- **Stay at $20:** decline any extra-usage prompts when you hit the limit.

## The honest catch: sending is the real bottleneck

If your brother does about 40 manual touches a day, 10K leads takes about 250 working days. So 10K is a year of inventory, not a one-week campaign.

The free outreach channels are:
- manual emails from a real inbox at low daily volume
- website contact forms, which are underrated for clinics and law firms
- manual DMs for coaches

Blasting from a free Gmail account will get it flagged. When your first client pays, the first thing worth buying is a separate sending domain and inbox.

Two safety rules:
- Scrape only public pages. Don't scrape logged-in LinkedIn or Instagram.
- Keep only business contact details, and include an easy opt-out in every message.
