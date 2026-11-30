"""
Finds a contact email for every lead whose website loaded fine.
Safe to stop and re-run anytime. It continues where it stopped.

What it does for each row with website_status "ok":
  1. Checks the website really belongs to this business (domain looks like the
     business name, and the homepage mentions the name or phone number).
     Directory sites like abacarenetwork.com are skipped.
  2. Reads the homepage and up to 4 contact / about / referral pages.
  3. Collects emails from mailto links, visible text, hidden (Cloudflare)
     emails and written out forms like "info [at] clinic [dot] com".
  4. Ignores web agency footer emails, placeholders and no-reply addresses.
  5. If no email exists, saves the contact form page instead.

Run:  python find_emails.py          (all rows)
      python find_emails.py 20       (only the next 20 rows, for a test)
"""

import csv
import re
import shutil
import sys
import time
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import OUTPUT_FILE, GENERIC_WORDS
from lead_pipeline import domain_of

# Same browser look as fill_websites.py, because many clinic sites refuse plain scripts.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

EMAIL_COLUMNS = [
    "email", "email_type", "other_emails", "email_found_on",
    "contact_form_url", "email_status",
]

DELAY_SECONDS = 1.0
MAX_EXTRA_PAGES = 4
SAVE_EVERY = 25

# Words that appear in many business names, so a domain containing only these
# does not prove the site belongs to this business (abacarenetwork.com, etc.).
MATCH_IGNORE_WORDS = set(GENERIC_WORDS) | {
    "aba", "autism", "autistic", "pediatric", "pediatrics", "kids", "kid",
    "child", "children", "childrens", "healthcare", "rehab", "rehabilitation",
    "occupational", "physical", "medical", "family", "texas", "network",
    "academy", "institute", "clinic", "clinics", "partners", "applied",
    "analysis", "consulting", "learning", "development", "support", "supports",
    "staffing", "nursing", "home", "homecare", "senior", "seniors", "living",
    "management", "systems", "professional", "professionals", "options",
    "services", "pllc", "ltd", "limited", "incorporated", "corporation",
    "school", "district", "independent", "isd", "church", "county", "city",
}
LEGAL_WORDS = {"inc", "llc", "pllc", "pc", "pa", "corp", "co", "ltd", "lp", "llp", "the", "of", "and", "dba"}

CONTACT_LINK_WORDS = (
    "contact", "about", "referral", "refer", "intake", "location", "appointment",
    "get-started", "get started", "enroll", "our-team", "team", "staff",
)
FALLBACK_PATHS = ("/contact", "/contact-us", "/about", "/about-us")

FREE_MAILBOXES = {
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com",
    "icloud.com", "live.com", "msn.com", "att.net", "sbcglobal.net",
    "comcast.net", "ymail.com", "me.com", "protonmail.com",
}

# Emails that are never the business: placeholders, website builders, trackers.
BAD_EMAIL_DOMAINS = (
    "example.com", "example.org", "domain.com", "yourdomain.com", "email.com",
    "website.com", "yoursite.com", "company.com", "mysite.com", "test.com",
    "sentry.io", "sentry-next.wixpress.com", "wixpress.com", "wix.com",
    "squarespace.com", "godaddy.com", "wordpress.com", "wpengine.com",
    "sentry.wixpress.com", "schema.org", "w3.org", "cloudflare.com",
    "google.com", "googlemail.com", "facebook.com", "hipaa.com",
)
BAD_EMAIL_LOCAL = (
    "noreply", "no-reply", "donotreply", "do-not-reply", "example", "yourname",
    "your-email", "youremail", "name", "email", "user", "username", "test",
    "someone", "john.doe", "johndoe", "jane.doe", "abuse", "postmaster",
    "webmaster", "privacy",
)
# Mailboxes that work, but are a worse first contact than info@ or the owner.
WEAK_LOCAL_WORDS = ("career", "job", "hr", "recruit", "hiring", "billing", "payroll", "accounting", "employment")
GOOD_LOCAL_WORDS = ("info", "contact", "office", "admin", "intake", "hello", "referral", "frontdesk", "admissions", "director")

# Words in an email's domain that mean it belongs to a web or marketing agency.
AGENCY_DOMAIN_WORDS = ("design", "web", "media", "digital", "marketing", "studio", "agency", "creative", "seo", "pixel")

# Text near an email that means it belongs to whoever built the website.
AGENCY_HINTS = re.compile(
    r"(website|site|web)\s*(design(ed)?|developed|built|created|by)|designed\s+by|"
    r"developed\s+by|powered\s+by|built\s+by|created\s+by|marketing\s+by|web\s+agency",
    re.I,
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}")
# info [at] clinic [dot] com, info(at)clinic.com, info AT clinic DOT com
OBFUSCATED_RE = re.compile(
    r"([A-Za-z0-9._%+\-]+)\s*(?:(?i:\[\s*at\s*\]|\(\s*at\s*\)|\{\s*at\s*\})|\s+AT\s+)\s*"
    r"([A-Za-z0-9\-]+(?:\s*(?:(?i:\[\s*dot\s*\]|\(\s*dot\s*\)|\{\s*dot\s*\})|\s+DOT\s+|\.)\s*[A-Za-z0-9\-]+)+)",
)
DOT_RE = re.compile(r"\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\{\s*dot\s*\}|\s+DOT\s+)\s*", re.I)
FILE_ENDINGS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js", ".avif")


# ---------------------------------------------------------------- site check

def domain_label(dom):
    host = dom.split(":")[0]
    parts = host.split(".")
    label = parts[-2] if len(parts) >= 2 else host
    return re.sub(r"[^a-z0-9]", "", label.lower())


def host_text(dom):
    """Every part of the address except www and the ending, so booking pages
    like letstalkdallas.janeapp.com still count."""
    parts = dom.split(":")[0].lower().split(".")
    if parts and parts[0] == "www":
        parts = parts[1:]
    return re.sub(r"[^a-z0-9]", "", "".join(parts[:-1]))


def domain_looks_like_name(name, dom):
    """True if the website address looks like it was made for this business."""
    label = host_text(dom)
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in LEGAL_WORDS]
    distinct = [w for w in words if w not in MATCH_IGNORE_WORDS and len(w) >= 3]
    if any(w in label for w in distinct):
        return True
    if len(label) >= 6 and label in "".join(words):
        return True
    initials = "".join(w[0] for w in words)
    return len(initials) >= 3 and label.startswith(initials)


def page_mentions_business(row, text):
    """True if the homepage shows the business phone number or a distinct name word."""
    digits = re.sub(r"\D", "", row.get("phone", ""))[-10:]
    page_digits = re.sub(r"\D", "", text)
    if len(digits) == 10 and digits in page_digits:
        return True
    words = [
        w for w in re.findall(r"[a-z0-9]+", row["name"].lower())
        if w not in MATCH_IGNORE_WORDS and w not in LEGAL_WORDS and len(w) >= 3
    ]
    low = text.lower()
    return any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)


# ---------------------------------------------------------------- fetching

def fetch(session, url):
    try:
        resp = session.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
    except Exception:
        return None, None
    if resp.status_code >= 400 or "html" not in resp.headers.get("Content-Type", "html"):
        return None, None
    return resp.text[:1_500_000], resp.url


def same_site(url, site_dom):
    dom = domain_of(url).split(":")[0]
    site = site_dom.split(":")[0]
    return dom == site or dom.endswith("." + site) or site.endswith("." + dom)


def contact_pages(soup, base_url, site_dom):
    """Links on the homepage that probably lead to contact details."""
    found = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        url = urljoin(base_url, href).split("#")[0]
        if not url.startswith("http") or not same_site(url, site_dom):
            continue
        if url.lower().endswith(FILE_ENDINGS + (".pdf",)):
            continue
        hint = (href + " " + a.get_text(" ", strip=True)).lower()
        if any(w in hint for w in CONTACT_LINK_WORDS) and url not in found:
            # contact pages first, then the rest
            if "contact" in hint:
                found.insert(0, url)
            else:
                found.append(url)
    return found


# ---------------------------------------------------------------- email extraction

def decode_cloudflare(hex_string):
    try:
        key = int(hex_string[:2], 16)
        return "".join(chr(int(hex_string[i:i + 2], 16) ^ key) for i in range(2, len(hex_string), 2))
    except ValueError:
        return ""


def clean_email(raw):
    email = unquote(raw).strip().strip(".,;:()[]<>\"'").lower()
    email = email.split("?")[0]
    if email.startswith("mailto:"):
        email = email[7:]
    return email if EMAIL_RE.fullmatch(email) else ""


def is_bad_email(email):
    local, _, dom = email.partition("@")
    if email.endswith(FILE_ENDINGS) or re.search(r"@\d+x\.", email):
        return True  # image file names like logo@2x.png
    if any(dom == d or dom.endswith("." + d) for d in BAD_EMAIL_DOMAINS):
        return True
    if local in BAD_EMAIL_LOCAL or any(local.startswith(b) for b in ("noreply", "no-reply", "donotreply")):
        return True
    return len(local) > 40 or re.fullmatch(r"[0-9a-f]{16,}", local) is not None


def extract_emails(html):
    """Returns {email: context_text} for every email on one page."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}

    def add(raw, element):
        email = clean_email(raw)
        if not email or email in found:
            return
        # Keep only the text right around the email, so a "website by" credit
        # elsewhere on the page does not count against a real email.
        context = ""
        node = element
        for _ in range(3):
            if node is None or not hasattr(node, "get_text"):
                break
            context = node.get_text(" ", strip=True)
            if len(context) >= 40:
                break
            node = node.parent
        local = email.split("@")[0]
        pos = context.lower().find(local)
        if pos >= 0:
            context = context[max(0, pos - 120): pos + len(email) + 40]
        else:
            context = context[:160]
        found[email] = context

    for a in soup.find_all("a", href=True):
        if a["href"].lower().startswith("mailto:"):
            for part in a["href"][7:].split(","):
                add(part, a.parent)

    for el in soup.select("[data-cfemail]"):
        add(decode_cloudflare(el["data-cfemail"]), el.parent)
    for a in soup.find_all("a", href=re.compile(r"/cdn-cgi/l/email-protection#")):
        add(decode_cloudflare(a["href"].split("#")[-1]), a.parent)

    for script in soup(["script", "style", "noscript"]):
        script.decompose()

    for text_node in soup.find_all(string=EMAIL_RE):
        for match in EMAIL_RE.findall(text_node):
            add(match, text_node.parent)

    for text_node in soup.find_all(string=re.compile(r"\[\s*at\s*\]|\(\s*at\s*\)|\{\s*at\s*\}|\sAT\s", re.I)):
        for local, rest in OBFUSCATED_RE.findall(str(text_node)):
            domain = DOT_RE.sub(".", rest).replace(" ", "")
            if "." in domain:
                add(f"{local}@{domain}", text_node.parent)

    return {e: c for e, c in found.items() if not is_bad_email(e)}


def find_contact_form(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    for form in soup.find_all("form"):
        fields = " ".join(
            (el.get("type", "") + " " + el.get("name", "") + " " + el.name)
            for el in form.find_all(["input", "textarea"])
        ).lower()
        if "search" in fields and "textarea" not in fields:
            continue
        if "textarea" in fields or "email" in fields:
            return page_url
    if soup.find("iframe", src=re.compile(r"jotform|typeform|hubspot|cognitoforms|formstack|google\.com/forms", re.I)):
        return page_url
    return ""


# ---------------------------------------------------------------- choosing the best email

def classify(email, context, site_dom):
    """Returns 'own domain', 'free mailbox', 'other domain' or '' (= reject)."""
    dom = email.split("@")[1]
    site = site_dom.split(":")[0]
    if dom == site or dom.endswith("." + site) or domain_label(dom) == domain_label(site):
        return "own domain"
    if dom in FREE_MAILBOXES:
        return "free mailbox" if not AGENCY_HINTS.search(context) else ""
    if AGENCY_HINTS.search(context) or any(w in dom for w in AGENCY_DOMAIN_WORDS):
        return ""  # belongs to the web designer, not the business
    return "other domain"


def rank(email, kind, owner_name):
    local = email.split("@")[0]
    score = {"own domain": 300, "free mailbox": 200, "other domain": 100}[kind]
    owner_parts = [p for p in re.findall(r"[a-z]+", owner_name.lower()) if len(p) >= 3]
    if any(p in local for p in owner_parts):
        score += 50
    elif any(w in local for w in GOOD_LOCAL_WORDS):
        score += 40
    if any(w in local for w in WEAK_LOCAL_WORDS):
        score -= 60
    return score


def find_emails_for(row, session):
    """Fills the email columns for one row."""
    site_url = row["website"]
    site_dom = domain_of(site_url)

    if not domain_looks_like_name(row["name"], site_dom):
        row["email_status"] = "skipped: website address does not match business name"
        return

    html, final_url = fetch(session, site_url)
    if not html:
        row["email_status"] = "website did not load; check by hand"
        return
    site_dom = domain_of(final_url) or site_dom

    soup = BeautifulSoup(html, "html.parser")
    if not page_mentions_business(row, soup.get_text(" ", strip=True)):
        row["email_status"] = "skipped: homepage does not mention business name or phone"
        return

    pages = [(final_url, html)]
    extra = contact_pages(soup, final_url, site_dom)
    if not extra:
        extra = [urljoin(final_url, p) for p in FALLBACK_PATHS]
    for url in extra[:MAX_EXTRA_PAGES]:
        time.sleep(0.3)
        page_html, page_url = fetch(session, url)
        if page_html:
            pages.append((page_url, page_html))

    candidates = {}  # email -> (score, kind, page)
    form_url = ""
    for page_url, page_html in pages:
        for email, context in extract_emails(page_html).items():
            kind = classify(email, context, site_dom)
            if not kind:
                continue
            score = rank(email, kind, row.get("owner_name", ""))
            if email not in candidates or score > candidates[email][0]:
                candidates[email] = (score, kind, page_url)
        if not form_url:
            form_url = find_contact_form(page_html, page_url)

    ordered = sorted(candidates.items(), key=lambda item: -item[1][0])
    if ordered:
        best, (_, kind, page) = ordered[0]
        row["email"] = best
        row["email_type"] = kind
        row["email_found_on"] = page
        row["other_emails"] = "; ".join(e for e, _ in ordered[1:6])
        row["email_status"] = "found" if kind != "other domain" else "found; check it belongs to this business"
    else:
        row["email_status"] = "no email on site; use contact form" if form_url else "no email and no form found"
    row["contact_form_url"] = form_url


# ---------------------------------------------------------------- main

def save(rows, fieldnames):
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None

    with open(OUTPUT_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames)
        rows = list(reader)

    for col in EMAIL_COLUMNS:
        if col not in fieldnames:
            fieldnames.append(col)
            for r in rows:
                r[col] = ""

    shutil.copy(OUTPUT_FILE, OUTPUT_FILE.replace(".csv", "_before_emails.csv"))

    todo = [
        r for r in rows
        if r.get("website_status") == "ok"
        and (not r.get("email_status") or r["email_status"].startswith("website did not load"))
    ]
    if limit:
        todo = todo[:limit]
    print(f"{len(todo)} websites to read for emails.\n")

    session = requests.Session()
    try:
        for i, row in enumerate(todo, 1):
            for col in EMAIL_COLUMNS:
                row[col] = ""
            find_emails_for(row, session)
            print(f"   {i}/{len(todo)}  {row['name'][:40]:40}  {row['email'] or row['email_status']}")
            if i % SAVE_EVERY == 0:
                save(rows, fieldnames)
            time.sleep(DELAY_SECONDS)
    except KeyboardInterrupt:
        print("\nStopped by you. Saving progress...")

    save(rows, fieldnames)
    found = sum(1 for r in rows if r.get("email"))
    forms = sum(1 for r in rows if not r.get("email") and r.get("contact_form_url"))
    print(f"\nSaved. {found} rows have an email, {forms} more have only a contact form.")


if __name__ == "__main__":
    sys.exit(main())
