"""Create a two-page results brief from the recorded mini-study, without inference."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "experiments/three-model-mini-20261116"
OUTPUT = ROOT / "output/pdf/ai4swe-three-model-results-2026-11-16.pdf"
NAVY = colors.HexColor("#183047")
TEAL = colors.HexColor("#087C83")
MUTED = colors.HexColor("#536477")
PALE = colors.HexColor("#EDF4F6")
RULE = colors.HexColor("#DCE4EA")
WIDTH = 528


def main():
    summary = json.loads((DATA / "study-summary.json").read_text(encoding="utf-8"))
    ledger = json.loads((DATA / "controls/subscription-matrix/ledger.json").read_text(encoding="utf-8"))
    calls = list(csv.DictReader((DATA / "model-calls.csv").open(encoding="utf-8", newline="")))
    by_run = defaultdict(list)
    by_model = defaultdict(list)
    for call in calls:
        by_run[call["run_id"]].append(call)
        by_model[call["model_id"]].append(call)
    rows = summary["anchor"] + summary["additional_task_coverage"]
    for row in rows:
        cs = by_run[row["run_id"]]
        row["input_tokens"] = sum(int(c["input_tokens"]) for c in cs)
        row["output_tokens"] = sum(int(c["output_tokens"]) for c in cs)
        assert row["tokens"] == row["input_tokens"] + row["output_tokens"]
    trial_tokens = sum(r["tokens"] for r in rows)
    smoke_tokens = sum(json.loads((DATA / f"{m}-smoke.json").read_text())["input_tokens"]
                       + json.loads((DATA / f"{m}-smoke.json").read_text())["output_tokens"]
                       for m in ("terra", "haiku", "hydrogen"))
    assert trial_tokens + smoke_tokens == ledger["tokens"]
    assert summary["trials"] == summary["successes"] == 12
    assert summary["checks_passed"] == summary["checks_total"] == 60

    font_dir = Path("C:/Windows/Fonts")
    pdfmetrics.registerFont(TTFont("Brief", str(font_dir / "segoeui.ttf")))
    pdfmetrics.registerFont(TTFont("BriefBold", str(font_dir / "segoeuib.ttf")))
    pdfmetrics.registerFontFamily("Brief", normal="Brief", bold="BriefBold", italic="Brief", boldItalic="BriefBold")
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle("TitleBrief", fontName="BriefBold", fontSize=23, leading=27, textColor=NAVY, spaceAfter=7))
    styles.add(ParagraphStyle("SectionBrief", fontName="BriefBold", fontSize=12, leading=15, textColor=NAVY, spaceBefore=12, spaceAfter=7))
    styles.add(ParagraphStyle("BodyBrief", fontName="Brief", fontSize=9.3, leading=13, textColor=NAVY, spaceAfter=7))
    styles.add(ParagraphStyle("SmallBrief", fontName="Brief", fontSize=8.1, leading=11, textColor=MUTED, spaceAfter=6))
    styles.add(ParagraphStyle("CellBrief", fontName="Brief", fontSize=8.7, leading=11, textColor=NAVY))
    styles.add(ParagraphStyle("HeadBrief", fontName="BriefBold", fontSize=8.2, leading=10, textColor=colors.white))
    styles.add(ParagraphStyle("CardBrief", fontName="Brief", fontSize=8.5, leading=14, textColor=MUTED, alignment=TA_LEFT))

    def p(text, style="BodyBrief"):
        return Paragraph(text, styles[style])

    def table(headers, data, widths, numeric_from=1):
        rendered = [[p(str(h), "HeadBrief") for h in headers]]
        rendered += [[p(str(x), "CellBrief") for x in row] for row in data]
        t = Table(rendered, colWidths=widths, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F8FA")]),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, NAVY),
            ("LINEBELOW", (0, 1), (-1, -1), 0.35, RULE),
        ]))
        return t

    def cards(items):
        cells = []
        for index, (value, label) in enumerate(items):
            if index:
                cells.append("")
            cells.append(p(f'<font face="BriefBold" size="21" color="#087C83">{value}</font><br/>{label}', "CardBrief"))
        t = Table([cells], colWidths=[170, 9, 170, 9, 170], rowHeights=62)
        commands = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 12)]
        for column in (0, 2, 4):
            commands.append(("BACKGROUND", (column, 0), (column, 0), PALE))
        t.setStyle(TableStyle(commands))
        return t

    def chrome(canvas, doc):
        canvas.setFillColor(TEAL)
        canvas.rect(42, 769, 25, 3, fill=1, stroke=0)
        canvas.setFont("BriefBold", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(74, 767, "AI4SWE  /  PILOT RESULTS")
        canvas.setStrokeColor(RULE)
        canvas.line(42, 31, 570, 31)
        canvas.setFont("Brief", 7.4)
        canvas.drawString(42, 20, "November 16, 2026 | Subscription-only | Low effort | Coding fixtures")
        canvas.drawRightString(570, 20, f"{doc.page} / 2")

    names = {"terra": "Terra", "haiku": "Haiku", "hydrogen": "Hydrogen"}
    anchors = {(r["leader"], r["worker"]): r for r in summary["anchor"]}
    ordered = [anchors[(None, m)] for m in names]
    ordered += [anchors[(leader, worker)] for leader in names for worker in names if leader != worker]
    data = []
    for row in ordered:
        label = f'{names[row["worker"]]} solo' if not row["leader"] else f'{names[row["leader"]]} leads {names[row["worker"]]}'
        data.append([label, f'{row["elapsed_seconds"]:.1f}', f'{row["input_tokens"]:,}',
                     f'{row["output_tokens"]:,}', row["model_calls"], f'{row["checks_passed"]}/{row["checks_total"]}'])

    story = [p("Time, context and correctness", "TitleBrief"),
             p("Three-model mini-study | November 16, 2026<br/>GPT-6.1 Terra / Claude Haiku 5.5 / Gemini 4 Hydrogen", "SmallBrief"),
             Spacer(1, 8), cards([("12 / 12", "workflows completed correctly"), ("60 / 60", "final correctness checks passed"), ("12m 46s", "model-run wall time")]),
             Spacer(1, 11), p("<b>Design:</b> all three solos and six ordered leader/worker pairs ran the same clamp task once. Three additional solos covered the other coding task types. All runs used low effort, with no local model or separately billed API route."),
             p("Common task: clamp", "SectionBrief"),
             table(["Condition", "Time (s)", "Input tokens", "Output tokens", "Calls", "Checks"], data, [170, 57, 88, 86, 54, 73]),
             Spacer(1, 5), p("Input/output figures are cumulative across the calls in each workflow. Calls include both roles for a pair; context can be replayed between calls. Every row is n=1.", "SmallBrief"),
             p("Other coding task types", "SectionBrief")]
    extra_names = {"code-slug": "ASCII slug", "code-intervals": "Interval merging", "code-csv": "CSV parsing"}
    extra = [[extra_names[r["task_id"]], names[r["worker"]] + " solo", f'{r["elapsed_seconds"]:.1f}',
              f'{r["input_tokens"]:,}', f'{r["output_tokens"]:,}', "5/5"] for r in summary["additional_task_coverage"]]
    story += [table(["Task", "Condition", "Time (s)", "Input tokens", "Output tokens", "Checks"], extra,
                    [119, 113, 57, 88, 86, 65]),
              Spacer(1, 8), p("Correctness comes from controller-owned final checks on saved code, not the model's claim of success. All twelve workflows completed, all sixty checks passed, and no protocol errors were recorded.", "SmallBrief"), PageBreak(),
              p("Context footprint and interpretation", "TitleBrief"),
              p("Native usage counters | Trial calls only, except where explicitly noted", "SmallBrief"), Spacer(1, 7)]
    total_input = sum(int(c["input_tokens"]) for c in calls)
    total_output = sum(int(c["output_tokens"]) for c in calls)
    total_cache = sum(int(c["cache_tokens"] or 0) for c in calls)
    story += [cards([(f"{total_input:,}", "cumulative input tokens"), (f"{total_output:,}", "output tokens"), (f"{total_cache:,}", "reported cached input tokens")]), Spacer(1, 10),
              p("<b>Context definition.</b> Input tokens include native client/system instructions, the task, and prior conversation/tool observations supplied to each response. Cumulative input counts repeated context again; it does not measure a single context window or unique content. Cached input is a subset of input, so it is not added again."),
              p("Per-model context usage", "SectionBrief")]
    context_rows = []
    for mid in names:
        cs = by_model[mid]
        ins = [int(c["input_tokens"]) for c in cs]
        context_rows.append([names[mid], len(cs), f"{sum(ins):,}", f"{sum(int(c['output_tokens']) for c in cs):,}",
                             f"{sum(int(c['cache_tokens'] or 0) for c in cs):,}", f"{mean(ins):,.0f}", f"{max(ins):,}"])
    story += [table(["Model", "Calls", "Input", "Output", "Cached input", "Avg input / call", "Peak input / call"],
                    context_rows, [80, 42, 83, 65, 88, 85, 85]), Spacer(1, 5),
              p("These totals mix solo, leader and worker roles. Tokenizers, hidden client prompts and cache reporting differ by provider; raw token counts are not normalized model costs. Peak input is the largest recorded request, not the advertised context-window capacity.", "SmallBrief"),
              p("Solo versus pair on the common task", "SectionBrief")]
    comparison = []
    for label, selected in [("Solo (n=3)", [r for r in summary['anchor'] if r['leader'] is None]),
                            ("Pair (n=6)", [r for r in summary['anchor'] if r['leader'] is not None])]:
        comparison.append([label, f"{mean(r['elapsed_seconds'] for r in selected):.1f}",
                           f"{mean(r['tokens'] for r in selected):,.0f}",
                           f"{mean(r['model_calls'] for r in selected):.1f}", "100%"])
    story += [table(["Group", "Mean time (s)", "Mean total tokens", "Mean calls", "Checks passed"], comparison,
                    [118, 99, 118, 91, 102]), Spacer(1, 7),
              p("<b>Observed:</b> pairs used more review/coordination and took longer on this simple task. All solos already passed, so this sample shows no correctness advantage from pairing. Harder unseen tasks and repetitions are needed to test whether that overhead is worthwhile."),
              p("Scope, totals and validation", "SectionBrief"),
              p(f"The twelve workflows used {len(calls)} calls and {trial_tokens:,} tokens (input + output). Including three startup smoke calls, the study ledger recorded {ledger['requests']} submissions and {ledger['tokens']:,} native tokens. There was no unknown usage. Dollar charges were not measured; API list-price estimates were not substituted for subscription costs."),
              p("Time includes native client startup, account checks, network, remote inference and local WASI verification. This is a sparse four-task sample with one repetition per anchor cell, not a full factorial or a model ranking. Requested model IDs are mutable aliases; Codex/Google JSON do not attest a resolved model ID."),
              p("<b>Verification:</b> 234 regression tests passed; eight real-UI tests were excluded. All study permits were revoked, owned workers stopped and local models were idle after completion. Models had restricted tools and process limits; generated code ran inside read-only WASI."),
              Spacer(1, 4), p("Sources: experiments/three-model-mini-20261116/<br/>study-summary.json, trials.csv, model-calls.csv, plan.json, full-tests.txt, cleanup-verification.json. The study finished before its fixed time limit.", "SmallBrief")]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(OUTPUT), pagesize=letter, leftMargin=42, rightMargin=42,
                            topMargin=43, bottomMargin=42, title="AI4SWE mini-study: time, context and correctness",
                            author="AI4SWE project", subject="Three-model solo and leader/worker pilot results")
    doc.build(story, onFirstPage=chrome, onLaterPages=chrome)
    reader = PdfReader(OUTPUT)
    assert len(reader.pages) == 2, f"Expected two pages, got {len(reader.pages)}"
    text = "\n".join(page.extract_text() for page in reader.pages)
    for value in ("60 / 60", "746,260", "13,408", "298,596", "781,523", "234", "105.4", "56.3"):
        assert value in text, f"Missing report value: {value}"
    print(json.dumps({"output": str(OUTPUT), "pages": len(reader.pages), "bytes": OUTPUT.stat().st_size,
                      "trial_calls": len(calls), "trial_tokens": trial_tokens}, indent=2))


if __name__ == "__main__":
    main()
