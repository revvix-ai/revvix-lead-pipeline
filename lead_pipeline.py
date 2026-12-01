import csv
import re
import time
from datetime import datetime
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from config import (
    STATES, CITIES, ICPS, FIND_WEBSITES, WEBSITE_SEARCH_RESULTS,
    WEBSITE_DELAY_SECONDS, OUTPUT_FILE, SKIP_DOMAINS, GENERIC_WORDS,
)

NPI_URL = "https://npiregistry.cms.hhs.gov/api/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; RevvixLeadPipeline/1.0)"}

HIGH_SCORE = 55     # score at or above this = "high" priority
MEDIUM_SCORE = 35   # score at or above this = "medium" priority

# A site "has an online booking or intake path" if any of these tools are
# linked/embedded, or any of these phrases appear on the homepage.
BOOKING_DOMAINS = (
    "calendly.com", "acuityscheduling.com", "simplepractice.com", "setmore.com",
    "janeapp.com", "intakeq.com", "jotform.com", "typeform.com",
    "cognitoforms.com", "zocdoc.com", "hubspot.com/meetings", "therapynotes.com",
    "mindbody.com", "vagaro.com", "square.site", "squareup.com/appointments",
    "tidycal.com", "cal.com", "youcanbook.me", "10to8.com", "formstack.com",
)
BOOKING_PHRASES = (
    "book online", "book now", "book an appointment", "book a consultation",
    "schedule an appointment", "schedule online", "schedule a consultation",
    "schedule a call", "request an appointment", "request appointment",
    "online booking", "intake form", "referral form", "submit a referral",
    "refer a patient", "refer a client", "new patient forms", "start intake",
)


def domain_of(url):
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def fetch_npi(taxonomy_name, state, city=None, *, strict=False):
    records = []

    for skip in range(0, 1200, 200):
        params = {
            "version": "2.1",
            "enumeration_type": "NPI-2",
            "taxonomy_description": taxonomy_name,
            "state": state,
            "limit": 200,
            "skip": skip,
        }
        if city:
            params["city"] = city

        try:
            resp = requests.get(NPI_URL, params=params, headers=HEADERS, timeout=60)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            if strict:
                raise
            print(f"   NPI request failed: {e}")
            break

        if "Errors" in data:
            if strict:
                raise ValueError(f"Registry error: {data['Errors']}")
            print(f"   Registry error: {data['Errors']}")
            break

        batch = data.get("results", [])
        records.extend(batch)

        if len(batch) < 200:
            break

        time.sleep(0.5)

    if len(records) >= 1200:
        print("   WARNING: hit the 1,200-result limit. Add cities to config.py.")

    return records


def parse_record(rec, icp, code):
    basic = rec.get("basic", {})

    if basic.get("status") not in (None, "A"):
        return None

    primary_ok = any(
        t.get("code") == code and t.get("primary")
        for t in rec.get("taxonomies", [])
    )
    if not primary_ok:
        return None

    addrs = rec.get("addresses", [])
    loc = next(
        (a for a in addrs if a.get("address_purpose") == "LOCATION"),
        addrs[0] if addrs else {},
    )

    owner = (
        f"{basic.get('authorized_official_first_name', '')} "
        f"{basic.get('authorized_official_last_name', '')}"
    ).strip()

    return {
        "icp": icp,
        "name": basic.get("organization_name", ""),
        "npi": rec.get("number", ""),
        "owner_name": owner.title(),
        "owner_title": basic.get("authorized_official_title_or_position", ""),
        "phone": loc.get("telephone_number", ""),
        "address": loc.get("address_1", ""),
        "city": loc.get("city", "").title(),
        "state": loc.get("state", ""),
        "zip": (loc.get("postal_code", "") or "")[:5],
        "website": "",
        "website_confidence": "",
        "website_title": "",
        "website_status": "",
        "https": "",
        "mobile_viewport": "",
        "copyright_year": "",
        "online_booking_or_intake": "",
        "homepage_has_form": "",
        "lead_score": 0,
        "priority": "",
        "signals": "",
    }


def is_skipped_domain(dom):
    return any(dom == d or dom.endswith("." + d) for d in SKIP_DOMAINS)


def find_website(row, ddgs):
    query = f'"{row["name"]}" {row["city"]} {row["state"]}'

    try:
        results = ddgs.text(query, max_results=WEBSITE_SEARCH_RESULTS)
    except Exception as e:
        print(f"   search failed for {row['name']}: {e}")
        return "", "", ""

    name_words = [
        w for w in re.findall(r"[a-z0-9]+", row["name"].lower())
        if len(w) > 3 and w not in GENERIC_WORDS
    ]

    candidates = []

    for r in results or []:
        url = r.get("href", "")
        dom = domain_of(url)

        if not dom or is_skipped_domain(dom):
            continue

        text = (dom + " " + r.get("title", "") + " " + r.get("body", "")).lower()

        name_hits = sum(1 for w in name_words if w in text)
        city_hit = row["city"].lower() in text if row["city"] else False

        score = name_hits * 10 + (10 if city_hit else 0)

        candidates.append((score, dom, r.get("title", "")))

    if not candidates:
        return "", "", ""

    candidates.sort(reverse=True)
    score, dom, title = candidates[0]

    confidence = "high" if score >= 20 else "likely" if score >= 10 else "check"

    return f"https://{dom}", confidence, title


def analyze_html(html, final_url):
    """Read one homepage and return the signals we can actually verify."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True).lower()

    # every link / embed / script / form target on the page
    targets = []
    for tag, attr in (("a", "href"), ("iframe", "src"), ("script", "src"), ("form", "action")):
        for el in soup.find_all(tag):
            value = el.get(attr)
            if value:
                targets.append(value.lower())
    targets_blob = " ".join(targets)

    has_booking = (
        any(d in targets_blob for d in BOOKING_DOMAINS)
        or any(p in text for p in BOOKING_PHRASES)
    )

    has_viewport = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)}) is not None

    years = [
        int(y) for y in re.findall(
            r"(?:©|&copy;|copyright)\s*(?:\(c\))?\s*(?:(?:19|20)\d{2}\s*[-–]\s*)?((?:19|20)\d{2})",
            html.lower().replace("&copy;", "©"),
        )
    ]
    copyright_year = max(years) if years else ""

    return {
        "https": final_url.lower().startswith("https://"),
        "mobile_viewport": has_viewport,
        "copyright_year": copyright_year,
        "online_booking_or_intake": has_booking,
        "homepage_has_form": soup.find("form") is not None,
    }


def inspect_website(row):
    url = row["website"]
    if not url:
        return

    try:
        resp = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
    except Exception:
        row["website_status"] = "could not load"
        return

    if resp.status_code >= 400:
        row["website_status"] = f"error {resp.status_code}"
        return

    row["website_status"] = "ok"
    row["website"] = resp.url

    sig = analyze_html(resp.text[:1_500_000], resp.url)
    row["https"] = "yes" if sig["https"] else "no"
    row["mobile_viewport"] = "yes" if sig["mobile_viewport"] else "no"
    row["copyright_year"] = sig["copyright_year"]
    row["online_booking_or_intake"] = "yes" if sig["online_booking_or_intake"] else "no"
    row["homepage_has_form"] = "yes" if sig["homepage_has_form"] else "no"


def score_lead(row):
    """Score only what we verified on the homepage. Each point has a reason."""
    signals = []
    score = 0

    if not row["website"]:
        row["lead_score"] = 0
        row["priority"] = "no website"
        row["signals"] = "no website found; check by hand before deciding"
        return

    if row["website_status"] != "ok":
        row["lead_score"] = 0
        row["priority"] = "check"
        row["signals"] = f"website problem ({row['website_status'] or 'not inspected'}); check by hand"
        return

    score += 10  # has a working website we can talk about

    if row["owner_name"]:
        score += 5  # we know who to address

    if row["mobile_viewport"] == "no":
        score += 20
        signals.append("no mobile viewport tag")

    year = row["copyright_year"]
    if year and int(year) <= datetime.now().year - 3:
        score += 15
        signals.append(f"footer says copyright {year}")

    if row["https"] == "no":
        score += 10
        signals.append("site not on https")

    if row["online_booking_or_intake"] == "no":
        score += 20
        signals.append("no online booking or intake path detected on homepage")

    if row["homepage_has_form"] == "no":
        score += 10
        signals.append("no form on homepage")

    row["lead_score"] = score
    row["signals"] = "; ".join(signals)

    if row["website_confidence"] == "check":
        row["priority"] = "verify website"
        row["signals"] = "website match uncertain; " + row["signals"]
    elif score >= HIGH_SCORE:
        row["priority"] = "high"
    elif score >= MEDIUM_SCORE:
        row["priority"] = "medium"
    else:
        row["priority"] = "low"


def save(rows):
    if not rows:
        return

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main():
    searches = []

    if CITIES:
        searches.extend(CITIES)
    else:
        searches.extend((None, state) for state in STATES)

    rows = {}

    for icp, (tax_name, code) in ICPS.items():
        for city, state in searches:
            where = f"{city}, {state}" if city else state
            print(f"\nSearching {icp} in {where} ...")

            records = fetch_npi(tax_name, state, city)
            kept = 0

            for rec in records:
                row = parse_record(rec, icp, code)
                if row and row["npi"] not in rows:
                    rows[row["npi"]] = row
                    kept += 1

            print(f"   {len(records)} found, {kept} kept")

    rows = list(rows.values())
    print(f"\nTotal unique organizations: {len(rows)}")

    if FIND_WEBSITES and rows:
        from ddgs import DDGS

        ddgs = DDGS()

        print("\nFinding and checking websites...")

        for i, row in enumerate(rows, 1):
            website, confidence, title = find_website(row, ddgs)
            row["website"] = website
            row["website_confidence"] = confidence
            row["website_title"] = title

            if website:
                inspect_website(row)

            score_lead(row)

            if i % 25 == 0:
                print(f"   {i}/{len(rows)}")
                save(rows)

            time.sleep(WEBSITE_DELAY_SECONDS)

    save(rows)

    print(f"\nDone. Saved {len(rows)} leads to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
