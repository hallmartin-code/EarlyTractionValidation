"""Build synthetic sample pitch decks (PPTX and PDF) for demos and tests.

All companies, people and customers are fictional (domains use .example). Each deck exercises a
different traction pattern:

* Quillfield     — B2B SaaS whose traction is overstated: ARR that does not reconcile with customers × ACV,
                   LOIs described as contracted revenue, pipeline described as revenue, pilot organizations
                   listed as customers, and a revenue table that blends a future year with actuals.
                   (expected: TRACTION APPEARS OVERSTATED)
* Tallyworks     — Series A SaaS with dated, internally consistent traction: ARR reconciles with paying
                   customers × ACV, retention, concentration and multi-period growth are disclosed.
                   (expected: TRACTION SUBSTANTIATED or MOSTLY SUBSTANTIATED)
* Lumen Pathways — pre-revenue digital health: downloads, waitlist, unpaid pilots, one LOI and a partnership.
                   (expected: Pilot stage; REQUIRES VERIFICATION or INSUFFICIENT EVIDENCE)
* Orbitra        — sparse deck with vague, unquantified traction language.
                   (expected: INSUFFICIENT EVIDENCE)

Run:  python -m samples.build_sample_decks
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

DECK_DIR = Path(__file__).resolve().parent / "decks"

QUILLFIELD = {
    "name": "Quillfield",
    "slides": [
        {"title": "Quillfield", "lines": ["AI contract review for mid-market legal teams", "Seed Round | quillfield.example"]},
        {"title": "Executive Summary", "lines": [
            "$1.2M ARR and growing 400% year over year.",
            "Customers include Northwind Legal, Harbor & Vale LLP and Brightline Insurance.",
            "Raising $4M Seed on a post-money SAFE."]},
        {"title": "The Problem", "lines": [
            "In-house legal teams spend 40% of their time on routine contract review (Source: Legal Ops Survey 2025).",
            "The contract management software market is worth $3.9B globally."]},
        {"title": "Our Solution", "lines": [
            "Quillfield reads every inbound contract, flags non-standard clauses and drafts redlines in minutes.",
            "Deploys in a day on top of Microsoft Word and Salesforce."]},
        {"title": "Traction", "lines": [
            "$1.2M ARR", "6 customers",
            "12 signed LOIs representing $2.4M in contracted revenue.",
            "$5M revenue pipeline across 40 mid-market prospects.",
            "Working with 3 Fortune 500 companies."]},
        {"title": "Customers & Pilots", "lines": [
            "Paid pilot with Northwind Legal.",
            "Unpaid pilots with Harbor & Vale LLP and Brightline Insurance.",
            "Average contract value of approximately $50K per year."]},
        {"title": "Revenue Growth", "lines": ["Revenue has grown every year since launch."],
         "table": [["Metric", "2024", "2025", "2026", "2027"], ["Revenue", "$150K", "$600K", "$1.2M", "$4.8M"]]},
        {"title": "Team", "lines": ["CEO Dana Whitfield previously grew revenue at a legal software company to $100M.",
                                    "CTO Sam Okafor led NLP research at a top university lab."]},
        {"title": "The Ask", "lines": ["Raising $4M to reach $5M ARR by 2027.", "Use of funds: 60% go-to-market, 40% product."]},
    ],
}

TALLYWORKS = {
    "name": "Tallyworks",
    "slides": [
        {"title": "Tallyworks", "lines": ["Inventory accounting for multi-location restaurant groups", "Series A | tallyworks.example"]},
        {"title": "The Problem", "lines": [
            "Restaurant groups lose 4-6% of food cost to untracked waste and supplier price creep (Source: National Restaurant Association, 2025).",
            "There are 38,000 multi-unit restaurant groups in the US."]},
        {"title": "Product", "lines": [
            "Tallyworks connects POS, supplier invoices and inventory counts to produce a daily cost-of-goods ledger.",
            "Integrates with Toast, Square and QuickBooks Online."]},
        {"title": "Business Model", "lines": [
            "Annual subscription contracts, billed monthly.",
            "Average contract value of $50,000 per year.",
            "Gross margin of 81%."]},
        {"title": "Traction", "lines": [
            "ARR of $2.4M as of June 2026, up from $1.1M in June 2025.",
            "48 paying customers under annual subscription contracts as of June 2026.",
            "Net revenue retention of 118% over the last 12 months.",
            "Gross revenue retention of 93% over the last 12 months.",
            "Largest customer represents 7% of ARR; top 3 customers represent 17% of ARR."]},
        {"title": "ARR History", "lines": ["Year-end ARR from audited financial statements."],
         "table": [["Metric", "2023", "2024", "2025"], ["ARR", "$300K", "$700K", "$1.6M"]]},
        {"title": "Customers", "lines": [
            "Customers include Marrow Hospitality Group, Copper Pot Restaurants and Fennel & Rye, all paying subscribers since 2024.",
            "\"Tallyworks cut our month-end close from nine days to three.\" - CFO, Marrow Hospitality Group"]},
        {"title": "Go-to-Market", "lines": [
            "Inside sales team of 4 account executives.",
            "Average sales cycle of 45 days.",
            "Win rate of 28% on qualified opportunities.",
            "Qualified pipeline of $1.9M across 62 opportunities as of June 2026."]},
        {"title": "Team", "lines": ["CEO Priya Raman, former VP Finance at a 200-location restaurant group.",
                                    "CTO Marcus Lee, previously engineering lead at a payments company."]},
        {"title": "The Ask", "lines": ["Raising $12M Series A to expand into hotel food and beverage operations."]},
    ],
}

LUMEN = {
    "name": "Lumen Pathways",
    "slides": [
        {"title": "Lumen Pathways", "lines": ["Guided recovery for knee-surgery patients", "Pre-Seed | lumenpathways.example"]},
        {"title": "The Problem", "lines": [
            "790,000 knee replacements are performed in the US each year (Source: AAOS, 2024).",
            "Up to 30% of patients do not complete their prescribed physical therapy."]},
        {"title": "Traction", "lines": [
            "45,000 app downloads since launch.",
            "3,200 clinicians and patients on our waitlist for the clinician dashboard.",
            "Unpaid pilots with Cedar Valley Orthopedics and Riverside Sports Clinic.",
            "Signed LOI with Northgate Physical Therapy covering 12 clinic locations.",
            "Partnership with a national pharmacy chain."]},
        {"title": "Engagement", "lines": [
            "Average session length of 11 minutes.",
            "4.7 average App Store rating."]},
        {"title": "Business Model", "lines": [
            "We plan to charge clinics $400 per month per location.",
            "Patients use the app free of charge."]},
        {"title": "Funding", "lines": ["We are pre-revenue and raising $1.5M pre-seed to convert pilots into paid contracts."]},
    ],
}

ORBITRA = {
    "name": "Orbitra",
    "slides": [
        {"title": "Orbitra", "lines": ["Satellite data for supply chains", "orbitra.example"]},
        {"title": "Vision", "lines": ["Every shipment on earth, visible in real time."]},
        {"title": "Momentum", "lines": ["Strong interest from enterprise customers.", "Growing rapidly with great feedback from the market."]},
        {"title": "The Ask", "lines": ["Seeking $2M seed funding."]},
    ],
}

SPECS = {"quillfield_seed": QUILLFIELD, "tallyworks_series_a": TALLYWORKS, "lumen_pathways_preseed": LUMEN, "orbitra_sparse": ORBITRA}


def build_pptx(spec: dict, path: Path) -> Path:
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Inches(13.333), Inches(7.5)
    layout = presentation.slide_layouts[5]  # title only
    for slide_spec in spec["slides"]:
        slide = presentation.slides.add_slide(layout)
        slide.shapes.title.text = slide_spec["title"]
        box = slide.shapes.add_textbox(Inches(0.8), Inches(1.7), Inches(11.5), Inches(3.2))
        frame = box.text_frame
        frame.word_wrap = True
        for index, line in enumerate(slide_spec["lines"]):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.text = line
            paragraph.font.size = Pt(20)
        grid = slide_spec.get("table")
        if grid:
            shape = slide.shapes.add_table(len(grid), len(grid[0]), Inches(0.8), Inches(4.9), Inches(11.5), Inches(0.5 * len(grid)))
            for r, row in enumerate(grid):
                for c, value in enumerate(row):
                    shape.table.cell(r, c).text = value
    path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(path))
    return path


def build_pdf(spec: dict, path: Path) -> Path:
    width, height = landscape(letter)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=(width, height))
    pdf.setTitle(spec["name"])
    for slide_spec in spec["slides"]:
        pdf.setFont("Helvetica-Bold", 30)
        pdf.drawString(54, height - 80, slide_spec["title"])
        pdf.setFont("Helvetica", 15)
        y = height - 140
        for line in slide_spec["lines"]:
            words, current = line.split(), ""
            for word in words:
                candidate = f"{current} {word}".strip()
                if pdf.stringWidth(candidate, "Helvetica", 15) > width - 108:
                    pdf.drawString(54, y, current)
                    y -= 20
                    current = word
                else:
                    current = candidate
            pdf.drawString(54, y, current)
            y -= 30
        grid = slide_spec.get("table")
        if grid:
            table = Table(grid, colWidths=[(width - 108) / len(grid[0])] * len(grid[0]), rowHeights=26)
            table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.8, colors.black), ("FONT", (0, 0), (-1, -1), "Helvetica", 13),
                                       ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 13), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
            _, table_height = table.wrap(width - 108, height)
            table.drawOn(pdf, 54, y - table_height - 10)
        pdf.showPage()
    pdf.save()
    return path


def main() -> None:
    for stem, spec in SPECS.items():
        print(build_pptx(spec, DECK_DIR / f"{stem}.pptx"))
        print(build_pdf(spec, DECK_DIR / f"{stem}.pdf"))


if __name__ == "__main__":
    main()
