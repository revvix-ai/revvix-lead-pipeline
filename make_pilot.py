"""
Makes pilot.csv: the list you actually contact, with columns to track results.
leads.csv is only read, never changed.

Run:  python make_pilot.py            (makes pilot.csv once)
      python make_pilot.py results    (reply rates per lead type, from pilot.csv)

What goes into pilot.csv:
  1. Email list: every lead with an email (one row per email address).
  2. Call list: PILOT_CALLS_PER_ICP leads per lead type that have a phone number
     and are not already on the email list. Picked at random, same pick every time.
Schools, universities, churches and similar (NOT_A_CLINIC in config.py) are left out.

pilot.csv is never overwritten, so your tracking notes are safe.
"""

import csv
import os
import random
import re
import sys
from collections import defaultdict

from config import OUTPUT_FILE, ICPS, PILOT_FILE, PILOT_CALLS_PER_ICP, NOT_A_CLINIC

LEAD_COLUMNS = [
    "icp", "name", "owner_name", "owner_title", "email", "email_status",
    "contact_form_url", "phone", "city", "website", "signals",
]
# Fill these in by hand as you work through the list.
TRACKING_COLUMNS = [
    "checked_by_hand", "contacted_on", "reached", "replied", "interested",
    "opted_out", "notes",
]
YES = {"yes", "y", "1", "true"}


def is_clinic(name):
    upper = name.upper()
    return not any(re.search(rf"\b{re.escape(word)}\b", upper) for word in NOT_A_CLINIC)


def make():
    if os.path.exists(PILOT_FILE):
        print(
            f"{PILOT_FILE} already exists, so nothing was changed (your tracking notes are safe).\n"
            f"To make a fresh one, rename or delete {PILOT_FILE} first."
        )
        return

    with open(OUTPUT_FILE, newline="", encoding="utf-8") as f:
        leads = [r for r in csv.DictReader(f) if is_clinic(r["name"])]

    pilot = []
    seen_emails = set()
    for r in sorted(leads, key=lambda r: (r["icp"], r["name"])):
        email = r.get("email", "")
        if email and email not in seen_emails:
            seen_emails.add(email)
            pilot.append({"channel": "email", **r})
    on_email_list = {r["npi"] for r in pilot}

    rng = random.Random(42)  # same pick every time
    for icp in ICPS:
        callable_leads = [
            r for r in leads
            if r["icp"] == icp and r.get("phone") and r["npi"] not in on_email_list
        ]
        picked = rng.sample(callable_leads, min(PILOT_CALLS_PER_ICP, len(callable_leads)))
        for r in sorted(picked, key=lambda r: r["name"]):
            pilot.append({"channel": "phone", **r})

    with open(PILOT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["channel"] + LEAD_COLUMNS + TRACKING_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for r in pilot:
            writer.writerow({**{c: "" for c in TRACKING_COLUMNS}, **r})

    counts = defaultdict(int)
    for r in pilot:
        counts[(r["channel"], r["icp"])] += 1
    print(f"Saved {len(pilot)} rows to {PILOT_FILE}.")
    for channel in ("email", "phone"):
        print(f"   {channel}: " + ", ".join(f"{icp} {counts[(channel, icp)]}" for icp in ICPS))


def results():
    if not os.path.exists(PILOT_FILE):
        print(f"No {PILOT_FILE} yet. Run: python make_pilot.py")
        return

    with open(PILOT_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    print(f"{'channel':8} {'lead type':12} {'contacted':>9} {'reached':>8} {'replied':>8} {'interested':>11} {'reply rate':>11}")
    for channel in ("email", "phone"):
        for icp in ICPS:
            group = [r for r in rows if r["channel"] == channel and r["icp"] == icp and r["contacted_on"].strip()]
            if not group:
                continue
            reached = sum(r["reached"].strip().lower() in YES for r in group)
            replied = sum(r["replied"].strip().lower() in YES for r in group)
            interested = sum(r["interested"].strip().lower() in YES for r in group)
            rate = f"{replied / len(group):.0%}"
            print(f"{channel:8} {icp:12} {len(group):>9} {reached:>8} {replied:>8} {interested:>11} {rate:>11}")
    print("\nOnly rows with a date in contacted_on are counted.")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "results":
        results()
    else:
        make()
