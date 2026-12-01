"""Find evidence for healthcare opportunities and draft outreach."""
import argparse
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import requests

PLAYBOOK = Path(__file__).resolve().parent / "docs" / "outreach_signals.md"
DRAFTS = {
    1: ("How does your team follow up when a new patient calls after hours?", "set up a missed-call queue or a voice agent that routes routine inquiries"),
    2: ("Which questions take up the most time at your front desk?", "build a clinic-approved FAQ or chatbot for routine questions"),
    3: ("How does your team get new inquiries to the right service or location?", "build a guided inquiry form with routing by service and location"),
    4: ("How does your team keep track of who owns a new inquiry across phone, email, and web?", "set up a shared inquiry queue with owners and reminders"),
    5: ("Which parts of collecting and processing intake paperwork take the most staff time?", "move intake packets and signatures into a digital workflow"),
    6: ("Which missing documents or signatures most often hold up intake?", "set up a checklist and reminders for incomplete intake packets"),
    7: ("How does your team confirm to referring offices that a referral arrived?", "set up receipt confirmations and a queue for incoming referrals"),
    8: ("How do referring offices get updates once your team has received a referral?", "set up status updates for referrers and a queue for pending referrals"),
    9: ("How does your team help new families figure out whether a program is a fit?", "build a guided screener using your rules for age, location, and program eligibility"),
    10: ("How many back-and-forth contacts does it usually take to schedule a first visit?", "simplify first-visit booking or organize scheduling callbacks"),
    11: ("How does your team handle changes to recurring appointments?", "build a request flow for appointment changes that fits your scheduling rules"),
    12: ("When does your team usually learn someone can’t make a visit?", "set up visit reminders and make unconfirmed appointments visible to staff"),
    13: ("How do you find a family on the waitlist when a slot opens?", "set up waitlist matching and time-limited offers for open slots"),
    14: ("How do you see which clinicians or locations have room for new patients?", "build a dashboard for demand, availability, and new case assignments"),
    15: ("How does your team reassign a home-health visit when a clinician becomes unavailable?", "build a coverage board with alerts for unassigned visits"),
    16: ("What do families most often arrive without at the first visit?", "set up visit-specific preparation checklists and reminders"),
    17: ("Which insurance verification steps tend to hold up scheduling?", "organize benefits verification with a staff queue for cases that need review"),
    18: ("How does your team keep track of authorizations that are due for renewal?", "build an authorization tracker with deadlines and reminders"),
    19: ("What does your team have to do after a family asks for a self-pay estimate?", "streamline estimate requests and staff approvals"),
    20: ("How does your team handle payment follow-up when a balance is still open?", "set up payment links and reminders through your existing provider"),
    21: ("How do billers know which visits are ready to bill and which still need work?", "build a billing readiness queue for visits waiting on documentation or corrections"),
    22: ("How does your team assign denied claims and track their deadlines?", "build a denial worklist with owners, deadlines, and escalation reminders"),
    23: ("How do you track payer enrollment and credential renewals for providers?", "set up an onboarding checklist and renewal tracker"),
    24: ("Can your team see where new inquiries stall before an evaluation is booked?", "build an intake dashboard that shows where requests are waiting"),
    25: (
        "Which appointments does your team most often have to rebook because the wrong visit type was selected?",
        "build a booking flow that guides families to the right evaluation, follow-up, or ongoing visit",
    ),
    26: (
        "What do schedulers still have to double-check before confirming a slot?",
        "show availability that accounts for clinician, location, visit length, and room or equipment needs",
    ),
    27: (
        "How often can you fit in a first visit but struggle to find a regular time afterward?",
        "check recurring availability before offering a first visit",
    ),
    28: (
        "When a child needs two services, how does your team coordinate visits to reduce the number of trips?",
        "coordinate booking across disciplines so families can combine visits when possible",
    ),
    29: (
        "If one branch is full, can staff quickly see what another branch can offer that family?",
        "show openings at other branches based on the service and the family’s travel preferences",
    ),
    30: (
        "How late can a cancellation come in and still realistically be filled?",
        "offer newly cancelled slots to eligible families who opted into short-notice openings",
    ),
    31: (
        "When a clinician calls out, how much time does your team spend rearranging visits?",
        "give families replacement times that meet your team’s coverage rules",
    ),
    32: (
        "Can schedulers see whether adding a visit will create a long drive or put a later visit at risk?",
        "group home-health visits geographically and flag impractical travel gaps for schedulers",
    ),
    33: (
        "Can your team tell when a family starts intake and gets stuck before submitting?",
        "let families save and resume intake and give staff a way to follow up when help is needed",
    ),
    34: (
        "Which paperwork do families end up chasing because another person has to complete it?",
        "send separate document requests and reminders to caregivers, schools, or referring providers",
    ),
    35: (
        "What happens when a parent contacts you and their pediatrician also sends a referral for the same child?",
        "flag likely duplicates across calls, forms, and referrals for staff to review",
    ),
    36: (
        "What do you sometimes discover on the day of an appointment that forces you to delay it?",
        "give staff a pre-visit checklist that flags missing documents, signatures, or reviews",
    ),
    37: (
        "Once an evaluation is complete, who makes sure the next step actually gets scheduled?",
        "track the next action, owner, and follow-up date after each evaluation",
    ),
    38: (
        "If a family doesn’t respond to the first call, how does the referral stay on someone’s radar?",
        "track contact attempts and follow-up dates for referrals awaiting scheduling",
    ),
    39: (
        "If your intake coordinator is out, how does someone else know which requests need action today?",
        "give open work backup owners and make overdue handoffs visible to staff",
    ),
    40: (
        "What does your team do with inquiries you can’t take because of capacity, geography, or program fit?",
        "give staff approved referral alternatives and a way to record how each inquiry was redirected",
    ),
    41: (
        "If a family replies that they can’t make it, who sees that reply and frees the slot?",
        "turn failed reminders, rescheduling replies, and missing confirmations into staff tasks",
    ),
    42: (
        "Do staff spend time figuring out who should receive a schedule change or intake reminder?",
        "record staff-approved contacts and communication preferences for each family",
    ),
    43: (
        "How early does the scheduler know a renewal might affect a family’s upcoming appointments?",
        "flag upcoming visits near renewal deadlines or visit limits for staff review",
    ),
    44: (
        "When a family asks what care will cost, can you see which requests are still waiting for a response or decision?",
        "track estimate requests through staff approval, delivery, and follow-up",
    ),
    45: (
        "Where do missed visits, schedule changes, or incomplete records create the most cleanup before billing?",
        "flag mismatches between scheduled visits, completed visits, and billing records",
    ),
    46: (
        "Can you tell which missed calls became callbacks and which inquiries never reached the right person?",
        "track call outcomes, callback completion, and routing to the right staff member",
    ),
    47: (
        "When a service has a waitlist and clinicians still have open hours, can you see what’s keeping those hours from being booked?",
        "compare inquiries, waitlists, usable staff hours, and filled slots by service and location",
    ),
    48: (
        "Which information does your team still copy or re-enter between systems every week?",
        "move information between forms, scheduling, and the practice system with a staff queue for exceptions",
    ),
}

# Each pattern looks for a published workflow. A match is a review candidate.
PATTERNS = {
    1: r"(?:after[- ]hours|after closing).{0,75}(?:voicemail|leave a message)",
    5: r"\bprint\b.{0,45}(?:intake|packet|form)",
    7: r"(?:\bfax\b.{0,55}\breferrals?\b|\breferrals?\b.{0,55}\bfax\b)",
    10: r"(?:we|our (?:team|staff)) (?:will|can) call.{0,55}(?:schedule|appointment)",
    11: r"\bcall\b.{0,45}(?:reschedule|cancel your appointment)",
    13: r"(?:\bcall\b.{0,55}waitlist|waitlist.{0,55}\bcall\b)",
    17: r"\bcall\b.{0,65}(?:verify|check).{0,35}(?:insurance|coverage)",
    19: r"\b(?:call|email)\b.{0,55}(?:self[- ]pay|estimate|rates)",
}
ROUTE_HINT = re.compile(
    r"intake|referr|appoint|schedul|contact|insurance|new.patient|get.started|"
    r"wait.?list|forms?|self.pay|first.visit|book|register|apply", re.I
)


def catalog():
    rows = re.findall(
        r"^\| (\d+) \| ([^|\n]+) \|", PLAYBOOK.read_text(encoding="utf-8"), re.M
    )
    return {int(number): title.strip() for number, title in rows}


def inspect_routes(url, fetch=None):
    fetch = fetch or requests.get
    pending = [url]
    seen = set()
    routes = set()
    home_host = None
    result = {"evidence": [], "routes": [], "errors": [], "pages": []}
    while pending and len(seen) < 6:
        page = pending.pop(0)
        if page in seen:
            continue
        seen.add(page)
        try:
            response = fetch(page, timeout=12)
            response.raise_for_status()
        except requests.RequestException as exc:
            result["errors"].append(f"Could not inspect {page}: {exc}")
            continue
        if "html" not in response.headers.get("Content-Type", "").lower():
            continue
        final_host = urlparse(response.url).hostname
        if home_host is None:
            home_host = final_host
        elif final_host != home_host:
            if response.url not in routes:
                result["routes"].append(response.url)
                routes.add(response.url)
            continue
        seen.add(response.url)
        result["pages"].append(response.url)
        soup = BeautifulSoup(response.content, "html.parser")
        for element in soup.select("script, style, noscript"):
            element.decompose()
        text = " ".join(soup.stripped_strings)
        for number, pattern in PATTERNS.items():
            match = re.search(pattern, text, re.I)
            if match:
                excerpt = text[max(0, match.start() - 45):match.end() + 45]
                result["evidence"].append({"number": number, "url": response.url, "excerpt": excerpt})
        for element in soup.select("a[href], iframe[src]"):
            link = element.get("href") or element.get("src") or ""
            target = urljoin(response.url, link).split("#")[0]
            parsed = urlparse(target)
            if parsed.scheme not in {"http", "https"}:
                continue
            if element.name == "a" and not ROUTE_HINT.search(parsed.path + " " + element.get_text(" ")):
                continue
            if parsed.hostname == home_host and element.name == "a":
                if target not in seen and target not in pending:
                    pending.append(target)
            elif target not in routes:
                result["routes"].append(target)
                routes.add(target)
    return result


def scan(url, labels):
    report = inspect_routes(url)
    for item in report["evidence"]:
        number = item["number"]
        print(f"Candidate {number:02d}: {labels[number]}\n  {item['url']}\n  …{item['excerpt']}…")
    for route in report["routes"]:
        print(f"Review form or external route by hand: {route}")
    for error in report["errors"]:
        print(error)
    if not report["evidence"]:
        print("No supported public instructions matched on the pages checked.")
    print("Confirm the workflow and check for existing tools before drafting.")


def compose(number, clinic, observation="", sender="[Your name]", address="[Postal address]"):
    question, offer = DRAFTS[number]
    observation = observation.strip()
    opening = f"{observation}\n\n" if observation else ""
    short_opening = f"{observation} " if observation else ""
    pitch = f"If that’s an area you’re working on, Revvix could help {offer}."
    subject = f"Quick question about {clinic}"
    body = (
        f"Hi {clinic} team,\n\n{opening}{question}\n\n{pitch}\n\n"
        f"If you’d prefer no follow-up, just let me know.\n\n{sender}\nRevvix\n{address}"
    )
    short = f"Hi {clinic} team, {short_opening}{question} {pitch}"
    return subject, body, short


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    labels = catalog()
    if labels.keys() != DRAFTS.keys():
        parser.error("The playbook and draft templates have different opportunity numbers.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("scan").add_argument("url")
    draft = commands.add_parser("draft")
    draft.add_argument("opportunity", type=int, choices=labels)
    draft.add_argument("--clinic", required=True)
    draft.add_argument("--observation", help="A verified fact in your own words. Omit for a discovery email.")
    args = parser.parse_args()
    if args.command == "list":
        for number, label in labels.items():
            print(f"{number:02d}. {label}")
    elif args.command == "scan":
        url = urlparse(args.url)
        if url.scheme not in {"http", "https"} or not url.hostname:
            parser.error("Provide a full website URL starting with http:// or https://.")
        scan(args.url, labels)
    else:
        subject, body, short = compose(args.opportunity, args.clinic, args.observation or "")
        print(f"Subject: {subject}\n\n{body}\n\nShort message:\n{short}")


if __name__ == "__main__":
    main()
