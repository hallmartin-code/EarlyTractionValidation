# Traction Validation Review — Document Structure Template

This is the canonical structure of every Traction Validation Review the application generates. It defines:

- the page geometry;
- the sections and their order;
- every field slot and the format of its value;
- the fixed vocabularies each slot draws from;
- the rules for what may appear.

It also lists the fields that must be analysed from each pitch deck to populate the page and the structured JSON.

No company, deck, figure or analysis result appears here. Slots are written as placeholders.

**Companion artefacts:** [`traction_validation_TEMPLATE.pdf`](traction_validation_TEMPLATE.pdf) is the same structure rendered as a blank one-page PDF. [`traction_validation_TEMPLATE.png`](traction_validation_TEMPLATE.png) is its preview.

**Source of truth:** [`traction_validation/reports/report_template.py`](../traction_validation/reports/report_template.py) builds the blank structure. It is drawn by `pdf_generator.generate_pdf()`, the same function that draws real reports, so the template cannot describe a layout the application does not produce. [`tests/test_report_template.py`](../tests/test_report_template.py) asserts that:

- the template and a live report carry identical sections, columns and fixed text;
- the template contains no company or analysis data;
- every list is shown at full extent.

Regenerate the PDF after any layout change:

```bash
python -m traction_validation.cli template                     # writes templates/traction_validation_TEMPLATE.pdf
python -m traction_validation.cli template path/to/other.pdf --preview
```

---

## 1. Document envelope

| Property | Value |
| --- | --- |
| Title | `TRACTION VALIDATION REVIEW` |
| Page size / orientation | US Letter, portrait (612 × 792 pt) |
| Page count | **Exactly 1**, always. Checked after every render |
| Margins | 36 pt (0.5") left and right, 34 pt top, 38 pt bottom (footer zone). Content width 540 pt, content frame 720 pt |
| Typeface | Open Sans (Regular / SemiBold / Bold / Italic), embedded; Helvetica fallback |
| Background | Clean white page; soft grey (`#F3F5F8`) panels; no photographs or decorative graphics |
| Colour role | Restrained status indicators only. Every level, status, confidence and conclusion is also stated in words |
| Overflow handling | Composed at text budget level 0, measured, and recomposed at levels 1 → 5 until it fits and passes QC. See the table below |
| Layout QA | After rendering, see §18 |

### Text budget levels

Five investor questions are always shown at every level.

| Level | Body pt | Headline claims | Breakdown rows | Findings | Flags | Claim chars | Cell chars | Finding chars | Question chars | Flag chars | Section gap pt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 7.6 | 5 | 7 | 5 | 5 | 150 | 120 | 230 | 260 | 150 | 5.0 |
| 1 | 7.3 | 5 | 6 | 5 | 5 | 135 | 105 | 210 | 240 | 135 | 4.2 |
| 2 | 7.1 | 4 | 6 | 4 | 4 | 125 | 95 | 190 | 230 | 125 | 3.6 |
| 3 | 6.9 | 4 | 5 | 4 | 4 | 115 | 85 | 170 | 210 | 115 | 3.0 |
| 4 | 6.7 | 3 | 5 | 3 | 3 | 105 | 75 | 150 | 190 | 105 | 2.6 |
| 5 | 6.5 | 3 | 4 | 3 | 3 | 95 | 65 | 135 | 170 | 95 | 2.2 |

Text is truncated at sentence or word boundaries (`…`). No text is ever set below 6.5 pt.

### Type scale

| Element | Size | Weight / colour |
| --- | --- | --- |
| Eyebrow (`TRACTION VALIDATION REVIEW`) | 8.2 pt | Bold, teal |
| Company name | 15.5 pt | Bold, navy |
| Meta and source lines | body − 0.4 pt (≥ 6.5) | Labels SemiBold, values Regular, muted |
| Score | 24 pt, leading 31 pt (`/100` at 9 pt, muted) | Bold, navy, centred |
| `TRACTION CREDIBILITY` score label | body − 0.4 pt | Regular, muted, centred |
| Conclusion pill | 7.4 pt | Bold, white on conclusion colour, 138 pt wide |
| Section headings | max(7, body) pt | Bold, navy, upper case, 0.7 pt navy rule below |
| Body text | 7.6 → 6.5 pt, leading × 1.27 | Regular, ink |
| Table cells | body − 0.2 pt, leading × 1.22 | Regular, ink; table header Bold white on navy |
| Level badges (`L5` … `L0`) | 6.8 pt | Bold, white on level colour |
| Footer | 7 pt | Regular, muted, centred |

### Colour palette

| Role | Hex |
| --- | --- |
| Navy (headings, rules, table header, score) | `#0B1526` |
| Ink (body text) | `#1F2A37` |
| Muted (labels, slide refs, notes) | `#5C6E86` |
| Rule lines | `#D5DCE5` |
| Soft panel fill (score panel, alternating rows, bottom line) | `#F3F5F8` |
| Teal (eyebrow, finding bullets) | `#1B7F7C` |
| Level L5 / L4 / L3 / L2 / L1 / L0 | `#1E6E4E` / `#2F7F74` / `#3F6792` / `#8A6A2F` / `#7C8796` / `#B42318` |
| Conclusion SUBSTANTIATED / MOSTLY / REQUIRES VERIFICATION / OVERSTATED / INSUFFICIENT | `#1E6E4E` / `#1B7F7C` / `#A15C07` / `#B42318` / `#4B5563` |
| Confidence High / Medium / Low | `#1E6E4E` / `#A15C07` / `#B42318` |
| Status RED FLAG / VERIFY / CLEAR | `#B42318` / `#A15C07` / `#1E6E4E` |
| Component bar fill (< 34% / 34–66% / ≥ 67% of component max) | `#B42318` / `#A15C07` / `#1E6E4E`; track `#E3E8EF` |

---

## 2. Placeholder and evidence conventions

| Notation | Meaning |
| --- | --- |
| `[UPPER CASE IN BRACKETS]` | Text supplied by the analysis |
| `XX` | Traction Credibility Score, 0–100 |
| `NN` | Score component, 0 – component maximum |
| `N` | Count |
| `$X.XM` / `$XK` | Currency, auto-scaled and abbreviated (`$450K`, `$1.2M`, `$3B`); `USD assumed` recorded when the deck omits the symbol |
| `XX%` | Percentage |
| `S#` | Slide reference(s): `S5` or `S2, S5` (up to four, then `…`) |
| `L#` | Evidence level `L0`–`L5` |
| `[MONTH D, YYYY]` | Long-form date |
| `…` | Truncation applied by the text budget |

### Evidence status words (JSON and PDF)

| Word | Rule |
| --- | --- |
| `NOT DISCLOSED` | Printed literally when the deck does not provide the information. Never blank, never estimated |
| `REQUIRES VERIFICATION` | The deck provides the information, but it is ambiguous or insufficiently supported |
| `DISCLOSED` | The deck states the information clearly (revenue-quality attributes only) |
| Assumption | Every calculation or classification that relies on an inference records it in `assumptions` |

---

## 3. Section order

```
┌──────────────────────────────────────────────────────────────────────────┐
│ 1  HEADER        eyebrow · company · sector | stage | raise · source line │
│                  score panel: XX/100 · conclusion pill · commercial stage │
├──────────────────────────────────────────────────────────────────────────┤
│ 2  TRACTION CREDIBILITY   7 component bars (77 pt each) + rationale        │
├──────────────────────────────────────┬───────────────────────────────────┤
│ 3  WHAT THE COMPANY CLAIMS (262 pt)  │ 4  WHAT THE EVIDENCE SHOWS (264 pt) │
│    up to 5 numbered claims           │    6 level rows L5 → L0             │
├──────────────────────────────────────┴───────────────────────────────────┤
│ 5  TRACTION BREAKDOWN     5 columns, up to 7 rows                          │
├──────────────────────────────────────┬───────────────────────────────────┤
│ 6  KEY FINDINGS (262 pt)             │ 7  RED FLAGS / VERIFICATION ITEMS   │
│    up to 5 bullets                   │    up to 5 items                    │
├──────────────────────────────────────┴───────────────────────────────────┤
│ 8  INVESTOR QUESTIONS     exactly 5, numbered                              │
├──────────────────────────────────────────────────────────────────────────┤
│ 9  BOTTOM LINE            shaded box, conclusion-coloured left rule        │
├──────────────────────────────────────────────────────────────────────────┤
│ 10 FOOTER   rule · confidential line + TEN Capital footer + logo           │
└──────────────────────────────────────────────────────────────────────────┘
```

- The column gutter is 14 pt.
- Section headings carry a top gap equal to the budget's section gap (5.0 → 2.2 pt).
- Sections 1–9 flow top-down in a single frame. The footer is drawn in the fixed bottom margin.

---

## 4. Section 1 — Header

```
TRACTION VALIDATION REVIEW                               ┌────────┬──────────────────────┐
[COMPANY NAME]                                           │ XX/100 │ [CONCLUSION]          │
Sector: [SECTOR] (inferred) · Stage: [STAGE] · Raise: $X.XM ([INSTRUMENT])  │ TRACTION│ Commercial stage:   │
Source: [DECK FILE NAME] · N slides · model: [BUSINESS MODEL] · engine: [ENGINE]  │ CREDIBILITY │ [COMMERCIAL STAGE] │
                                                         └────────┴──────────────────────┘
```

Column widths: left text block 310 pt; score panel 230 pt (score cell 78 pt, verdict cell 146 pt).

| Slot | Format | Populated from | Rule |
| --- | --- | --- | --- |
| Eyebrow | Fixed text | — | Never changes |
| `[COMPANY NAME]` | Text, ≤ 46 chars | `company.name` | Slide-1 title or short first statement. Falls back to the cleaned file name |
| `[SECTOR]` | Text, ≤ 30 chars + ` (inferred)` | `company.sector` | Keyword inference (needs ≥ 3 keyword hits), so always suffixed `(inferred)`; `NOT DISCLOSED` otherwise |
| `[STAGE]` | Round name, ≤ 36 chars | `company.stage` | Pre-Seed · Seed · Seed Extension · Series A–E · Bridge Round · Growth Round |
| `$X.XM ([INSTRUMENT])` | Currency + instrument | `company.raise_amount` | From "raising / seeking / ask / round of" statements; prior funding is excluded. Instrument: SAFE · Post-Money SAFE · Convertible Note · Priced Round · Preferred Equity · Equity |
| `[DECK FILE NAME]` | ≤ 46 chars | `document.filename` | Sanitised upload name |
| `N slides` | Count | `document.slide_count` | — |
| `[BUSINESS MODEL]` | Text | `company.business_model` | `[B2B \| B2C] [marketplace] [subscription / recurring \| transactional / one-time]`, or `NOT DISCLOSED` |
| `[ENGINE]` | `rules` or `Claude ([MODEL])` | `engine` | — |
| `XX` | Integer 0–100 | `score.total` | Sum of the seven components (§15.1) |
| `[CONCLUSION]` | Pill | `assessment.conclusion` | Vocabulary §16.5, coloured per §1 |
| `[COMMERCIAL STAGE]` | Text | `score.stage` | Vocabulary §16.4 |

---

## 5. Section 2 — Traction Credibility

Seven equal columns (≈ 77 pt). Each shows a label with `NN/max` and a 3.2 pt score bar filled to score ÷ max. A rationale paragraph follows.

| # | Label | Max | Component key |
| --- | --- | --- | --- |
| 1 | Paying demand | 25 | `paying_demand` |
| 2 | Revenue quality | 20 | `revenue_quality` |
| 3 | Customer validation | 15 | `customer_validation` |
| 4 | Retention / repeat | 10 | `retention` |
| 5 | Growth evidence | 10 | `growth` |
| 6 | Evidence quality | 10 | `evidence_quality` |
| 7 | Claim consistency | 10 | `consistency` |

**Rationale** (`assessment.rationale`) is exactly three sentences:

| Sentence | Pattern |
| --- | --- |
| 1 | `The strongest evidence is [CLAIM BRIEF] (S#), classified L# ([level name]).`, or `The deck makes no identifiable traction claims.` |
| 2 | Conclusion-specific (below) |
| 3 | `Score XX/100; commercial stage: [COMMERCIAL STAGE].` |

Sentence 2 by conclusion:

| Conclusion | Sentence 2 |
| --- | --- |
| OVERSTATED | `The presentation overstates it: [TOP RED FLAG TITLE].` |
| SUBSTANTIATED | `Revenue and customer figures are dated, consistent across slides and supported by retention or growth data.` |
| MOSTLY SUBSTANTIATED | `Figures are broadly consistent, but N item(s) still need verification.` (or the no-verification variant) |
| INSUFFICIENT | `There is too little dated, quantified evidence of commercial demand to judge the traction story.` |
| REQUIRES VERIFICATION | `Key support is missing ([UP TO 3 NOT-DISCLOSED ATTRIBUTES]) and N item(s) need verification.` |

---

## 6. Section 3 — What the Company Claims (left, 262 pt)

```
1. “[EXACT TRACTION CLAIM AS WORDED IN THE DECK]” S#
2. …
5. …
```

| Rule | Value |
| --- | --- |
| Source | `assessment.headline_claim_ids` (up to 5; budget may show 3–5) |
| Selection | Claims ordered by materiality (§14.2). One per metric; grants/awards excluded; duplicate metric + value skipped |
| Text | Verbatim claim wording, in curly quotes, ≤ claim chars |
| Empty state | `No identifiable traction claims were found in the deck text.` |

---

## 7. Section 4 — What the Evidence Shows (right, 264 pt)

One row per evidence level. Each row has a coloured level badge (17 pt) and `[BUCKET LABEL]: [SUMMARY]`.

| Badge | Bucket label (fixed) | Summary content |
| --- | --- | --- |
| L5 | Confirmed paying demand | `[VALUE] [NOUN] (S#, S#); …` for L5 claims with paying demand `YES`. **Always shown**; when empty: `NOT DISCLOSED: no claim establishes paying customers or recognized revenue.` Suffix `(all low confidence)` when every member is Low |
| L4 | Paid pilots, orders & signed contracts | L4 claims |
| L3 | Unpaid pilots, trials & identifiable usage | L3 claims |
| L2 | LOIs, partnerships & qualified pipeline | L2 claims |
| L1 | Users, downloads & stated pipeline | L1 claims |
| L0 | Unsupported or unclear claims | `N claim(s): [BRIEFS]` |

| Rule | Value |
| --- | --- |
| Brief format | `[VALUE] [METRIC NOUN]`, plus `([PERIOD])` for dated revenue. Identical figures on several slides merge into one brief (`(S2, S5)`) |
| Reclassified revenue wording | Described by what it is: `in LOIs/MOUs`, `pipeline`, `pilot revenue`, `contracted value` |
| Per row | Up to 3 briefs, then `; +N more`; ≤ cell chars + 30 |
| Empty levels L4–L0 | Row omitted. A muted line `Not claimed: [LABELS].` follows the table |

---

## 8. Section 5 — Traction Breakdown (full width)

| Column | Width | Cell format |
| --- | --- | --- |
| **Metric** | 66 pt | `[METRIC]`, ≤ 30 chars. Revenue metrics that were reclassified show `LOIs (described as revenue)`, `Pipeline (described as revenue)`, `Pilot revenue`, `Contracted value` or `Bookings / orders` |
| **Claimed** | 150 pt | **`[VALUE]`** (SemiBold; `—` when unquantified) then muted `[CLAIM EXCERPT] (S#)` |
| **Evidence** | 162 pt | Parts joined by `; `, ≤ cell chars. See the order below |
| **Classification** | 106 pt | `L# [SHORT CATEGORY]`, level in its colour. A second red line reads `Overstated wording` when the terminology is flagged |
| **Confidence** | 56 pt | `High` / `Medium` / `Low`, coloured |

Evidence parts, in order:

1. `[OVERSTATEMENT NOTE]`, when flagged.
2. `Corroborated S#`, or `Reconciles with deck figures`.
3. `Dated: [PERIOD]`, or `Undated`.
4. `Named: [A], [B] +N`.
5. The terminology note, or `Assumption: [FIRST ASSUMPTION]`, when not flagged.

| Rule | Value |
| --- | --- |
| Header row | Navy fill, white Bold text |
| Body rows | Alternating white / soft fill, 0.35 pt rules |
| Row selection | Headline claims first, then the most material remaining claims with a distinct (metric, category, named) kind. Up to 7 rows (budget 4–7) |
| Empty state | One row: `— · No traction claims identified · NOT DISCLOSED · — · —` |

---

## 9. Section 6 — Key Findings (left, 262 pt)

Up to five teal-bulleted findings (`•`), each ≤ finding chars, in this order when applicable:

| # | Finding | Pattern |
| --- | --- | --- |
| 1 | Paying demand | `Paying demand is evidenced by [BRIEFS]; paying customers: N ([basis]).` or `Paying demand is claimed ([BRIEFS]) but does not hold up: [REVENUE RED FLAG].` or `No paying customers or recognized revenue are evidenced; the strongest evidence is [BRIEF] (L#).` |
| 2 | Overstated headline wording | `N of N headline claims use stronger language than the evidence supports; e.g. [BRIEF] is [category].` |
| 3 | Revenue reconciliation / quality | `Recurring revenue does not reconcile: [DETAIL]` · `Recurring revenue reconciles with deck figures: [DETAIL]` · `Revenue quality is thinly supported: [ATTRIBUTES] not disclosed.` |
| 4 | Retention | `No retention, churn, renewal or repeat-purchase data, so repeatability is unproven.` or `Retention evidence: [EVIDENCE].` |
| 5 | Non-revenue indicators | `Non-revenue indicators ([BRIEFS]) show interest but not willingness to pay: [VANITY REASON]` |

---

## 10. Section 7 — Red Flags / Verification Items (right, 264 pt)

```
[RED FLAG | VERIFY] [ISSUE — CONSISTENCY CHECK AND THE CONFLICTING OR UNSUPPORTED FIGURES] S#
```

| Rule | Value |
| --- | --- |
| Source | `assessment.priority_issue_ids`: non-CLEAR issues, RED FLAG first, then by the materiality of related claims. Up to 6 stored; 3–5 shown |
| Status word | Bold, `RED FLAG` in red, `VERIFY` in amber |
| Title | ≤ flag chars |
| Slides | Muted `S#` list |
| Empty state | `CLEAR No red flags or verification items identified.` plus up to two `CLEAR [TITLE]` lines |

---

## 11. Section 8 — Investor Questions (full width)

Exactly five numbered questions (`1.` … `5.`), each ≤ question chars. Questions request concrete evidence.

| Priority source | Base priority |
| --- | --- |
| RED FLAG issue question | 100 + claim materiality |
| VERIFY issue question | 60 + claim materiality |
| Headline claim at L≤3, overstated, or L5 below High confidence | 55 + materiality (+8 when overstated) |
| No commitments at all: willingness-to-pay evidence request | 58 |
| Revenue period not disclosed | 52 |
| Paying customer count not disclosed | 50 |
| Concentration not disclosed | 48 |
| Retention and churn not disclosed | 46 |
| Fallback evidence bank (monthly revenue, customer register, references, pilot conversion, LOI terms, active users, pipeline conversion, dated KPI table, activity log, price acceptance, customer contacts) | 30 → 14 |

Questions are de-duplicated by text and by overlapping claim ids.

---

## 12. Section 9 — Bottom Line (full width)

A shaded box with a 2.6 pt left rule in the conclusion colour:

```
[CONCLUSION]. [2–3 SENTENCES: GENUINE TRACTION DEMONSTRATED · WHAT IS OVERSTATED OR UNPROVEN · EVIDENCE REQUIRED]
```

| Conclusion | Pattern |
| --- | --- |
| SUBSTANTIATED | `The deck demonstrates genuine commercial traction at the [stage] stage: [BRIEFS], with figures that are dated and consistent across slides. Remaining diligence is confirmatory.` |
| MOSTLY SUBSTANTIATED | `Commercial traction is real but not fully evidenced: [BRIEFS]. Review the evidence requested in the investor questions ([EVIDENCE]) before relying on the figures.` |
| OVERSTATED | `The traction story overstates the evidence ([UP TO 2 RED FLAG TITLES]). Verifiable commercial progress: [RELIABLE PAYING BRIEFS \| pilots and commitments (…) \| no paying demand that reconciles with the deck's own figures]. Treat the company as [stage]-stage until the evidence requested in the investor questions ([EVIDENCE]) has been provided and reconciled.` |
| INSUFFICIENT | `The deck does not provide enough evidence to establish commercial demand; the strongest indicators are [BRIEFS]. Obtain the evidence requested in the investor questions ([EVIDENCE]) before forming a view on traction.` |
| REQUIRES VERIFICATION | `The deck points to [BRIEFS] (annualized $X.XM), but the supporting detail is incomplete. The traction story is plausible at the [stage] stage only once the evidence requested in the investor questions ([EVIDENCE]) has been reviewed.` |

`[EVIDENCE]` is the first evidence item requested by investor question 1. Figures involved in a revenue red flag are never presented as verified.

---

## 13. Section 10 — Footer

```
──────────────────────────────────────────────────────────────── (0.5 pt rule at y = 31 pt)
Confidential – for recipients only.   Traction Validation Review   1   Compiled on [MONTH D, YYYY] by TEN Capital Network  [LOGO]
```

| Slot | Rule |
| --- | --- |
| Footer line | Single centred line, Open Sans 7 pt, muted, baseline y = 20 pt. Follows the TEN Capital standard `[Document Title]   [PAGE#]   Compiled on [DATE] by TEN Capital Network   [TEN Capital logo]`, prefixed with the confidential notice |
| Logo | `TEN_Capital_logo_footer.png`, 48 × 17.9 pt, 6 pt after the text |
| Page number | Always `1` |

---

## 14. Fields analysed per deck

Every report is populated from one analysis record (`models/schemas.py:TractionAnalysis`). These fields must be produced for every future analysis.

### 14.1 Company profile (`company`)

Each field is a `DataPoint {value, slides[], excerpt}`. `value` is `NOT DISCLOSED` when absent.

| Field | Rule |
| --- | --- |
| `name` | Slide-1 title or short first statement (non-generic), else the cleaned file name |
| `sector` | Keyword inference across the deck |
| `stage` | Round name near raise or round wording, or on slides 1–2 |
| `raise_amount` | First money figure in a raise statement + instrument |
| `business_model` | Recurring vs transactional wording counts (≥ 2 hits and ≥ 1.5× the other), B2B vs B2C wording, marketplace wording |

### 14.2 Traction claim (`claims[]`: `TractionClaim`)

| Field | Content |
| --- | --- |
| `id` | `C01`, `C02` … in slide order |
| `claim` | Exact deck wording |
| `slide` / `slides[]` / `slide_title` / `in_notes` | Provenance; `slides` gains corroborating slides |
| `metric` / `metric_label` | Demand metric (§16.2) |
| `value_text` / `value` / `unit` | `usd` · `count` · `percent` · `multiple` · `days` · `months` |
| `money_value` / `count_value` | Money figure and count found in the claim |
| `currency_assumed` | True when a figure such as `1.2M ARR` has no symbol |
| `time_period` / `period_basis` | Period text or `NOT DISCLOSED`; basis `point_in_time` · `period` · `cumulative` · `run_rate` · `not_disclosed`. A slide-level "as of" date is marked `(slide-level)` |
| `counterparties[]` | Organisation names from the claim or name-list slide |
| `supporting_evidence[]` | `EvidenceItem {slide, excerpt, relation, note, in_notes}`; relation `stated` · `corroborates` · `contradicts` · `context` |
| `category` / `category_label` | §16.1 |
| `evidence_level` / `evidence_level_name` | 0–5, §16.3 |
| `paying_demand` | `YES` · `NO` · `REQUIRES VERIFICATION` |
| `misleading_terminology` / `terminology_note` | Whether wording overstates the evidence, and why |
| `missing_information[]` | Items needed to validate the claim (§14.4) |
| `diligence_question` | Claim-level evidence request |
| `confidence` | High · Medium · Low (§14.12) |
| `assumptions[]` | Every inference used |
| `classification_basis` | Textual signal that drove the classification |
| `source` | `rules` · `llm` · `rules+llm` |
| `materiality` | Rule weight + 1.5 when quantified + 1 on a traction-titled slide + 0.5 on slides 1–3 − 1.5 in speaker notes + 0.5 when overstated − 2.5 for table rows |

**Units scanned for claims:**

- sentences and clauses;
- KPI tiles (a figure joined to its label);
- table cells (time-series and KPI tables);
- chart series;
- name-list slides;
- image-only logo slides;
- speaker notes.

**Excluded from claims:**

- team, advisor, investor, cap-table, legal and contact slides;
- market-size, problem and competitor statements without first-person or relationship wording;
- slide titles repeated as body text;
- statements containing "pre-revenue";
- forward-looking statements (§14.6).

### 14.3 Classification guardrails

| Deck wording | Category / level |
| --- | --- |
| ARR / MRR with a figure | Recurring paying customers, L5 |
| Revenue with a figure and period | Recurring or one-time paying, L5. Basis from claim → slide → deck model (assumption recorded); unknown basis is one-time |
| Revenue without a figure or period | Revenue claimed without sufficient detail, L0 |
| Revenue wording + LOI | LOI/MOU, L2, overstated |
| Revenue wording + pipeline / potential | Pipeline, L1–2, overstated |
| Revenue from pilots | Paid pilot, L4 (overstated when stated as ARR/MRR) |
| Contracted / committed / signed revenue | Signed contract, L4, overstated |
| Paid pilot | L4 |
| Pilot / trial / POC without stated payment | Unpaid pilot, L3, payment REQUIRES VERIFICATION |
| Purchase orders / deposits / pre-orders | Purchase order, L4 |
| Bookings | Purchase order, L4 (never recognized revenue) |
| Signed contract | L4 (overstated when only "contracted with") |
| LOI / MOU | L2 (overstated when described as contract, customer, order or revenue) |
| Partnership | L2 |
| Qualified pipeline | L2 |
| Pipeline / discussions / interest | L1 |
| Logos, "customers include", Fortune 500 without payment wording | Other, L0, overstated |
| "Working with" | Other, L0, overstated |
| Customer count with payment wording | Paying, L5 |
| Customer count on the same slide as a revenue figure | Paying, L5, with a recorded assumption |
| Customer count alone | Other, L0 |
| Customers counted with pilots or LOIs | Pilot or LOI category, overstated |
| Units sold / orders | One-time paying, L5 |
| Units shipped / deployed | Other, L0 |
| NRR / GRR / renewal / logo retention / churn / repeat / expansion | Recurring (or one-time) paying, L5 |
| Active users | Usage, L1 |
| Usage at identifiable organisations | Usage, L3 |
| Waitlist | Users, L2 |
| Downloads / registered users | Users, L1 |
| GMV / transaction volume | Other, L3 (overstated when called revenue) |
| Growth rate without base | Revenue growth L0; user growth L1 |
| Grants / awards / accelerators | Other, L1 |
| Clinical trials | Not a commercial pilot; excluded |

Claude-proposed classifications are accepted only when:

- they are more conservative; or
- they keep the same level; or
- they raise the level to no more than the wording cap, where the cap is ≥ 2.

The wording cap is LOI 2 · pipeline 2 · unpaid pilot 3 · payment wording 5 · commitment wording 4 · pilot / usage / GMV 3 · partnership / waitlist 2 · otherwise 1.

### 14.4 Missing information per claim

| Category | Items checked |
| --- | --- |
| Recurring paying | Measurement date / period · paying customer count · concentration · churn / retention · recognized vs contracted split |
| One-time paying | Revenue period · recurring vs one-time split · repeat purchase rate · concentration |
| Paid pilot | Pilot fees and duration · conversion terms |
| Unpaid pilot | Payment status · success criteria and timeline · conversion commitment |
| Signed contract | Contract value and term · revenue start date · termination rights |
| Purchase order | Order value and delivery date · payment and cancellation terms |
| LOI / MOU | Binding status · stated volume / price · conditions to conversion |
| Partnership | Commercial terms · revenue produced |
| Qualified pipeline | Stage definitions and weighting · historical conversion |
| Unqualified pipeline | Qualification criteria · named accounts and stages · historical conversion |
| Users | Active users · cohort retention · paid conversion |
| Usage | Metric definition · link to paid conversion or revenue |
| Unsupported revenue | Revenue figure and period · source of revenue |
| Other | Commercial relationship / payment status · period |

Plus `Take rate / net revenue` for GMV and `Quantified figure` when unquantified. Items the deck discloses elsewhere are omitted.

### 14.5 Supporting metrics (`supporting_metrics[]`)

Commercial context that is not itself a demand claim: `{key, label, value_text, value, slide, excerpt, in_notes}`.

| Key | Content |
| --- | --- |
| `pricing` | Price, per-unit price, ACV, ASP, ARPA/ARPU, "pays $X per year/month" |
| `concentration` | Largest / top-N customer share |
| `conversion_rate` | Conversion, win, close, pilot-to-paid, trial-to-paid rates |
| `sales_cycle` | Days (weeks and months converted) |
| `cac` | Customer acquisition cost |
| `ltv` | Lifetime value |
| `channels` | Acquisition channels |

### 14.6 Forecasts and time series

| Record | Fields | Rule |
| --- | --- | --- |
| `forecasts[]` | `slide`, `excerpt`, `metric`, `value_text` | See the forecast rules below |
| `time_series[]` | `label`, `slide`, `points[{period, value, is_forecast, display}]`, `labeled_forecast` | Tables and charts with ≥ 2 period columns. Future or `E/F/P`-suffixed periods are forecasts |

A statement is a forecast when:

- it has projection, target or plan wording;
- it has only future years and no achievement wording; or
- it sits on a projections, plan, use-of-funds or ask slide without achievement wording.

A current figure before the forecast wording is kept as a claim. Forecasts are never traction.

### 14.7 Customer evidence (`customer_evidence`)

| Field | Content |
| --- | --- |
| `customer_counts[]` | `{label, value, period, slide, excerpt, payment_linked}` |
| `paying_customer_count` / `paying_customer_basis` | See the precedence below |
| `named_counterparties[]` | `{name, relationships[], slides[], conflicting}`. Relationship: paying customer · customer (relationship not stated) · signed contract · paid pilot · pilot/trial · purchase order · LOI/MOU · partner · pipeline/prospect · user · user organization · working with (unspecified) |
| `logo_slides[]` | Slides with logo or name-list customer claims |
| `testimonials[]` | Attributed quotes `{slide, excerpt}` |
| `concentration` / `concentration_slides[]` | Stated concentration, or `NOT DISCLOSED` |

Paying customer count precedence:

1. Stated paying count.
2. A customer count with payment wording or on a revenue slide (marked assumed).
3. The number of named paying customers (marked minimum).

A counterparty is conflicting when it is presented as a customer on one slide and as a pilot, LOI, pipeline, partner or unspecified relationship on another.

### 14.8 Revenue evidence (`revenue_evidence`)

| Field | Content |
| --- | --- |
| `revenue_claimed` | Any revenue, ARR, MRR, pilot revenue or contracted value |
| `figures[]` | `{kind, value, value_text, period, period_basis, slide, excerpt, claim_id}`; kind `revenue` · `arr` · `mrr` · `bookings` · `gmv` · `contracted` · `pilot_revenue` |
| `annualized_revenue` / `annualized_basis` | Latest ARR → MRR × 12 → dated revenue (quarter × 4, month × 12, YTD as stated) |
| `implied_acv` | `≈$XK per customer per year ($X.XM ÷ N customers; calculation)` |
| `reconciliations[]` | `{description, claimed, implied, ratio, status, assumptions[], slides[]}` |
| `quality_tests[]` | `{attribute, status, detail, slides[]}` for the 13 attributes below |

| # | Attribute | DISCLOSED when | REQUIRES VERIFICATION when |
| --- | --- | --- | --- |
| 1 | Revenue period | A figure has a dated, non-cumulative period | Only undated, slide-level or cumulative figures |
| 2 | Recognized vs contracted | Recognized / invoiced / audited wording on the claim or slide | Contracted or booked value shown without separation |
| 3 | Recurring vs one-time | Basis stated on the figure | Basis inferred from the business model |
| 4 | Paying customer count | Stated | Assumed or minimum |
| 5 | Average contract / customer value | ACV / ARPA / ASP stated | Only implied by calculation |
| 6 | Paid pilot vs production revenue | Both reported separately | Pilots exist but revenue is not split, or only pilot revenue |
| 7 | Customer concentration | Stated | — |
| 8 | Repeat purchases | L5 repeat claim | — |
| 9 | Renewals / retention | L5 NRR / GRR / renewal / logo retention | — |
| 10 | Expansion | Expansion claim or NRR | — |
| 11 | Churn | Churn, GRR or logo retention | — |
| 12 | Growth rate | Revenue for ≥ 2 periods (claims, "from … to", or series) | Growth rate without base |
| 13 | ARR/MRR consistency | Every reconciliation CLEAR | Red flag, partial, or untestable (no count or pricing) |

Otherwise the status is `NOT DISCLOSED`. A deck with no revenue carries a single test: `Revenue claimed — NOT DISCLOSED`.

| Reconciliation | CLEAR | VERIFY | RED FLAG |
| --- | --- | --- | --- |
| ARR vs MRR × 12 | within ±15% | ±15–30% | beyond ±30% |
| ARR (or MRR × 12) vs customers × annualized price | within ±20% (or inside the price range) | between | claimed > 1.5× or < 1/1.5× implied |
| Per-unit pricing | — | Always (unit counts NOT DISCLOSED) | — |

When the payment status of counted customers is not disclosed, the largest customer count is used as an upper bound, and the assumption is recorded. Tolerances are configurable (`TV_RECONCILE_CLEAR`, `TV_RECONCILE_RED`).

### 14.9 Commercial funnel (`funnel`)

Eight fixed stages: `{name, count, display, basis, slides[], conversion_from_previous}`.

| Stage | Populated from |
| --- | --- |
| Leads | Unqualified pipeline counts |
| Qualified Opportunities | Qualified pipeline counts |
| LOIs / MOUs | LOI counts |
| Pilots | Unpaid pilot counts |
| Paid Pilots | Paid pilot counts |
| Contracts | Signed contract and purchase order counts |
| Paying Customers | `paying_customer_count` (`(assumed)` when assumed) |
| Renewals / Expansion | Retention, expansion and repeat claims |

| Rule | Value |
| --- | --- |
| Count display | Largest stated count; `N named` when counted from names; `Referenced, count not disclosed`; `Not disclosed` |
| Conversion | Only between adjacent disclosed stages: `XX% implied (assumes same cohort and period)`, or `Not comparable (later stage exceeds earlier stage; different cohorts or periods)` |
| Other fields | `stated_conversion_rates[]` from supporting metrics; `notes[]` |

### 14.10 Vanity metric test (`vanity_metrics[]`)

Each record is `{claim_id, metric, claimed, slide, strength, reason}`, with strength `WEAK` · `MODERATE` · `STRONG`. It is assessed in context: paying demand present, B2B vs B2C, active users, user retention, conversion data, take rate.

| Metric | MODERATE when | Otherwise |
| --- | --- | --- |
| Downloads / registered users | Active users and retention also disclosed | WEAK |
| Active users | Retention or conversion disclosed | WEAK (noted when B2B users are not buyers) |
| Waitlist | Conversion disclosed | WEAK |
| Qualified pipeline | Conversion and value disclosed | WEAK |
| Unqualified pipeline | — | WEAK |
| LOIs | Named counterparties (with value/volume, or pre-revenue) | WEAK |
| Partnerships | — | WEAK |
| GMV | Take rate or net revenue disclosed | WEAK |
| Logos / "working with" | — | WEAK |
| Usage at identifiable organisations | Always (validation for the company's stage) | — |
| Engagement statistic, grants/awards, growth without base | — | WEAK |

### 14.11 Consistency checks (`consistency_issues[]`)

Each record is `{id, status, check, title, detail, slides[], claim_ids[], evidence[], question}`, ordered RED FLAG → VERIFY → CLEAR.

| Check | RED FLAG | VERIFY | CLEAR |
| --- | --- | --- | --- |
| Contradictory revenue status | "Pre-revenue" and L5 revenue | — | — |
| Pipeline presented as revenue | Pipeline described with revenue terms | — | — |
| Pilots presented as customers | Pilot claims worded as customers / ARR | — | — |
| LOIs presented as contracts | LOIs worded as contract / customer / revenue | — | — |
| Counterparty relationship conflict | Same organisation as customer and as pilot / LOI / prospect | — | — |
| ARR reconciliation | Beyond tolerance | Between tolerances, or per-unit pricing | Within tolerance |
| MRR/ARR reconciliation | Beyond ±30% | ±15–30% | Within ±15% |
| Different revenue figures | Same metric and period > 15% apart | 5–15% apart | Consistent on ≥ 2 slides |
| Inconsistent customer counts | > 10% apart, same qualifier | Paying vs unqualified count | Same count on ≥ 2 slides |
| Forecast blended with historical | Unlabeled future periods beside actuals | Labeled projections beside actuals | — |
| Gross metrics without net economics | GMV called revenue | No take rate / net revenue | — |
| Customer logos without relationship | — | Names or logos without a relationship | — |
| Cumulative metrics presented as current | — | Users/downloads without active users; cumulative revenue or customer figures | — |
| Growth without starting values | — | Percentage growth without base | — |
| Undated traction claims | — | Material quantified claims without dates | All material figures dated |

### 14.12 Claim confidence

| Rule | Value |
| --- | --- |
| Points | quantified + dated (not slide-level) + corroborated (corroborating evidence or named counterparties) |
| High | 3 points and no assumptions |
| Medium | 2 points |
| Low | ≤ 1 point |
| Forced Low | Level 0, overstated wording, or part of a RED FLAG |
| Speaker notes | A claim found only in speaker notes is capped at Medium |
| Corroboration | Same metric and value (±5%) on another slide, or a CLEAR reconciliation |

### 14.13 Diligence questions (`diligence_questions[]`)

Exactly five: `{rank, question, rationale, evidence_requested[], slides[], related_ids[], priority}`. Selection follows §11.

---

## 15. Scoring, stage and conclusion

### 15.1 Traction Credibility Score (0–100)

Missing information earns zero.

| Component (max) | Points |
| --- | --- |
| Paying Demand (25) | See the breakdown below |
| Revenue Quality (20) | 0 without revenue. DISCLOSED × 1.8 + REQUIRES VERIFICATION × 0.5 − 6 per ARR/MRR reconciliation red flag − 4 per different-figures or contradictory-status red flag |
| Customer Validation (15) | See the breakdown below |
| Retention / Repeat (10) | See the breakdown below |
| Growth Evidence (10) | See the breakdown below |
| Evidence Quality (10) | 10 × mean over material claims of (0.35 dated + 0.35 quantified + 0.3 corroborated/named/High) − min(3, L0 claims) − 1 when > 30% of slides are image-only. Material = materiality ≥ 6, or L≥2 with a value |
| Claim Consistency (10) | 0 without claims. 10 − 4 per red flag − min(5, verification items); capped at 6 with < 3 material claims |

**Paying Demand (25).** With L5 paying claims:

| Element | Points |
| --- | --- |
| Base | 10 when any claim is High/Medium confidence, else 6 |
| Paying count | < 3: 2 · < 10: 4 · < 50: 6 · ≥ 50: 8 (halved when assumed or minimum) |
| Annualized revenue | < $50K: 1 · < $250K: 3 · < $1M: 5 · ≥ $1M: 7 |
| Revenue red flag | Magnitude not credited, and −3 |

Without L5 paying claims: L4 only 5 + min(3, n) + 1 if any is paying · L3 only 3 · L2 only 1 · else 0.

**Customer Validation (15).**

| Evidence | Points |
| --- | --- |
| Named paying customers | min(5, 1.5 × n) |
| Stated paying count | +3 when ≥ 10, else +2 |
| L4 claims | min(4, 2 × n) |
| Identifiable L3 claims | min(3, 1.5 × n) |
| Testimonials | min(2, n) |
| Named LOI counterparties | min(2, 0.5 × names) |
| Conflicting relationships | −3 each |

**Retention / Repeat (10).** The strongest single metric, plus min(2, 2 per expansion claim):

| Metric | Points |
| --- | --- |
| NRR | ≥ 110%: 8 · ≥ 100%: 6 · ≥ 90%: 4 · else 2 |
| GRR / logo retention | ≥ 90%: 6 · ≥ 80%: 4 · else 2 |
| Renewal without % | 3 |
| Annualized churn | ≤ 10%: 6 · ≤ 20%: 4 · ≤ 35%: 2 · else 1 · period unknown 2 |
| Repeat purchase | ≥ 40%: 6 · ≥ 20%: 4 · else 2 · no % 3 |
| User retention only | 3 |

**Growth Evidence (10).**

| Evidence | Points |
| --- | --- |
| Revenue reported for multiple periods | +8 (+2 more with a ≥ 3-period actual series) |
| Growth rate without base | +2 revenue / +1 other |
| Customer growth with base | +2 |
| Forecast blended with actuals (red flag) | −3 |

### 15.2 Commercial Traction Stage

| Stage | Rule |
| --- | --- |
| Scaling Revenue | L5 paying demand, (annualized ≥ $3M or ≥ 100 paying customers), growth ≥ 6 and retention ≥ 6 |
| Repeatable Revenue | L5 paying demand, (annualized ≥ $500K or ≥ 10 paying customers), and (retention ≥ 4 or growth ≥ 6) |
| Early Revenue | Any other L5 paying demand |
| Pilot | Any L4 claim or pilot category |
| Validation | Any L2 or L3 claim |
| Interest | Otherwise |

Annualized revenue involved in a reconciliation, different-figures or contradictory-status red flag does not count toward the stage.

### 15.3 Investor conclusion

Rules are evaluated in order.

| # | Conclusion | Rule |
| --- | --- | --- |
| 1 | INSUFFICIENT EVIDENCE | No machine-readable text, no claims, or (score < 20, max level ≤ 1 and < 3 material claims) |
| 2 | TRACTION APPEARS OVERSTATED | Any overstatement red flag, ≥ 2 red flags, or ≥ 2 overstated headline claims with headline max level ≤ 3 |
| 3 | TRACTION SUBSTANTIATED | Score ≥ 75, no red flags, L5 paying demand at High/Medium confidence |
| 4 | TRACTION MOSTLY SUBSTANTIATED | Score ≥ 55, no red flags, max level ≥ 4 |
| 5 | INSUFFICIENT EVIDENCE | Score < 25 and max level ≤ 2 |
| 6 | TRACTION REQUIRES VERIFICATION | Otherwise |

Overstatement red flags:

- Pipeline presented as revenue
- Pilots presented as customers
- LOIs presented as contracts
- Forecast blended with historical
- ARR reconciliation
- MRR/ARR reconciliation
- Contradictory revenue status
- Counterparty relationship conflict

---

## 16. Fixed vocabularies

### 16.1 Claim categories

| Key | Label | Short label (breakdown) |
| --- | --- | --- |
| `recurring_paying_customers` | Recurring paying customers | Recurring revenue |
| `one_time_paying_customers` | One-time paying customers | One-time revenue |
| `paid_pilot` | Paid pilot / proof-of-concept | Paid pilot |
| `unpaid_pilot` | Unpaid pilot / trial | Unpaid pilot/trial |
| `signed_contract_not_revenue` | Signed contract, not yet generating revenue | Signed contract |
| `purchase_order` | Purchase order / booking / deposit | PO/booking |
| `loi_mou` | Letter of intent / MOU | LOI/MOU |
| `partnership_no_revenue` | Partnership without demonstrated revenue | Partnership |
| `qualified_pipeline` | Qualified sales pipeline | Qualified pipeline |
| `unqualified_pipeline` | Unqualified or stated pipeline | Stated pipeline |
| `users_registrations_downloads` | Users / registrations / downloads | Users/downloads |
| `usage_engagement` | Usage and engagement | Usage/engagement |
| `revenue_unsupported` | Revenue claimed without sufficient detail | Unsupported revenue |
| `other` | Other traction indicator | Other indicator |

### 16.2 Demand metrics

`arr` · `mrr` · `revenue` · `bookings` · `gmv` · `paid_pilots` · `purchase_orders` · `contracts` · `units_sold` · `repeat` · `revenue_retention` · `expansion` · `churn` · `paying_customers` · `lois` · `pilots` · `qualified_pipeline` · `pipeline` · `partnerships` · `logos` · `working_with` · `customers` · `active_users` · `waitlist` · `downloads` · `users` · `usage` · `growth` · `grants_awards`

When a clause matches several metrics, the primary metric follows that order, with `working_with` ranked before `logos`. A clause with separate counts for several metrics yields one claim per metric.

### 16.3–16.7 Other vocabularies

| # | Vocabulary | Values |
| --- | --- | --- |
| 16.3 | Evidence level | 5 Strong Commercial Evidence · 4 Early Commercial Evidence · 3 Validation Evidence · 2 Intent Evidence · 1 Interest Evidence · 0 Unsupported |
| 16.4 | Commercial stage | Interest · Validation · Pilot · Early Revenue · Repeatable Revenue · Scaling Revenue |
| 16.5 | Conclusion | TRACTION SUBSTANTIATED · TRACTION MOSTLY SUBSTANTIATED · TRACTION REQUIRES VERIFICATION · TRACTION APPEARS OVERSTATED · INSUFFICIENT EVIDENCE |
| 16.6 | Issue status | RED FLAG · VERIFY · CLEAR |
| 16.7 | Other | Confidence: High · Medium · Low. Paying demand: YES · NO · REQUIRES VERIFICATION. Vanity strength: WEAK · MODERATE · STRONG. Engine: rules · llm |

---

## 17. Structured JSON output

One file per report, `<Company>_traction_validation_<YYYYMMDD_HHMMSS>.json`, with the same stem as the PDF.

```
generated_at · analysis_date · engine{name, model, notes[]}
document{filename, file_type, sha256, slide_count, text_slide_count, image_only_slides[], ocr_slides[], extraction_warnings[]}
company{name, sector, stage, raise_amount, business_model}                         …§14.1
claims[…§14.2] · supporting_metrics[…§14.5] · forecasts[…§14.6] · time_series[…§14.6]
customer_evidence{…§14.7} · revenue_evidence{…§14.8} · funnel{stages[], stated_conversion_rates[], notes[]}
vanity_metrics[…§14.10] · consistency_issues[…§14.11]
score{total, components[{key, name, score, max_score, evidence[], reasoning}], stage, stage_rationale}
diligence_questions[…§14.13]
assessment{conclusion, rationale, bottom_line, headline_claim_ids[], evidence_shows[{key, label, levels[], summary, claim_ids[]}],
           key_findings[], priority_issue_ids[]}
assumptions[] · missing_information[] · warnings[] · quality_control[{name, passed, details}]
```

---

## 18. Quality-control checks (`quality_control`)

| Check | Pass condition |
| --- | --- |
| Adaptive text budget | Records the budget level and the height used |
| PDF is exactly one page | 1 page |
| US Letter page size | 612 × 792 pt |
| All text is readable | Smallest text ≥ 6.5 pt; no missing glyphs |
| No clipped content | All text ≥ 8 pt inside the page edges |
| No overlapping text | No text lines from different blocks overlap by > 25% |
| Required report sections present | `TRACTION VALIDATION REVIEW` · `TRACTION CREDIBILITY` · `WHAT THE COMPANY CLAIMS` · `WHAT THE EVIDENCE SHOWS` · `TRACTION BREAKDOWN` · `KEY FINDINGS` · `RED FLAGS / VERIFICATION ITEMS` · `INVESTOR QUESTIONS` · `BOTTOM LINE` · `Confidential – for recipients only.` |
| Fonts embedded | All fonts embedded |

A failed check triggers the next text budget level. If the last level still fails, the analysis fails with a layout error.
