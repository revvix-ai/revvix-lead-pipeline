"""
Finds and checks websites for the leads in leads.csv.
Safe to stop and run again. It continues where it stopped.

What it does on every run:
  1. Removes rows outside the states in config.py
  2. Checks every website already in the file. A website is kept only if its
     domain looks like the business name. Directory pages are cleared.
  3. Searches again for the cleared rows, accepting only a domain that matches
     the business name
  4. Opens each real website (retrying blocked ones) and scores it

Run:  python fill_websites.py
"""

import csv
import os
import re
import shutil
import sys
import time
from collections import Counter

from config import (
    OUTPUT_FILE, WEBSITE_SEARCH_RESULTS, WEBSITE_DELAY_SECONDS, GENERIC_WORDS,
    STATES, CITIES,
)
import lead_pipeline as lp
from lead_pipeline import domain_of, is_skipped_domain, inspect_website, score_lead

# Look like a normal browser, because many clinic sites refuse plain scripts.
lp.HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

BACKENDS = ["duckduckgo", "brave", "bing", "yahoo", "mojeek", "google"]
STOP_AFTER_CONSECUTIVE_FAILURES = 8
RETRYABLE = {
    "could not load", "error 403", "error 429", "error 500", "error 502",
    "error 503", "error 504",
}
VERSION = "v3"

LEGAL = {
    "llc", "pllc", "inc", "pc", "pa", "lp", "llp", "corp", "co", "ltd", "md",
    "dba", "incorporated",
}
STOP = {"the", "and", "of", "a", "an", "for", "in", "at", "by", "to", "on"}

RESET_COLUMNS = [
    "website", "website_confidence", "website_title", "website_status", "https",
    "mobile_viewport", "copyright_year", "online_booking_or_intake",
    "homepage_has_form", "lead_score", "priority", "signals", "website_search",
    "website_checked",
]


def name_tokens(name):
    s = name.lower().replace("&", " and ")
    s = re.sub(r"[.'`’]", "", s)
    return [t for t in re.findall(r"[a-z0-9]+", s) if t not in LEGAL]


def domain_label(dom):
    parts = dom.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "net"}:
        label = parts[-3]
    elif len(parts) >= 2:
        label = parts[-2]
    else:
        label = parts[0]
    return label.replace("-", "")


def strong_match(name, dom):
    """True only when the domain itself looks like the business name."""
    toks = name_tokens(name)
    squash = "".join(toks)
    label = domain_label(dom)
    if not squash or not label:
        return False
    if len(label) >= 5 and label in squash:
        return True
    if len(squash) >= 5 and squash in label:
        return True
    words = [t for t in toks if len(t) > 1 and t not in STOP]
    # words like "therapy" or "services" appear in many names, so they never count
    distinct3 = [w for w in words if w not in GENERIC_WORDS and len(w) >= 3]
    total = sum(len(w) for w in distinct3)
    matched = sum(len(w) for w in distinct3 if w in label)
    if total and matched >= 6 and matched / total >= 0.6:
        return True
    distinct = [w for w in words if w not in GENERIC_WORDS and len(w) >= 4]
    if len(distinct) >= 2 and distinct[0] in label and distinct[1] in label:
        return True
    return False


def search(ddgs, query, preferred):
    """Try each engine. Returns (results, working_backend, all_failed)."""
    order = [preferred] + [b for b in BACKENDS if b != preferred] if preferred else BACKENDS
    errors = 0
    for backend in order:
        try:
            results = ddgs.text(query, max_results=WEBSITE_SEARCH_RESULTS, backend=backend)
            if results:
                return results, backend, False
        except Exception as e:
            if "no results" not in str(e).lower():
                errors += 1
        time.sleep(0.5)
    return [], preferred, errors == len(order)


def pick_website(row, results):
    """Return the first search result whose domain matches the business name."""
    for r in results or []:
        dom = domain_of(r.get("href", ""))
        if not dom or is_skipped_domain(dom):
            continue
        if strong_match(row["name"], dom):
            return f"https://{dom}", "high", r.get("title", "")
    return "", "", ""


def inspect_with_retry(row):
    """Open the site. If it is blocked or down, try the www and http versions."""
    original = row["website"]
    inspect_website(row)
    first_status = row["website_status"]
    if first_status == "ok" or first_status not in RETRYABLE:
        return
    host = domain_of(original)
    for url in (f"https://www.{host}", f"http://{host}"):
        time.sleep(2)
        row["website"] = url
        row["website_status"] = ""
        inspect_website(row)
        if row["website_status"] == "ok":
            return
    row["website"] = original
    row["website_status"] = first_status


def reset_row(row):
    for col in RESET_COLUMNS:
        row[col] = ""
    row["lead_score"] = 0


def save(rows, fieldnames):
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    from ddgs import DDGS

    with open(OUTPUT_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames)
        rows = list(reader)

    for col in RESET_COLUMNS:
        if col not in fieldnames:
            fieldnames.append(col)
    for r in rows:
        r.pop(None, None)
        for col in fieldnames:
            if r.get(col) is None:
                r[col] = ""

    base = OUTPUT_FILE.replace(".csv", "")
    first_backup = f"{base}_before_{VERSION}.csv"
    if not os.path.exists(first_backup):
        shutil.copy(OUTPUT_FILE, first_backup)
    shutil.copy(OUTPUT_FILE, f"{base}_backup.csv")

    # 1. keep only the states you asked for
    allowed = {s for _, s in CITIES} if CITIES else set(STATES)
    before = len(rows)
    rows = [r for r in rows if not r.get("state") or r["state"] in allowed]
    if before != len(rows):
        print(f"Removed {before - len(rows)} rows outside {sorted(allowed)}.")

    # 2. check every website already in the file
    kept = cleared = recheck = 0
    for r in rows:
        if not r.get("website") or r.get("website_checked") == VERSION:
            continue
        if strong_match(r["name"], domain_of(r["website"])):
            r["website_checked"] = VERSION
            r["website_confidence"] = "high"
            kept += 1
            if r.get("website_status") != "ok":
                recheck += 1
                inspect_with_retry(r)
                score_lead(r)
        else:
            reset_row(r)
            cleared += 1
    print(f"Kept {kept} websites that match the business name.")
    print(f"Cleared {cleared} websites that were directory or unrelated pages.")
    if recheck:
        print(f"Re-opened {recheck} kept websites that were blocked before.")
    save(rows, fieldnames)

    todo = [r for r in rows if not r.get("website") and r.get("website_search") != "none found"]
    print(f"{len(rows)} rows total, {len(todo)} need a website search.\n")

    ddgs = DDGS()
    preferred = None
    failures_in_a_row = 0

    try:
        for i, row in enumerate(todo, 1):
            query = f'"{row["name"]}" {row["city"]} {row["state"]}'
            results, backend, all_failed = search(ddgs, query, preferred)

            if all_failed:
                failures_in_a_row += 1
                row["website_search"] = "error"
                row["priority"] = ""
                row["signals"] = "search failed; run fill_websites.py again to retry"
                if failures_in_a_row >= STOP_AFTER_CONSECUTIVE_FAILURES:
                    print(
                        f"\nSTOPPED: {failures_in_a_row} searches in a row failed on every engine.\n"
                        "Search is being blocked right now. Wait 15 minutes, turn off any VPN,\n"
                        "or switch to a phone hotspot. Then run this script again. Nothing is lost."
                    )
                    break
            else:
                failures_in_a_row = 0
                preferred = backend or preferred
                website, confidence, title = pick_website(row, results)
                row["website"] = website
                row["website_confidence"] = confidence
                row["website_title"] = title
                row["website_search"] = "done" if website else "none found"
                row["website_checked"] = VERSION if website else ""
                if website:
                    inspect_with_retry(row)
                score_lead(row)

            if i % 25 == 0:
                save(rows, fieldnames)
                print(f"   {i}/{len(todo)}  (engine in use: {preferred})")

            time.sleep(WEBSITE_DELAY_SECONDS)
    except KeyboardInterrupt:
        print("\nStopped by you. Saving progress...")

    save(rows, fieldnames)

    ok = sum(1 for r in rows if r.get("website_status") == "ok")
    blocked = sum(1 for r in rows if r.get("website") and r.get("website_status") != "ok")
    none = sum(1 for r in rows if not r.get("website"))
    pri = Counter(r.get("priority", "") for r in rows if r.get("website_status") == "ok")
    print(f"\nSaved {len(rows)} rows to {OUTPUT_FILE}.")
    print(f"   Real website opened and scored: {ok}")
    print(f"   Real website but blocked or down (open by hand): {blocked}")
    print(f"   No matching website found: {none}")
    print(f"   Priority of the {ok} opened sites: {dict(pri)}")


if __name__ == "__main__":
    sys.exit(main())
