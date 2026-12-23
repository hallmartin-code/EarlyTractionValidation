"""Traction vocabulary: the textual signals that drive claim detection, classification and guardrails.

Patterns are deliberately conservative. A signal that could describe either a commercial
relationship or a softer one (e.g. "working with", "customers include") is never read as
payment unless payment language is present.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

I = re.IGNORECASE


def rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, I)


# --- Commercial-strength signals ----------------------------------------------------------------------
PAYMENT_RE = rx(r"\b(?:paying|paid(?!\s+(?:pilots?|pocs?|proofs?|trials?|evaluations?|pilot\s+programs?|ads|social|search|media|marketing|acquisition))"
                r"|revenues?|ARR|MRR|subscription\s+revenue|recurring\s+revenue|sold|purchased|invoiced|invoices|billed|billings"
                r"|renew(?:ed|als?|s)?|repeat\s+(?:purchases?|orders?|customers?|buyers?)|re-?orders?|reorder\s+rate"
                r"|expansion\s+revenue|upsell\w*|net\s+(?:revenue|dollar)\s+retention|NRR|NDR|GRR|in\s+sales)\b")
UNPAID_RE = rx(r"\b(?:unpaid|free(?:\s+of\s+charge)?|no[- ]cost|non[- ]paid|complimentary|at\s+no\s+charge|pro\s+bono)\b")
CONVERTED_RE = rx(r"\bconvert(?:ed|ing|s)?\b.{0,40}?\b(?:paid|paying|contracts?|customers?|production|commercial|subscriptions?)\b")
RECOGNIZED_RE = rx(r"\b(?:recogni[sz]ed|GAAP|audited|invoiced|collected|cash\s+receipts?)\b")
CONTRACTED_RE = rx(r"\b(?:contracted|committed|signed|backlog|booked|bookings)\b")
POTENTIAL_RE = rx(r"\b(?:pipeline|potential|projected|expected|forecast(?:ed)?|opportunit(?:y|ies)|prospective|anticipated|estimated|possible|could\s+(?:generate|represent))\b")

RECURRING_RE = rx(r"\b(?:ARR|MRR|SaaS|subscriptions?|recurring|annual\s+contracts?|multi-year|renewals?|per\s+(?:seat|user|month|year|location|site|bed|provider)"
                  r"|/\s?(?:mo|month|yr|year|seat|user)\b|licen[cs]e\s+fees?|annual\s+licen[cs]es?|platform\s+fees?|retainers?|monthly\s+fee)\b")
TRANSACTIONAL_RE = rx(r"\b(?:units?\s+sold|per\s+unit|one-time|hardware|devices?\s+sold|e-?commerce|D2C|DTC|wholesale|transaction\s+fees?"
                      r"|take\s+rate|commissions?|per\s+(?:order|transaction|test|procedure|kit|device|project)|project\s+fees?"
                      r"|services\s+revenue|installation|orders?\s+(?:fulfilled|shipped|placed))\b")

# --- Context filters ----------------------------------------------------------------------------------
FORECAST_RE = rx(r"\b(?:project(?:ed|ions?)|forecast(?:ed|s)?|expect(?:ed|s|ing)?|anticipat\w+|target(?:s|ed|ing)?|goals?|plan(?:s|ned|ning)?\s+to"
                 r"|budget(?:ed)?|pro[- ]forma|outlook|will\s+(?:reach|generate|hit|achieve|be|sign|close|launch|grow|exceed|deliver|convert)"
                 r"|on\s+track\s+to|aim(?:s|ing)?\s+to|seek(?:s|ing)?\s+to|intend\w*|roadmap|next\s+(?:year|12\s+months|18\s+months)"
                 r"|future|potential\s+to|path\s+to|scal(?:e|ing)\s+to|break[- ]?even\s+(?:at|point|by|in|around|of)|takes?\s+(?:the\s+company|us)\s+to"
                 r"|to\s+reach|reach\s+(?:Series\s+[A-E]|profitability))\b")
ACHIEVEMENT_RE = rx(r"\b(?:signed|closed|achieved|reached|generated|grew|have|has|had|currently|today|now|to\s+date|completed|launched|live"
                    r"|secured|won|delivered|sold|shipped|booked|onboarded|converted|was|were|did|exceeded|surpassed|serving|serve[sd]?"
                    r"|processed|recorded|posted|collected|as\s+of)\b")
FORECAST_TITLE_RE = rx(r"\b(?:projections?|forecasts?|financial\s+plan|financial\s+model|plan|roadmap|use\s+of\s+(?:funds|proceeds)|the\s+ask|our\s+ask"
                       r"|next\s+steps|future|vision|exit|milestones?\s+ahead|5[- ]year|five[- ]year|budget)\b")
MARKET_RE = rx(r"\b(?:TAM|SAM|SOM|market\s+size|addressable|market\s+(?:opportunity|is|of|worth|valued|value|expected)|industry"
               r"|CAGR|globally|worldwide|population|prevalence|according\s+to|source:|statista|gartner|mckinsey|forrester|idc|cdc|census)\b")
# Market-sizing wording strong enough that revenue terms near it ("SOM: $19M ARR") describe the market, not the company.
MARKET_SIZING_RE = rx(r"\b(?:TAM|SAM|SOM|market\s+size|market\s+sizing|(?:total\s+|serviceable\s+)?addressable(?:\s+market)?|serviceable\s+(?:available\s+|obtainable\s+)?market"
                      r"|obtainable\s+market|market\s+(?:opportunity|is\s+worth|of\s+\$|worth|valued)|\$[\d.,]+\s?[KMB]n?\s+(?:market|opportunity))\b")
MARKET_TITLE_RE =rx(r"(?<!to-)(?<!to\s)\b(?:market|problem|opportunity|competition|competitive|competitors|landscape|why\s+now|industry|trends?|macro)\b")
SKIP_TITLE_RE = rx(r"\b(?:team|leadership|founders?|management|advisors?|advisory|board|investors?|cap\s+table|disclaimer|legal"
                   r"|forward[- ]looking|contact|thank\s+you|appendix\s*$|q\s?&\s?a)\b")
FIRST_PERSON_RE = re.compile(r"\b(?:[Ww]e|[Oo]ur|us|[Ww]e've|[Ww]e're|[Oo]urs|WE|OUR)\b")  # case-sensitive "us" so "the US" is not first person
TRACTION_TITLE_RE = rx(r"\b(?:traction|revenue|customers?|clients?|metrics|kpis?|highlights|momentum|results|growth|validation|proof"
                       r"|commercial|progress|milestones?\s+(?:achieved|to\s+date)|pilots?|partners?|pipeline|adoption|users?|sales)\b")
TESTIMONIAL_RE = re.compile(r"[\"“](?P<quote>[^\"”]{25,})[\"”]\s*(?:[-–—]|\s)\s*(?P<who>[A-Z][^\"”]{2,90})")

# --- Metric detectors -----------------------------------------------------------------------------------
ENTITY_NOUNS = (r"customers?|clients?|accounts|buyers|brands|retailers|hospitals|health\s+systems|clinics|practices|pharmacies|schools"
                r"|districts|universities|restaurants|stores|merchants|enterprises|businesses|companies|organi[sz]ations|facilities"
                r"|payers|carriers|fleets|farms|labs|municipalities|cities|agencies|OEMs|distributors|dealers|operators|utilities"
                r"|manufacturers|banks|credit\s+unions|insurers|law\s+firms|firms|properties|venues|gyms|salons|employers|sites|locations")
USER_NOUNS = r"users|members|patients|players|learners|students|drivers|riders|shoppers|consumers|subscribers|creators|downloads|installs|sign[- ]?ups|registrations"


@dataclass(frozen=True)
class MetricRule:
    key: str
    label: str
    pattern: re.Pattern[str]
    count_nouns: str | None = None      # regex of nouns whose preceding number is the claim value
    money: bool = False                 # the claim value is a money figure
    demand_claim: bool = True           # False: supporting commercial metric (pricing, CAC, …)
    materiality: float = 3.0


RULES: list[MetricRule] = [
    MetricRule("arr", "ARR", rx(r"\bARR\b|annual(?:i[sz]ed)?\s+recurring\s+revenue|annual(?:i[sz]ed)?\s+run[- ]rate|run[- ]rate\s+revenue"), money=True, materiality=10),
    MetricRule("mrr", "MRR", rx(r"\bMRR\b|monthly\s+recurring\s+revenue"), money=True, materiality=10),
    MetricRule("bookings", "Bookings / contracted value", rx(r"\bbookings?\b|\bTCV\b|total\s+contract\s+value|contracted\s+revenue|committed\s+revenue|\bbacklog\b"), money=True, materiality=7),
    MetricRule("gmv", "GMV / transaction volume", rx(r"\bGMV\b|gross\s+merchandise|transaction\s+volume|payment\s+volume|\bTPV\b|gross\s+sales|gross\s+bookings"), money=True, materiality=6),
    MetricRule("revenue", "Revenue", rx(r"(?<!net\s)(?<!gross\s)\brevenues?\b(?!\s+(?:retention|churn|model|streams?|share|sharing|per|mix|pipeline|opportunit\w*|potential|cycle|operations|team|leader\w*))"
                                        r"|\bin\s+sales\b|\bsales\s+of\s+\$|\bturnover\b"), money=True, materiality=10),
    MetricRule("paid_pilots", "Paid pilots", rx(r"\bpaid\s+(?:pilots?|pocs?|proofs?[- ]of[- ]concept|trials?|evaluations?|pilot\s+programs?)\b|\b(?:pilot|poc)\s+(?:fees?|revenue)\b"),
               count_nouns=r"paid\s+(?:pilots?|pocs?|trials?|proofs?)|pilots?|pocs?", materiality=8),
    MetricRule("purchase_orders", "Purchase orders / deposits", rx(r"\bpurchase\s+orders?\b|(?-i:\bPOs?\b)(?![-\w])(?!\s+[Bb]ox)|\bdeposits?\b|\bpre-?orders?\b|\breservations?\b"),
               count_nouns=r"purchase\s+orders?|POs?|deposits?|pre-?orders?|reservations?", materiality=7),
    MetricRule("contracts", "Signed contracts", rx(r"\bsigned\s+(?:a\s+|an\s+|\d+\s+)?(?:[\w-]+\s+){0,3}(?:contracts?|agreements?|deals?|MSAs?)\b|\bcontracts?\s+signed\b|\bcontracted\s+with\b"
                                                   r"|\bexecuted\s+(?:[\w-]+\s+){0,2}(?:contracts?|agreements?)\b|\bawarded\s+(?:a\s+|an\s+)?(?:[\w-]+\s+){0,2}contracts?\b"
                                                   r"|\b(?:multi-year|supply|licen[cs]e|master\s+services|enterprise)\s+(?:contracts?|agreements?)\b|\bunder\s+contract\b"),
               count_nouns=r"(?:[\w-]+\s+){0,2}(?:contracts?|agreements?|deals?|MSAs?)", materiality=8),
    MetricRule("units_sold", "Units sold / orders", rx(r"\bunits?\s+(?:sold|shipped|delivered)\b|\b(?:devices|systems|products|kits|boxes|bottles|licenses)\s+sold\b"
                                                     r"|\bsold\s+[\d,.]+\s?[km]?\+?\s+\w+|\borders?\s+(?:fulfilled|shipped|placed|delivered)\b|\b[\d,]+\+?\s+orders\b"),
               count_nouns=r"units?|devices|systems|products|kits|boxes|bottles|licenses|orders", materiality=8),
    MetricRule("repeat", "Repeat purchases", rx(r"\brepeat\s+(?:purchases?|orders?|customers?|buyers?|purchase\s+rate)\b|\bre-?orders?\b|\breorder\s+rate\b|\bre-?purchase\w*\b|\bfollow[- ]on\s+orders?\b"), materiality=6),
    MetricRule("revenue_retention", "Revenue retention / renewals", rx(r"\bnet\s+(?:revenue|dollar)\s+retention\b|\bNRR\b|\bNDR\b|\bgross\s+(?:revenue|dollar)\s+retention\b|\bGRR\b"
                                                                     r"|\blogo\s+retention\b|\brenewal\s+rate\b|\brenew(?:ed|als?)\b|\bcustomer\s+retention\b"), materiality=6),
    MetricRule("expansion", "Expansion revenue", rx(r"\bexpansion\s+(?:revenue|rate|ARR)\b|\bupsell\w*\b|\bnet\s+expansion\b|\b(?:customers?|accounts?|clients?)\s+(?:have\s+)?expanded\b"
                                                  r"|\bexpanded\s+(?:their\s+)?(?:contracts?|deployments?|seats|licenses|spend)\b|\bland[- ]and[- ]expand\b"), materiality=5),
    MetricRule("churn", "Churn", rx(r"\bchurn\b|\battrition\b"), materiality=5),
    MetricRule("paying_customers", "Paying customers", rx(rf"\bpaying\s+(?:[\w-]+\s+)?(?:{ENTITY_NOUNS}|users|subscribers|members|patients|households|families)\b"
                                                        r"|\bpaid\s+(?:customers?|subscribers|users|accounts|members|subscriptions|seats|licenses)\b|\bcustomers?\s+(?:paying|under\s+contract)\b"),
               count_nouns=rf"(?:paying|paid)\s+(?:[\w-]+\s+)?(?:{ENTITY_NOUNS}|users|subscribers|members|patients|households|families|seats|licenses|subscriptions)",
               materiality=9),
    MetricRule("lois", "LOIs / MOUs", rx(r"\bLOIs?\b|letters?\s+of\s+(?:intent|interest|support|commitment)|\bMOUs?\b|memorand(?:um|a)\s+of\s+understanding"),
               count_nouns=r"(?:signed\s+|non-binding\s+|binding\s+)?(?:LOIs?|letters?\s+of\s+(?:intent|interest|support|commitment)|MOUs?)", materiality=7),
    MetricRule("pilots", "Pilots / trials", rx(r"\bpilots?\b|\bPOCs?\b|proofs?[- ]of[- ]concept|\btrials?\b|\bevaluations?\b|\bbeta\s+(?:customers|testers|sites|program)\b|\bdesign\s+partners?\b"),
               count_nouns=r"(?:active\s+|ongoing\s+|live\s+|unpaid\s+|free\s+)?(?:pilots?|POCs?|trials?|evaluations?|beta\s+(?:customers|sites)|design\s+partners?)", materiality=7),
    MetricRule("qualified_pipeline", "Qualified pipeline", rx(r"\bqualified\s+(?:pipeline|opportunit\w+|leads)\b|\bSQLs?\b|\bweighted\s+pipeline\b|\blate[- ]stage\s+(?:pipeline|opportunit\w+|deals|discussions|negotiations)\b"
                                                          r"|\bin\s+(?:final\s+|advanced\s+|contract\s+)?negotiations?\b|\bproposals?\s+(?:submitted|issued|out)\b|\bverbal(?:ly)?\s+commit\w*\b|\bshortlisted\b"),
               count_nouns=r"qualified\s+(?:opportunit\w+|leads|prospects)|SQLs?|opportunit\w+|deals|proposals?", materiality=6),
    MetricRule("pipeline", "Pipeline / discussions", rx(r"\bpipeline\b|\bin\s+(?:active\s+)?(?:discussions?|talks|conversations)\b|\b(?:conversations?|discussions?|meetings?)\s+with\b"
                                                      r"|\bexpressed\s+interest\b|\binterest\s+from\b|\bengaged\s+with\b|\bdemos?\s+(?:with|to|completed|delivered)\b|\bleads\b|\bprospects\b"),
               count_nouns=r"(?:[\w-]+\s+)?(?:opportunit\w+|leads|prospects|companies|organi[sz]ations|meetings|demos|conversations|discussions)", materiality=6),
    MetricRule("partnerships", "Partnerships", rx(r"\bpartner(?:ship)?s?\b|\bpartnered\b|\bstrategic\s+allian\w+|\bcollaborat\w+|\bteamed\s+with\b|\bdistribution\s+agreements?\b|\breseller\s+agreements?\b"),
               count_nouns=r"(?:[\w-]+\s+)?partner(?:ship)?s?", materiality=5),
    MetricRule("logos", "Named customers / logos", rx(r"\b(?:customers?|clients?)\s+(?:include|including|such\s+as|like)\b|\btrusted\s+by\b|\bselected\s+(?:customers|clients)\b"
                                                    r"|\bused\s+by\s+(?:teams\s+at|companies\s+like|leading)\b|\bbrands\s+we\s+work\s+with\b|\bfortune\s+(?:500|100|1000)\b|\benterprise\s+customers\b"),
               materiality=8),
    MetricRule("working_with", "Unspecified relationship", rx(r"\bworking\s+with\b|\bwork(?:s)?\s+with\b|\bengaged\s+by\b|\bin\s+use\s+at\b"), materiality=5),
    MetricRule("customers", "Customers", rx(rf"\b(?:{ENTITY_NOUNS})\b"), count_nouns=rf"(?:[\w-]+\s+)?(?:{ENTITY_NOUNS})", materiality=8),
    MetricRule("active_users", "Active users", rx(r"\b(?:DAU|MAU|WAU)s?\b|\b(?:daily|weekly|monthly)\s+active\s+(?:users|members|accounts)\b|\bactive\s+(?:users|accounts|members|patients|drivers|subscribers|learners|players)\b"),
               count_nouns=r"(?:DAU|MAU|WAU)s?|(?:daily|weekly|monthly)\s+active\s+\w+|active\s+\w+", materiality=6),
    MetricRule("waitlist", "Waitlist", rx(r"\bwait[- ]?list\w*\b|\bwaiting\s+list\b|\bpre-?registrations?\b|\bearly\s+access\s+(?:sign[- ]?ups|list)\b"),
               count_nouns=r"(?:[\w-]+\s+){0,2}(?:wait[- ]?list\w*|people|users|sign[- ]?ups|pre-?registrations?)", materiality=5),
    MetricRule("downloads", "Downloads / installs", rx(r"\bdownloads?\b|\binstalls?\b|\bapp\s+store\s+(?:rating|reviews)\b"), count_nouns=r"downloads?|installs?", materiality=5),
    MetricRule("users", "Users / registrations", rx(rf"\b(?:{USER_NOUNS})\b"), count_nouns=rf"(?:registered\s+|total\s+|cumulative\s+|free\s+)?(?:[\w-]+\s+)?(?:{USER_NOUNS})", materiality=5),
    MetricRule("usage", "Usage / engagement", rx(r"\bsessions?\b|\bengagement\b|\btime\s+(?:spent|in[- ]app)\b|\bminutes\s+per\b|\bmessages\s+sent\b|\btransactions\s+processed\b|\bAPI\s+calls\b"
                                                 r"|\bD(?:1|7|30|90)\s+retention\b|\b(?:user|cohort)\s+retention\b|\bdeployed\s+(?:at|in|across)\b|\bused\s+by\b|\blive\s+(?:at|in|across)\b|\busage\b|\bstickiness\b|\bNPS\b|\bretention\b"),
               materiality=4),
    MetricRule("growth", "Growth", rx(r"\bgrowth\b|\bgrew\b|\bgrowing\b|\bdoubled\b|\btripled\b|\bYoY\b|\bMoM\b|\bQoQ\b|%\s+(?:increase|growth)\b|\bincreased?\s+by\b|\bup\s+\d"), materiality=4),
    MetricRule("grants_awards", "Grants / awards", rx(r"\bgrants?\b|\bawards?\b|\bwinners?\b|\baccelerators?\b|\bSBIR\b|\bSTTR\b|\bnon-dilutive\b|\bprizes?\b"), materiality=2),
    # Supporting commercial metrics (not demand claims)
    MetricRule("concentration", "Customer concentration", rx(r"\b(?:top|largest|biggest)\s+(?:\d+\s+|one\s+|three\s+|five\s+|ten\s+)?(?:customers?|clients?|accounts?)\b.{0,40}%|\bconcentration\b|%\s+of\s+(?:revenue|ARR|sales)\b"), demand_claim=False),
    MetricRule("conversion_rate", "Conversion rate", rx(r"\bconversion\s+rates?\b|\bwin\s+rates?\b|\bclose\s+rates?\b|\b(?:pilot|trial|free)[- ]to[- ](?:paid|contract|production)\b|%\s+(?:of\s+)?(?:pilots?|trials?)\s+convert"), demand_claim=False),
    MetricRule("sales_cycle", "Sales cycle", rx(r"\bsales\s+cycles?\b|\btime\s+to\s+close\b"), demand_claim=False),
    MetricRule("cac", "CAC", rx(r"\bCAC\b|customer\s+acquisition\s+costs?|cost\s+per\s+(?:acquisition|install|lead)|\bCPA\b"), demand_claim=False),
    MetricRule("ltv", "LTV", rx(r"\bLTV\b|lifetime\s+value|\bCLV\b"), demand_claim=False),
    MetricRule("pricing", "Pricing / ACV", rx(r"\bpric(?:e|es|ing|ed)\b|\bper\s+(?:seat|user|month|year|location|unit|license|site)\b|/\s?(?:mo|month|yr|year|seat|user)\b|\bsubscription\s+fees?\b|\bACV\b|\bASP\b"
                                           r"|\baverage\s+(?:annual\s+|yearly\s+|monthly\s+)?(?:contract|deal|order|selling|revenue\s+per)\s*(?:value|size|price|customer|account|user)?\b|\bARPU\b|\bARPA\b"
                                           r"|\bpay(?:s|ing)?\s+(?:us\s+)?(?:approximately\s+|about\s+|around\s+|roughly\s+|~\s?)?\$\s?[\d.,]+\s?[kKmM]?\s+(?:per\s+|a\s+|/\s?)?(?:year|month|annually|monthly|yr|mo)\b"
                                           r"|\$\s?[\d.,]+\s?[kKmM]?\s+(?:per|a|each)\s+(?:year|month|customer|client|account|annually)\b"), demand_claim=False),
    MetricRule("channels", "Acquisition channels", rx(r"\bacquisition\s+channels?\b|\bdirect\s+sales\b|\binside\s+sales\b|\bself[- ]serve\b|\bproduct[- ]led\b|\breferrals?\b|\bpaid\s+(?:social|search|ads|acquisition)\b|\bSEO\b|\bchannel\s+partners?\b"), demand_claim=False),
]
RULES_BY_KEY = {rule.key: rule for rule in RULES}

# Which detected metric becomes the claim's primary metric when a clause matches several.
PRIMARY_ORDER = ["arr", "mrr", "revenue", "bookings", "paid_pilots", "purchase_orders", "contracts", "units_sold", "repeat",
                 "revenue_retention", "expansion", "paying_customers", "lois", "pilots", "gmv", "qualified_pipeline", "pipeline",
                 "working_with", "logos", "partnerships", "customers", "active_users", "waitlist", "downloads", "users", "churn",
                 "usage", "growth", "grants_awards"]

SECTOR_KEYWORDS: dict[str, list[str]] = {
    "B2B SaaS": ["saas", "software platform", "workflow", "subscription software", "enterprise software", "dashboard", "api"],
    "Fintech": ["fintech", "payments", "lending", "banking", "credit", "insurance", "insurtech", "wealth", "accounting"],
    "Healthcare / Digital Health": ["health", "patients", "clinic", "hospital", "clinical", "care", "provider", "payer", "telehealth"],
    "Medical Devices / Diagnostics": ["device", "diagnostic", "fda", "510(k)", "medtech", "assay", "sensor"],
    "Biotech / Therapeutics": ["therapeutic", "drug", "molecule", "preclinical", "phase 1", "phase 2", "ind", "biotech"],
    "Consumer / D2C": ["consumer", "d2c", "dtc", "brand", "shoppers", "e-commerce", "retail", "subscription box"],
    "Marketplace": ["marketplace", "two-sided", "buyers and sellers", "gmv", "take rate"],
    "Climate / Energy": ["climate", "carbon", "energy", "solar", "battery", "emissions", "grid", "ev charging"],
    "Logistics / Supply Chain": ["logistics", "freight", "supply chain", "warehouse", "fleet", "shipping", "last-mile"],
    "Education": ["education", "edtech", "students", "schools", "learners", "teachers", "district"],
    "AI / Data": ["artificial intelligence", " ai ", "machine learning", "llm", "computer vision", "data platform"],
    "Cybersecurity": ["cybersecurity", "security", "threat", "zero trust", "soc 2", "identity"],
    "Real Estate / Proptech": ["real estate", "property", "proptech", "tenants", "landlords", "construction"],
    "Food / Agriculture": ["food", "agriculture", "farm", "restaurant", "grocery", "agtech"],
    "Hardware / Robotics": ["hardware", "robot", "robotics", "drone", "manufacturing", "iot"],
}

STAGE_RE = rx(r"\b(pre-?seed|seed(?:\s+extension)?|series\s+[a-e]\b(?:\s+extension)?|bridge\s+round|growth\s+round)")
RAISE_RE = rx(r"\b(?:raising|raise|seeking|ask(?:ing)?|round\s+of|investment\s+of|funding\s+(?:round\s+)?of|we\s+are\s+raising|capital\s+raise|round\s+size)\b")
GENERIC_TITLE_RE = rx(r"^(?:pitch\s*deck|investor\s+(?:presentation|deck|update)|confidential|company\s+overview|overview|deck|presentation"
                      r"|series\s+[a-e]|seed(?:\s+round)?|pre-?seed|welcome|introduction|executive\s+summary|\d{4})$")
