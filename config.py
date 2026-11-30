# ============================================================
# EDIT THIS FILE ONLY
# ============================================================

# States to search
STATES = ["TX"]

# If you want specific cities, use:
# CITIES = [("Austin", "TX"), ("Houston", "TX"), ("Dallas", "TX")]
# Leave [] to search the whole state.
CITIES = []

# Healthcare ICPs:
# "Label": ("NPI taxonomy search name", "taxonomy code")
ICPS = {
    "ABA": ("Behavior Analyst", "103K00000X"),
    "Speech": ("Speech-Language Pathologist", "235Z00000X"),
    "Therapy OT": ("Occupational Therapist", "225X00000X"),
    "Home Health": ("Home Health", "251E00000X"),
}

# Website lookup
FIND_WEBSITES = True
WEBSITE_SEARCH_RESULTS = 8
WEBSITE_DELAY_SECONDS = 1.5

# Output
OUTPUT_FILE = "leads.csv"

# Minimum score you want to treat as outreach-ready.
# Scoring is only based on information this script can safely collect.
OUTREACH_SCORE = 50

# Directory/social domains that should not be selected as the organization's website.
SKIP_DOMAINS = {
    "yelp.com", "facebook.com", "linkedin.com", "instagram.com",
    "youtube.com", "twitter.com", "x.com", "tiktok.com",
    "wikipedia.org", "mapquest.com", "yellowpages.com", "bbb.org",
    "indeed.com", "glassdoor.com", "zoominfo.com", "healthgrades.com",
    "npidb.org", "npiprofile.com", "npino.com", "npiregistry.cms.hhs.gov",
    "doximity.com", "hipaaspace.com", "opencorporates.com", "bizapedia.com",
    "dnb.com", "manta.com", "chamberofcommerce.com", "medicare.gov",
    "cms.gov", "psychologytoday.com", "care.com", "zocdoc.com",
    "vitals.com", "caredash.com", "usnews.com", "findhelp.org",
    "birdeye.com", "mapcarta.com", "cylex.us.com", "buzzfile.com",
    "clinicspots.com", "providers.bcbs.com", "findabatherapy.org",
    "autismspeaks.org", "homehealthcarenews.com", "caring.com",
    "seniorly.com", "agingcare.com", "alignable.com", "pinterest.com",
    "reddit.com", "nextdoor.com", "apple.com", "google.com",
}

GENERIC_WORDS = {
    "home", "health", "care", "services", "service", "inc", "llc", "the",
    "and", "group", "center", "centers", "therapy", "agency", "associates",
    "pllc", "corp", "company", "solutions", "behavioral", "behavior",
    "speech", "language",
}

# Pilot (make_pilot.py)
PILOT_FILE = "pilot.csv"
PILOT_CALLS_PER_ICP = 25

# Names containing any of these are not small clinics, so they stay out of the pilot.
NOT_A_CLINIC = [
    "ISD", "SCHOOL DISTRICT", "UNIVERSITY", "COLLEGE", "CHURCH",
    "DEPARTMENT OF", "HOSPITAL", "COUNTY OF", "CITY OF",
]
