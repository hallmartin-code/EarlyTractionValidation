"""Command line interface.

    python -m traction_validation.cli analyze deck.pdf [--engine rules|llm|auto] [--output-dir DIR] [--preview] [--no-email]
    python -m traction_validation.cli template [PATH] [--preview]
    python -m traction_validation.cli serve [--host 127.0.0.1] [--port 8060]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from traction_validation.config import get_settings
from traction_validation.extractors.base import ExtractionError
from traction_validation.upload import UploadValidationError
from traction_validation.utils.logging_setup import configure_logging


def _analyze(args: argparse.Namespace) -> int:
    from traction_validation.pipeline import PipelineError, analyze_file
    from traction_validation.reports.pdf_generator import LayoutError

    settings = get_settings()
    if args.engine:
        settings = settings.with_overrides(engine=args.engine)
    if args.no_ocr:
        settings = settings.with_overrides(ocr_enabled=False)
    configure_logging(settings.log_level if not args.quiet else "WARNING", settings.log_file)
    path = Path(args.deck)
    try:
        result = analyze_file(path, path.name, settings, Path(args.output_dir) if args.output_dir else None, send_email=not args.no_email)
    except (UploadValidationError, ExtractionError) as exc:
        print(f"Cannot analyze {path.name}: {exc}", file=sys.stderr)
        return 2
    except (PipelineError, LayoutError) as exc:
        print(f"Analysis failed: {exc}", file=sys.stderr)
        return 1

    a = result.analysis
    print(f"\n{a.company.name.value if a.company.name.provided else path.stem} — Traction Validation Review")
    print(f"  Score:      {a.score.total}/100   Stage: {a.score.stage.value}   Engine: {a.engine.name}")
    print(f"  Conclusion: {a.assessment.conclusion.value}")
    print(f"  {a.assessment.rationale}")
    print("\n  Score components:")
    for c in a.score.components:
        print(f"    {c.name:<28} {c.score:>2}/{c.max_score:<2}  {c.reasoning}")
    print(f"\n  Claims ({len(a.claims)}):")
    for c in a.claims:
        flag = "  [overstated wording]" if c.misleading_terminology else ""
        print(f"    {c.id} S{c.slide:<3} L{c.evidence_level} {c.category_label:<44} {c.confidence.value:<6} "
              f"{(c.value_text or ''):<12} {c.claim[:70]}{flag}")
    if a.consistency_issues:
        print("\n  Consistency:")
        for i in a.consistency_issues:
            print(f"    {i.status.value:<9} {i.check:<38} {i.title}")
    if a.assessment.strengths:
        print("\n  Strengths:")
        for s in a.assessment.strengths:
            print(f"    + {s}")
    print("\n  Investor questions:")
    for q in a.diligence_questions:
        print(f"    {q.rank}. {q.question}")
    print(f"\n  Bottom line: {a.assessment.bottom_line}")
    for w in a.warnings:
        print(f"  Warning: {w}")
    failed = [c for c in a.quality_control if not c.passed]
    print(f"\n  PDF QC: {len(a.quality_control) - len(failed)}/{len(a.quality_control)} checks passed")
    print(f"  PDF:  {result.pdf_path}")
    print(f"  JSON: {result.json_path}")
    if result.email is not None:
        print(f"  Email: {'sent' if result.email.sent else 'NOT sent'} ({result.email.detail})")
    elif args.no_email:
        print("  Email: skipped (--no-email)")
    if args.preview and result.pdf_path:
        from traction_validation.reports.pdf_qc import render_preview

        png = render_preview(result.pdf_path, result.pdf_path.with_suffix(".png"))
        print(f"  PNG:  {png}")
    return 0


def _template(args: argparse.Namespace) -> int:
    from traction_validation.reports.report_template import DEFAULT_TEMPLATE_PATH, generate_template_pdf

    settings = get_settings()
    configure_logging("WARNING", settings.log_file)
    path = Path(args.path) if args.path else DEFAULT_TEMPLATE_PATH
    try:
        result = generate_template_pdf(path, settings)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Template PDF: {result.path}  (QC {sum(c.passed for c in result.checks)}/{len(result.checks)} passed)")
    if args.preview:
        from traction_validation.reports.pdf_qc import render_preview

        print(f"Template PNG: {render_preview(path, path.with_suffix('.png'))}")
    return 0


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("traction_validation.app:app", host=args.host, port=args.port, workers=1)
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(prog="traction_validation", description="Traction Validation Review for pitch decks (PDF/PPT/PPTX).")
    sub = parser.add_subparsers(dest="command", required=True)
    analyze = sub.add_parser("analyze", help="Analyze a deck, write the one-page PDF and JSON, and email the result if enabled.")
    analyze.add_argument("deck", help="Path to a .pdf, .pptx or .ppt pitch deck")
    analyze.add_argument("--engine", choices=["auto", "rules", "llm"], help="Override TV_ENGINE")
    analyze.add_argument("--output-dir", help="Directory for outputs (default: TV_OUTPUT_DIR or ./output)")
    analyze.add_argument("--preview", action="store_true", help="Also render a PNG preview of the PDF")
    analyze.add_argument("--no-ocr", action="store_true", help="Disable OCR of image-only PDF pages")
    analyze.add_argument("--no-email", action="store_true", help="Do not email the report even if email is enabled")
    analyze.add_argument("--quiet", action="store_true", help="Only print warnings from the log")
    analyze.set_defaults(func=_analyze)
    serve = sub.add_parser("serve", help="Run the web upload interface.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8060)
    serve.set_defaults(func=_serve)
    template = sub.add_parser("template", help="Write the blank one-page report structure template PDF.")
    template.add_argument("path", nargs="?", help="Output path (default: templates/traction_validation_TEMPLATE.pdf)")
    template.add_argument("--preview", action="store_true", help="Also render a PNG preview of the template")
    template.set_defaults(func=_template)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
