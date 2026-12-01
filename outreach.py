"""Find evidence for healthcare opportunities and draft outreach."""
import argparse
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import requests

PLAYBOOK = Path(__file__).resolve().parent / "docs" / "outreach_signals.md"
# Discovery question, subject, typical friction, possible improvement, and next step.
OUTREACH_COPY = {

    1: (
        "How does your team follow up when a new patient calls after hours?",
        "After-hours intake",
        "When a family calls after closing, the next step depends on someone catching the message and knowing who should call back.",
        "A shared callback list can give each new inquiry an owner before the phones get busy again.",
        "a sample callback workflow",
    ),
    2: (
        "When a family first contacts you about getting started, is there a question your front desk hears again and again?",
        "Questions before the first visit",
        "When the answer to a basic question takes a phone call, families have to wait and the front desk has another interruption.",
        "A short online guide could answer common questions and point families to a person when they need one.",
        "a mockup of that guide",
    ),
    3: (
        "How does your team get new inquiries to the right service or location?",
        "Getting inquiries to the right team",
        "When several programs share an inbox, staff may have to read and forward an inquiry before anyone can act on it.",
        "A request form could send each inquiry directly to the right service or location.",
        "a sample routing flow",
    ),
    4: (
        "How does your team keep track of who owns a new inquiry across phone, email, and web?",
        "Following up on new inquiries",
        "When inquiries come in by phone, email, and web, it can be hard to see who owes a family a reply.",
        "A shared list with one owner per inquiry could make the next callback easy to spot.",
        "a mockup of that list",
    ),
    5: (
        "How does your team collect and review new-patient paperwork today?",
        "New-patient paperwork",
        "A packet that has to be printed and returned gives families an extra step before staff can review it.",
        "A digital packet could gather the required forms and signatures in one place.",
        "a sample digital intake flow",
    ),
    6: (
        "When a family starts intake, are there any documents that tend to arrive later than the rest?",
        "Completing intake packets",
        "When forms and supporting documents arrive separately, someone has to match them up and check what’s still missing.",
        "A checklist that shows what’s received and what’s outstanding could make those follow-ups more specific.",
        "a sample document checklist",
    ),
    7: (
        "How does your team confirm to referring offices that a referral arrived?",
        "Confirming referral receipt",
        "If a referring office has to call to confirm receipt, two teams spend time answering a question a receipt could settle.",
        "An automatic acknowledgment could confirm that a referral arrived before anyone picks up the phone.",
        "a sample referral confirmation",
    ),
    8: (
        "How do referring offices get updates once your team has received a referral?",
        "Keeping referrers updated",
        "When a referring office can’t see what happened after sending a referral, a status update can turn into another call.",
        "Short updates at intake, review, and scheduling could give the referring office a clear next step.",
        "a sample set of referral updates",
    ),
    9: (
        "How does your team help new families figure out whether a program is a fit?",
        "Helping families find the right program",
        "A family may call or fill out a form before finding out a program serves a different age group or location.",
        "A few questions at the start could direct families to the right option and flag exceptions for staff.",
        "a sample program screener",
    ),
    10: (
        "How does your team arrange a first visit after a family asks to schedule?",
        "Arranging the first appointment",
        "When a first appointment takes a callback, a missed call can turn one scheduling task into several.",
        "Collecting time preferences up front could give staff a useful starting point on the first callback.",
        "a mockup of that request flow",
    ),
    11: (
        "How does your team handle changes to recurring appointments?",
        "Changing recurring appointments",
        "A change to one visit can mean several messages to sort out the calendar and confirm what happens the following week.",
        "A request flow could let families specify whether they’re changing one visit or the whole series.",
        "a sample rescheduling flow",
    ),
    12: (
        "When does your team usually learn someone can’t make a visit?",
        "Knowing who can make a visit",
        "When a family needs to cancel, finding out earlier gives staff more time to offer the slot to someone else.",
        "A reminder that lets families confirm or request a change could surface those openings sooner.",
        "a sample two-way reminder",
    ),
    13: (
        "How do you find a family on the waitlist when a slot opens?",
        "Filling gaps from the waitlist",
        "When a slot opens, the useful question is who can take that exact time, service, and location.",
        "A waitlist with those preferences could help staff offer a slot without calling down the whole list.",
        "a sample waitlist workflow",
    ),
    14: (
        "How do you see which clinicians or locations have room for new patients?",
        "Finding room for new patients",
        "A schedule can look open until someone checks whether the right clinician, service, and location line up.",
        "A capacity view could show which openings your team can use for a new case.",
        "a mockup of that view",
    ),
    15: (
        "How does your team reassign a home-health visit when a clinician becomes unavailable?",
        "Covering home-health visits",
        "A clinician calling out can leave schedulers juggling who can cover, who needs to be notified, and what’s still unresolved.",
        "A coverage board could show the unassigned visits and who’s handling each one.",
        "a sample coverage board",
    ),
    16: (
        "What do families most often arrive without at the first visit?",
        "Preparing for the first visit",
        "A family can arrive on time and still lose part of the visit if an important document is missing.",
        "One appointment-specific checklist could give families a clear way to prepare before they leave home.",
        "a sample first-visit checklist",
    ),
    17: (
        "When a family has a coverage question, how does your team handle it before scheduling?",
        "Checking insurance before scheduling",
        "A family may be ready to book while the team is still waiting for the details needed to check coverage.",
        "Gathering those details early could make it easier for staff to see which requests are ready to review.",
        "a sample verification workflow",
    ),
    18: (
        "How does your team keep track of authorizations that are due for renewal?",
        "Tracking authorization renewals",
        "A renewal deadline is easiest to act on before it puts an upcoming visit in doubt.",
        "A shared renewal list could show upcoming deadlines, owners, and outstanding steps.",
        "a mockup of a renewal tracker",
    ),
    19: (
        "How does your team handle a request for a self-pay estimate?",
        "Handling self-pay estimate requests",
        "When someone asks what care will cost, they may be waiting on an estimate before deciding whether to book.",
        "A simple request and approval flow could let staff see which estimates still need an answer.",
        "a sample estimate workflow",
    ),
    20: (
        "How does your team handle payment follow-up when a balance is still open?",
        "Following up on balances",
        "Payment follow-up gets harder when staff have to look up the balance, find the last reminder, and resend instructions by hand.",
        "Payment links and a shared follow-up record could make the next action clear.",
        "a sample payment reminder",
    ),
    21: (
        "How do billers know which visits are ready to bill and which still need work?",
        "Handing completed visits to billing",
        "A visit can be complete on the calendar while billing is still waiting for a note or correction.",
        "A readiness list could show which visits can move forward and who can unblock the rest.",
        "a mockup of that list",
    ),
    22: (
        "How does your team assign denied claims and track their deadlines?",
        "Working denied claims",
        "A denied claim is harder to resolve when the response deadline and the next action live in different places.",
        "A worklist could put the deadline, owner, and reason together on each claim.",
        "a sample denial worklist",
    ),
    23: (
        "How do you track payer enrollment and credential renewals for providers?",
        "Keeping provider onboarding on track",
        "When enrollment steps and renewals sit in separate trackers, a missing item can surface just as someone expects a provider to start.",
        "One checklist could make outstanding items and approaching renewal dates visible to staff.",
        "a sample onboarding checklist",
    ),
    24: (
        "Can your team see where new inquiries stall before an evaluation is booked?",
        "Seeing where intake stalls",
        "If an inquiry goes quiet before booking, it can be hard to tell whether the family is waiting on you or your team is waiting on them.",
        "An intake view could show which stage each request reached and who has the next action.",
        "a mockup of that intake view",
    ),
    25: (
        "When someone books their first appointment, how does your team make sure they picked the right visit type?",
        "Booking the right visit",
        "When families choose the wrong type of visit, staff may need to change the appointment before it can go ahead.",
        "A short first question could steer new and returning families to the right options.",
        "a sample visit-selection flow",
    ),
    26: (
        "What information does your team check to know whether a time can be booked?",
        "Showing bookable times",
        "An open calendar slot may still need a check for the clinician, room, or equipment.",
        "Availability that includes those constraints could give staff and families times they can use.",
        "a mockup of that availability view",
    ),
    27: (
        "How often can you fit in a first visit but struggle to find a regular time afterward?",
        "Finding a regular therapy time",
        "A first appointment can be easy to offer even when finding a regular slot afterward is harder.",
        "Checking repeat availability early could help families choose a time they can keep.",
        "a sample recurring-booking flow",
    ),
    28: (
        "When a child needs two services, how does your team coordinate visits to reduce the number of trips?",
        "Coordinating speech and OT visits",
        "When families arrange two services separately, they can end up making two trips where one might have worked.",
        "A shared booking view could show nearby times for both services when schedules allow.",
        "a mockup of a combined booking view",
    ),
    29: (
        "If one branch is full, can staff quickly see what another branch can offer that family?",
        "Finding an opening at another branch",
        "A family may be willing to travel to another branch if the alternative is waiting for their first choice.",
        "Showing branch openings together could give staff a concrete alternative to offer.",
        "a sample cross-location booking flow",
    ),
    30: (
        "How late can a cancellation come in and still realistically be filled?",
        "Recovering late cancellations",
        "A late cancellation can free a useful slot while someone on the waitlist is still hoping for a call.",
        "A short-notice offer could reach families who can take that specific opening.",
        "a sample short-notice offer",
    ),
    31: (
        "When a clinician calls out, how much time does your team spend rearranging visits?",
        "Rebooking when a clinician is out",
        "When a clinician is out, staff can spend the morning finding options and contacting families one at a time.",
        "A replacement workflow could show suitable times and track who has been offered one.",
        "a sample replacement workflow",
    ),
    32: (
        "Can schedulers see whether adding a visit will create a long drive or put a later visit at risk?",
        "Travel time between home visits",
        "An opening can look workable on the calendar until the drive pushes the next visit late.",
        "A scheduling view that flags travel gaps could help staff see those conflicts before confirming.",
        "a mockup of that scheduling view",
    ),
    33: (
        "Can your team tell when a family starts intake and gets stuck before submitting?",
        "Helping families finish intake",
        "An interrupted intake form can leave a family unsure whether to start over or call for help.",
        "A save-and-resume option could let them pick up where they left off and give staff a way to help.",
        "a mockup of the resume flow",
    ),
    34: (
        "How do you collect paperwork that a school or referring provider needs to complete?",
        "Collecting paperwork from others",
        "When a school or provider needs to fill in part of the packet, families can end up chasing a document they can’t complete themselves.",
        "Separate requests could show each person what they owe and let staff see what’s still missing.",
        "a sample document request flow",
    ),
    35: (
        "What happens when a parent contacts you and their pediatrician also sends a referral for the same child?",
        "Connecting duplicate inquiries",
        "A family’s web inquiry and a provider’s referral can reach different staff even though they concern the same request.",
        "A possible-match alert could help staff check whether the work is already in progress.",
        "a mockup of a duplicate review queue",
    ),
    36: (
        "How does your team check that a first appointment is ready to go ahead?",
        "Checking which appointments are ready",
        "Finding a missing signature or document on appointment day can cost the family a trip and staff a usable slot.",
        "A readiness check ahead of the visit could surface what needs to be chased while there’s still time.",
        "a sample readiness checklist",
    ),
    37: (
        "Once an evaluation is complete, who makes sure the next step actually gets scheduled?",
        "What happens after an evaluation",
        "Once an evaluation ends, the next appointment can depend on whether someone owns the handoff.",
        "A next-step list could show who’s following up and when the family should hear back.",
        "a sample evaluation handoff",
    ),
    38: (
        "If a family doesn’t respond to the first call, how does the referral stay on someone’s radar?",
        "Following up on referrals that go quiet",
        "When a first scheduling call goes unanswered, a referral can drop out of view while a family is still waiting.",
        "A queue with the last contact attempt and the next due date could make those referrals easier to pick back up.",
        "a sample referral follow-up queue",
    ),
    39: (
        "If your intake coordinator is out, how does someone else know which requests need action today?",
        "Handing off work when staff are away",
        "If one person is off, an open request can sit until someone knows they’re supposed to pick it up.",
        "A backup owner and due date could show the covering staff what needs attention that day.",
        "a sample coverage handoff",
    ),
    40: (
        "What does your team do with inquiries you can’t take because of capacity, geography, or program fit?",
        "Giving families another option",
        "A family that can’t start with one clinic may be left figuring out who to call next.",
        "A short list of approved alternatives could give staff a clear next step to share.",
        "a sample referral-out workflow",
    ),
    41: (
        "If a family replies that they can’t make it, who sees that reply and frees the slot?",
        "When reminders get a reply",
        "A reminder reply can arrive while the calendar still shows the appointment as confirmed.",
        "Routing those replies to a staff task could help open up the slot while there’s time to use it.",
        "a sample reminder-to-task flow",
    ),
    42: (
        "Do staff spend time figuring out who should receive a schedule change or intake reminder?",
        "Getting updates to the right caregiver",
        "A schedule change loses its value if it reaches someone who isn’t coordinating that visit.",
        "Recording the approved contact and their preferred channel could save staff from checking each time.",
        "a mockup of those contact settings",
    ),
    43: (
        "How early does the scheduler know a renewal might affect a family’s upcoming appointments?",
        "Seeing visits affected by authorization limits",
        "If an authorization issue only becomes visible near the visit, staff and families may have little time to adjust.",
        "A warning ahead of affected visits could give the team time to check the status and plan the next step.",
        "a mockup of a scheduling alert",
    ),
    44: (
        "After you share a self-pay estimate, how do you know whether a family wants to take the next step?",
        "Following up after an estimate",
        "Once an estimate goes out, it can be hard to see whether the family needs an answer or is still deciding.",
        "A status and follow-up date could help staff pick the conversation back up at the right time.",
        "a sample estimate follow-up flow",
    ),
    45: (
        "When a visit is moved or missed, how does the change reach the billing team?",
        "Reconciling visits before billing",
        "A last-minute schedule change can leave the calendar, visit record, and billing record telling different stories.",
        "An exception list could show staff what needs checking while the visit is still fresh.",
        "a mockup of that exception list",
    ),
    46: (
        "Can you tell which missed calls became callbacks and which inquiries never reached the right person?",
        "Seeing which missed calls got a callback",
        "A call log can show who rang without showing whether someone actually followed up.",
        "A callback record with an owner and outcome could make unresolved inquiries easier to spot.",
        "a mockup of a callback view",
    ),
    47: (
        "How does your team compare which services families are waiting for with the hours you have available?",
        "Matching staff hours to demand",
        "A waitlist and open hours can exist at the same time when the openings don’t match the service or location people need.",
        "Viewing demand alongside usable availability could show where adding or moving time would help.",
        "a mockup of that capacity view",
    ),
    48: (
        "When someone books and completes intake, does your team need to move any details between systems by hand?",
        "Connecting booking and intake tools",
        "When the same details are needed in two tools, staff may have to check or enter them twice.",
        "A structured handoff could carry the details across and leave exceptions for staff to review.",
        "a sketch of that handoff",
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


DEFAULT_EMAILS = {
    "ABA": (
        "From the first ABA inquiry to intake",
        "When a parent reaches out about ABA, they often have one immediate question: what happens next?",
        "A simple intake flow can let them request a callback, tell you when they’re available, and get confirmation that someone will follow up. Your intake team can see who’s still waiting, even on a busy afternoon.",
        "Would it be useful if I sent a one-page example of that flow?",
    ),
    "Speech": (
        "Booking a first speech evaluation",
        "Finding a time for a first speech evaluation can take a few calls, especially when a family is working around school or work.",
        "One option is to let families send their availability with the request. Your scheduler can offer a suitable time, and a confirmation and reminder can go out automatically.",
        "Would you like to see a short example from the family’s side?",
    ),
    "Therapy OT": (
        "Finding a time that works for OT",
        "A time that works for an initial OT evaluation may be hard to keep if the person later needs regular visits.",
        "A booking request can capture preferred days and locations up front. That gives your scheduler a starting point for both the first visit and any recurring appointments.",
        "Would a sample booking form be useful to your team?",
    ),
    "Home Health": (
        "After a home-health referral arrives",
        "When a referring office sends a home-health referral, a quick acknowledgment can save a second call just to check it arrived.",
        "A receipt can go back automatically while your coordinator sees who owns the next step and whether the first visit has been arranged.",
        "Would it be helpful if I sent an example of the receipt and the coordinator’s view?",
    ),
    "General": (
        "From appointment request to confirmation",
        "When someone asks for an appointment between calls, it helps to give them a next step straight away.",
        "A short request form can collect preferred times, confirm receipt, and put the request in front of the person who handles booking.",
        "Would you like a simple example you could compare with your current process?",
    ),
}


def compose(number, clinic, observation="", sender="Nouman K.", *, icp="General"):
    observation = observation.strip()
    if number == "none":
        subject, opening, benefit, invitation = DEFAULT_EMAILS.get(icp, DEFAULT_EMAILS["General"])
        message = f"{opening}\n\n{benefit}\n\n{invitation}"
        compact = f"{opening} {invitation}"
    else:
        question, subject, friction, improvement, next_step = OUTREACH_COPY[number]
        if observation:
            if observation[-1] not in ".!?":
                observation += "."
            invitation = f"Would it help if I sent {next_step}?"
            message = f"{observation}\n\n{friction}\n\n{improvement} {invitation}"
            compact = f"{observation} {invitation}"
        else:
            message = compact = question
    body = (
        f"Hi {clinic} team,\n\n{message}\n\n"
        f"If you’d prefer no follow-up, just let me know.\n\n{sender}\nRevvix AI"
    )
    short = f"Hi {clinic} team, {compact}"
    return subject, body, short


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    labels = catalog()
    if labels.keys() != OUTREACH_COPY.keys():
        parser.error("The playbook and draft templates have different opportunity numbers.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("scan").add_argument("url")
    draft = commands.add_parser("draft")
    draft.add_argument("opportunity", type=lambda value: "none" if value.lower() == "none" else int(value),
                       choices=["none", *labels])
    draft.add_argument("--icp", choices=DEFAULT_EMAILS, default="General", help="Specialty for the default email")
    draft.add_argument("--clinic", required=True)
    draft.add_argument("--observation", help="A verified fact in your own words. Omit for a discovery email.")
    args = parser.parse_args()
    if args.command == "list":
        print("none. Default email for the specialty")
        for number, label in labels.items():
            print(f"{number:02d}. {label}")
    elif args.command == "scan":
        url = urlparse(args.url)
        if url.scheme not in {"http", "https"} or not url.hostname:
            parser.error("Provide a full website URL starting with http:// or https://.")
        scan(args.url, labels)
    else:
        subject, body, short = compose(args.opportunity, args.clinic, args.observation or "", icp=args.icp)
        print(f"Subject: {subject}\n\n{body}\n\nShort message:\n{short}")


if __name__ == "__main__":
    main()
