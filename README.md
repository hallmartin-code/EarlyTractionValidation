# Traction Validation Review

A Python application for TEN Capital Network. Upload an investor pitch deck (PDF, PPTX or legacy PPT). The tool:

- extracts every material traction claim;
- grades each claim against the evidence in the deck;
- reconciles revenue, customer and pricing figures across slides;
- returns a **one-page investor PDF** and a **structured JSON analysis**.

It answers one question:

> **What commercial progress does the available evidence actually prove, as opposed to what the traction story implies?**

The tool behaves like a skeptical institutional investor. Pilots, LOIs, pipeline, partnerships, logos and user counts are never treated as paying demand unless the deck says so. Missing evidence is reported as **NOT DISCLOSED**. Ambiguous evidence is reported as **REQUIRES VERIFICATION**. Every calculation lists its assumptions.

---

## Quick start

Requires Python 3.11+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                        # Windows: copy .env.example .env

python -m samples.build_sample_decks        # four fictional decks in samples/decks/
python -m traction_validation.cli analyze samples/decks/quillfield_seed.pptx --engine rules --preview
```

The command prints the score, every classified claim, the consistency checks and the five investor questions. It writes the following to `output/`:

- `<Company>_traction_validation_<timestamp>.pdf`
- a `.json` file with the same timestamped name
- a `.png` preview, if you pass `--preview`

### Web interface

```bash
python -m traction_validation.cli serve --port 8060     # or: uvicorn traction_validation.app:app --port 8060
```

Open http://127.0.0.1:8060, choose a deck and download the PDF or JSON.

| Endpoint | Purpose |
|---|---|
| `GET /` | Upload page (TEN Capital design) |
| `POST /analyze` | Multipart field `deck`. Returns a JSON summary with `pdf_url` and `json_url`; `?format=pdf` returns the PDF directly. |
| `GET /reports/{id}/pdf`, `GET /reports/{id}/json` | Download outputs. Ids are random 128-bit values; files are purged after the retention window. |
| `GET /health` | Liveness check (no authentication) |

Set `TV_APP_PASSWORD` to require HTTP Basic authentication on every other route. Uploaded decks are deleted as soon as the analysis finishes.

### Email notifications (Resend)

Every finished analysis, from the CLI or the web app, is emailed to `Info@tencapital.group`. Each email contains:

- an HTML summary: score, conclusion, stage, rationale, bottom line, claims, evidence by level, red flags, investor questions, findings and score components;
- a plain-text alternative;
- the one-page PDF and the JSON as attachments.

| Variable | Default | Purpose |
|---|---|---|
| `RESEND_API_KEY` | — | Enables sending. Read at send time; never logged or echoed |
| `TV_EMAIL_ENABLED` | `auto` | `auto` sends when the key is set; `true` always tries; `false` never sends |
| `TV_EMAIL_TO` / `TV_EMAIL_CC` | `Info@tencapital.group` / — | Comma-separated recipients |
| `TV_EMAIL_FROM` | `TEN Capital Traction Validation <traction-validation@tencapital.group>` | Sender. The domain must be verified in Resend |
| `TV_EMAIL_ATTACH_JSON` | `true` | Attach the JSON analysis |

Sending never fails an analysis:

- Transient errors (429/5xx and network failures) are retried up to three times.
- Authentication and validation errors are reported once.
- The outcome appears in the CLI output, the web result (`email` field) and the upload page.

Use `--no-email` to skip sending for a CLI run. The test suite never sends real email.

---

## Engines

| `TV_ENGINE` | Behavior |
|---|---|
| `rules` | Deterministic and offline. Claims are found and classified from deck text with a traction lexicon. |
| `llm` | Claude (`claude-opus-5`) reads the slide-tagged deck and proposes claims. The run fails if Claude is unavailable. |
| `auto` (default) | `llm` when `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` is set, otherwise `rules`. Any API failure falls back to `rules` and records a warning. |

`llm` finds claims the lexicon misses in real-world decks, so use it for production analysis. Nothing Claude returns is trusted as-is:

- A claim is kept only if its **verbatim quote is found on the cited slide**. If the quote is on exactly one other slide, the slide number is corrected.
- Forward-looking quotes are recorded as forecasts, never as traction.
- Every quote is **re-classified by the rules engine**. Claude's category is accepted only when:
  - it is more conservative than the rules result, or
  - its level stays within the cap the quote's wording supports. A quote without payment language can never reach Level 5.
- A counterparty name is kept only if it appears in the quote.
- Scoring, reconciliation, consistency checks and conclusions are always deterministic code.

Requests use:

- streaming with adaptive thinking;
- structured JSON output (`output_config.format`);
- prompt caching on the system prompt;
- server-side refusal fallbacks, which are disabled automatically if the API rejects them.

---

## How it works

```text
upload → extract → profile → claims → customer & revenue evidence → consistency → confidence → funnel → vanity → score → questions → assessment → PDF + JSON
```

| # | Component | Module |
|---|---|---|
| 1 | File upload: size limit; extension **and** file signature must agree; safe names | `upload.py`, `app.py` |
| 2 | PDF extraction: PyMuPDF blocks, font-size titles, tables, OCR of image-only pages when Tesseract is installed | `extractors/pdf_extractor.py` |
| 3 | PowerPoint extraction: python-pptx text, groups, tables, charts, speaker notes; `.ppt` via LibreOffice | `extractors/pptx_extractor.py`, `ppt_extractor.py` |
| 4 | Slide/page referencing: 1-based slide numbers kept on every statement, claim, issue and question | `extractors/base.py` |
| 5 | Structured data extraction: company, sector, stage, raise, business model; money, counts, periods | `analysis/profile.py`, `analysis/numbers.py` |
| 6 | Traction claim identification: clauses, KPI tiles, table cells, chart series, name lists, logo slides | `analysis/claims.py`, `analysis/lexicon.py` |
| 7 | Evidence classification: 14 categories × Levels 0–5 with guardrails | `analysis/claims.py` |
| 8 | Cross-slide consistency checking | `analysis/consistency.py`, `analysis/revenue.py` |
| 9 | Scoring | `analysis/scoring.py` |
| 10 | Diligence-question generation | `analysis/questions.py` |
| 11 | PDF generation and post-render QC | `reports/pdf_generator.py`, `reports/pdf_qc.py` |
| 12 | Error handling: typed errors per stage mapped to HTTP 400/413/415/422/500 and CLI exit codes | `upload.py`, `extractors/base.py`, `pipeline.py`, `app.py`, `cli.py` |

The Claude layer is `analysis/llm_engine.py`. Pydantic schemas are in `models/schemas.py`:

- `TractionClaim`, `EvidenceItem`, `CustomerEvidence`, `RevenueEvidence`
- `ConsistencyIssue`, `TractionScore`, `DiligenceQuestion`, `FinalAssessment`
- `TractionAnalysis`, which holds everything above

### Evidence hierarchy

| Level | Meaning | Examples |
|---|---|---|
| **5** Strong commercial | Recognized/recurring revenue, paying customers, renewals, repeat purchases, expansion | "ARR of $2.4M as of June 2026", "48 paying customers" |
| **4** Early commercial | Paid pilots, purchase orders, deposits, bookings, signed contracts awaiting revenue | "3 paid pilots", "$800K in bookings" |
| **3** Validation | Unpaid pilots, trials, usage at identifiable organizations | "Pilots with 5 hospitals" |
| **2** Intent | LOIs, MOUs, partnerships, waitlists, qualified pipeline | "12 signed LOIs" |
| **1** Interest | Downloads, registrations, discussions, unqualified pipeline | "45,000 downloads" |
| **0** Unsupported | Claim whose support cannot be determined | "Customers include…" with no stated relationship |

### Guardrails (enforced in code and tested)

| Deck says | Treated as |
|---|---|
| A logo or "customers include…" without payment language | L0, never a paying customer |
| Pipeline, potential or opportunity (even "revenue pipeline") | L1–2, never revenue |
| An LOI or MOU (even "signed" or "worth $X in contracted revenue") | L2, never a contract |
| A pilot without stated payment | Unpaid, L3 |
| Bookings or contracted value | L4, never recognized revenue |
| Registered, cumulative or download counts | L1, never active customers |
| Future-dated or target figures | Forecasts, excluded from traction |
| Revenue without a period | L0 (could be cumulative, annual or annualized) |

When the classification relies on an inference, the claim's `assumptions` field records it. For example, a customer count on the same slide as ARR is treated as paying, and the tool says so.

### Revenue quality test

The test assesses 13 attributes, each as DISCLOSED, REQUIRES VERIFICATION or NOT DISCLOSED:

- period
- recognized vs contracted
- recurring vs one-time
- paying customer count
- ACV
- pilot vs production revenue
- concentration
- repeat purchases
- renewals
- expansion
- churn
- growth
- ARR/MRR consistency

It also runs two reconciliations:

- **ARR vs MRR × 12** (±15%).
- **ARR vs customers × annual price.** Within ±20% is CLEAR; above 1.5× or below 1/1.5× is a RED FLAG. If the customers' payment status is not disclosed, the largest customer count is used as an upper bound.

Example: "$1.2M ARR" with six customers paying about $50K a year implies $300K. The tool raises a RED FLAG and asks for a customer-level ARR schedule.

### Consistency checks

| Status | Meaning |
|---|---|
| RED FLAG | Materially misleading or contradictory |
| VERIFY | Plausible but insufficiently supported |
| CLEAR | Reasonably supported by deck evidence |

Checks:

- different revenue figures
- inconsistent customer counts
- ARR that does not reconcile
- pipeline presented as revenue
- pilots presented as customers
- LOIs presented as contracts
- the same organization presented as a customer on one slide and as a pilot, LOI or prospect on another
- cumulative metrics presented as current
- gross metrics without net economics
- growth without starting values
- undated claims
- forecasts blended with actuals (unlabeled future periods are a RED FLAG; labeled ones are VERIFY)
- logos without a stated relationship
- "pre-revenue" contradicted by revenue figures

### Funnel and vanity metrics

The funnel runs Leads → Qualified Opportunities → LOIs/MOUs → Pilots → Paid Pilots → Contracts → Paying Customers → Renewals/Expansion.

- It shows counts only where stated.
- It computes conversion only between adjacent disclosed stages, labeled "implied (assumes same cohort and period)".
- Anything else is "Not disclosed".

The vanity test rates each non-revenue metric WEAK, MODERATE or STRONG **in context**. For example, named unpaid pilots are MODERATE validation for a pre-revenue company, while cumulative downloads without active-user data are WEAK.

### Traction Credibility Score (0–100)

| Category | Points | Credited for |
|---|---|---|
| Paying Demand | 25 | L5 evidence and its confidence, paying customer count, revenue magnitude (not credited when figures fail to reconcile). Without L5, partial credit for L4/L3/L2. |
| Revenue Quality | 20 | Disclosed revenue-quality attributes; −6 per reconciliation red flag |
| Customer Validation | 15 | Named paying customers, stated counts, commitments, identifiable pilots, testimonials. Deducted for conflicting relationships. |
| Retention / Repeat | 10 | NRR/GRR, churn (annualized), repeat purchases, expansion |
| Growth Evidence | 10 | Revenue reported for multiple periods; growth rates without a base earn little |
| Evidence Quality | 10 | Share of material claims that are dated, quantified and corroborated; less unsupported claims |
| Claim Consistency | 10 | 10 − 4 per red flag − 1 per verification item; capped at 6 with fewer than 3 material claims |

Missing information earns zero.

**Commercial stage**, from lowest to highest:

1. **Interest:** only L1/L0.
2. **Validation:** L2 or L3 usage.
3. **Pilot:** pilots or L4 commitments.
4. **Early Revenue:** any L5 paying demand.
5. **Repeatable Revenue:** ≥ $500K annualized or ≥ 10 paying customers, **plus** retention or multi-period growth.
6. **Scaling Revenue:** ≥ $3M or ≥ 100 customers, **plus** strong growth and retention.

Revenue that fails reconciliation does not count toward the stage.

**Conclusion rules:**

| Conclusion | Rule |
|---|---|
| INSUFFICIENT EVIDENCE | No readable claims, or very little interest-level evidence |
| TRACTION APPEARS OVERSTATED | Any overstatement red flag, or two or more red flags |
| TRACTION SUBSTANTIATED | Score ≥ 75, no red flags, confident L5 evidence |
| TRACTION MOSTLY SUBSTANTIATED | Score ≥ 55, no red flags, L4+ evidence |
| TRACTION REQUIRES VERIFICATION | Otherwise |

Overstatement red flags are: pipeline as revenue, pilots as customers, LOIs as contracts, forecast blending, failed ARR reconciliation, relationship conflict, and contradictory revenue status.

---

## The one-page PDF

US Letter with ~0.5" margins, a white background and Open Sans (embedded). Sections, top to bottom:

1. **Header:** company, sector, stage, raise; score panel with the conclusion and commercial stage.
2. **Traction Credibility:** the 7 component bars and a 2–3 sentence rationale.
3. **What the Company Claims** and **What the Evidence Shows**, side by side. The evidence is grouped by level: paying demand, commitments, pilots/usage, intent, interest, unsupported.
4. **Traction Breakdown:** Metric | Claimed | Evidence | Classification | Confidence.
5. **Key Findings** and **Red Flags / Verification Items**, side by side.
6. **Investor Questions:** exactly five.
7. **Bottom Line.**

The footer follows the TEN Capital standard: "Confidential – for recipients only." plus the document title, page number, compile date and logo.

The layout is measured before rendering. If it does not fit, it is recomposed with smaller type (never below 6.5 pt), tighter spacing and shorter text. Every PDF is then checked for:

- exactly one page
- US Letter size
- minimum font size
- clipped text
- overlapping text
- required sections
- embedded fonts

A failed check triggers a tighter layout. If none passes, the run fails with an error.

### Document structure template

[`templates/REPORT_TEMPLATE.md`](templates/REPORT_TEMPLATE.md) is the canonical, data-free structure of every report. It covers:

- the page geometry, type scale and palette;
- each section's slots, formats and rules;
- every field analysed per deck;
- the scoring rules and fixed vocabularies;
- the JSON layout.

[`templates/traction_validation_TEMPLATE.pdf`](templates/traction_validation_TEMPLATE.pdf) is the same structure as a blank one-page PDF. It is drawn by the live renderer, and tests keep it identical in structure to real reports. Regenerate it after any layout change:

```bash
python -m traction_validation.cli template --preview
```

---

## Sample decks

`python -m samples.build_sample_decks` builds four fictional decks, each in PPTX and PDF:

| Deck | Pattern | Result (rules engine) |
|---|---|---|
| `quillfield_seed` | $1.2M ARR vs 6 customers × ~$50K ACV; LOIs described as contracted revenue; "revenue pipeline"; pilot organizations listed as customers; a 2027 figure in an actuals table | TRACTION APPEARS OVERSTATED, 19/100, Early Revenue |
| `tallyworks_series_a` | $2.4M ARR = 48 paying customers × $50K ACV; NRR/GRR, concentration and ARR history disclosed | TRACTION SUBSTANTIATED, 86/100, Repeatable Revenue |
| `lumen_pathways_preseed` | Downloads, waitlist, unpaid pilots, one LOI, a partnership; pre-revenue | TRACTION REQUIRES VERIFICATION, 18/100, Pilot |
| `orbitra_sparse` | Vague "strong interest", no figures | INSUFFICIENT EVIDENCE, 6/100, Interest |

Generated reports (PDF, JSON, PNG preview) for all four are in `samples/output/`.

---

## Configuration

All settings are environment variables; see `.env.example`.

| Variable | Default | Purpose |
|---|---|---|
| `TV_ENGINE` | `auto` | `auto`, `rules` or `llm` |
| `ANTHROPIC_API_KEY` | — | Enables the Claude layer |
| `TV_LLM_MODEL` / `TV_LLM_EFFORT` | `claude-opus-5` / `high` | Claude model and effort |
| `TV_MAX_UPLOAD_MB` / `TV_MAX_SLIDES` | `50` / `300` | Upload limits |
| `TV_OCR_ENABLED` | `true` | OCR image-only PDF pages (needs Tesseract) |
| `TV_SOFFICE_PATH` | auto-detect | LibreOffice, only needed for legacy `.ppt` |
| `TV_RECONCILE_CLEAR` / `TV_RECONCILE_RED` | `0.20` / `0.50` | Reconciliation tolerances |
| `TV_OUTPUT_DIR` | `output` | Where PDFs and JSON are written |
| `TV_APP_PASSWORD` | — | HTTP Basic password for the web app |
| `TV_WEB_MAX_CONCURRENT_JOBS` / `TV_REPORT_RETENTION_MINUTES` | `2` / `120` | Web concurrency and report retention |

## Deployment

The `Dockerfile` runs a single uvicorn worker on `$PORT` (default 8060). `railway.json` configures Railway with a `/health` health check. Set `TV_APP_PASSWORD` and, optionally, `ANTHROPIC_API_KEY` as service variables.

## Tests

```bash
python -m pytest
```

The suite covers:

- number and period parsing, and upload validation
- every classification guardrail
- reconciliation and each consistency check
- score bounds and "missing information is not rewarded"
- end-to-end conclusions for all sample decks in both formats
- claim-to-slide traceability
- the Claude layer with a fake client: quote verification, level caps, slide correction, forecast handling, fallback
- one-page PDF QC under a deliberately dense deck
- the web API

## Limitations

- Traction shown only inside images (logo walls, screenshots, chart images) cannot be read without OCR. Image-only slides are listed as a warning, and logo slides are flagged as "relationship not stated".
- The rules engine depends on wording. Unusual phrasings can be missed; the Claude engine is recommended for real decks, and its output is still verified against the deck text.
- Sector is a keyword inference and is labeled "(inferred)" in the PDF.
- The analysis is limited to what the deck states. It does not verify claims against external sources; the diligence questions are the path to that evidence.
