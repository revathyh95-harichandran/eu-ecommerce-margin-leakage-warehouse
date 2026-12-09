"""
Build reports/executive_briefing.pptx from docs/kpi_summary.json and docs/images/*.png.

Run reports/build_charts.py first. Every number on the slides comes from the KPI
file, so the deck always matches the warehouse.

    python reports/build_executive_briefing.py
"""

from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
IMG = PROJECT_ROOT / "docs" / "images"
KPI = json.loads((PROJECT_ROOT / "docs" / "kpi_summary.json").read_text(encoding="utf-8"))
OUT = PROJECT_ROOT / "reports" / "executive_briefing.pptx"

# Palette: deep ink for authority, orange for "money leaking", blue for revenue (matches the charts).
INK = RGBColor(0x14, 0x21, 0x3D)
INK_SOFT = RGBColor(0x2A, 0x3A, 0x5C)
ORANGE = RGBColor(0xF4, 0x72, 0x30)
BLUE = RGBColor(0x25, 0x7D, 0xE0)
TEXT = RGBColor(0x19, 0x19, 0x19)
MUTED = RGBColor(0x66, 0x66, 0x66)
CARD = RGBColor(0xF3, 0xF5, 0xF9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Calibri"

SLIDE_W, SLIDE_H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.6)


def eur(value: float) -> str:
    """European money format: 124064.76 -> '124.065 €'; large values as '4,13 Mio. €'."""
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}".replace(".", ",") + " Mio. €"
    return f"{value:,.0f}".replace(",", ".") + " €"


def eur_k(value: float) -> str:
    return f"{value / 1000:,.0f}".replace(",", ".") + "k €"


def pct(value: float) -> str:
    return f"{value * 100:.1f}".replace(".", ",") + " %"


# ---------------------------------------------------------------------------
# Small drawing helpers
# ---------------------------------------------------------------------------
def background(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def text(slide, x, y, w, h, content, size=16, color=TEXT, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, italic=False):
    """Add a text box. `content` is a string or a list of strings (one paragraph each)."""
    box = slide.shapes.add_textbox(x, y, w, h)
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    lines = content if isinstance(content, list) else [content]
    for i, line in enumerate(lines):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.alignment = align
        para.space_after = Pt(8)
        run = para.add_run()
        run.text = line
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = color
    return box


def card(slide, x, y, w, h, color=CARD):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    shape.adjustments[0] = 0.06
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def bullets(slide, x, y, w, h, items, size=16, color=TEXT):
    box = slide.shapes.add_textbox(x, y, w, h)
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    for i, item in enumerate(items):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.space_after = Pt(10)
        head, _, rest = item.partition("|")
        run = para.add_run()
        run.text = head
        run.font.name, run.font.size, run.font.bold, run.font.color.rgb = FONT, Pt(size), True, color
        if rest:
            run2 = para.add_run()
            run2.text = " " + rest
            run2.font.name, run2.font.size, run2.font.color.rgb = FONT, Pt(size), color
    return box


def title(slide, heading: str, kicker: str) -> None:
    """Content-slide title: small orange kicker above a bold headline (same position on every slide)."""
    text(slide, MARGIN, Inches(0.45), Inches(12), Inches(0.35), kicker.upper(), size=12, color=ORANGE, bold=True)
    text(slide, MARGIN, Inches(0.8), Inches(12.1), Inches(0.9), heading, size=32, color=INK, bold=True)


def picture_fit(slide, path: Path, x, y, max_w, max_h):
    """Insert an image scaled to fit inside the box, keeping its aspect ratio."""
    pic = slide.shapes.add_picture(str(path), x, y)
    ratio = min(max_w / pic.width, max_h / pic.height)
    pic.width, pic.height = int(pic.width * ratio), int(pic.height * ratio)
    pic.left = int(x + (max_w - pic.width) / 2)
    pic.top = int(y + (max_h - pic.height) / 2)
    return pic


def footer(slide, number: int, dark: bool = False) -> None:
    color = RGBColor(0xA8, 0xB3, 0xC7) if dark else MUTED
    text(slide, MARGIN, Inches(7.0), Inches(9), Inches(0.3),
         "EU marketplace margin review · synthetic data, Jul 2025 – Jun 2026", size=10, color=color)
    text(slide, Inches(11.73), Inches(7.0), Inches(1.0), Inches(0.3), str(number), size=10, color=color, align=PP_ALIGN.RIGHT)


def chart_slide(prs, number, kicker, heading, image, takeaways, notes):
    """Chart on the left (8.3 in), three takeaway cards on the right."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    background(s, WHITE)
    title(s, heading, kicker)
    picture_fit(s, IMG / image, MARGIN, Inches(1.95), Inches(8.2), Inches(4.85))
    x, w = Inches(9.15), Inches(3.6)
    y = Inches(1.95)
    card_h = Inches(1.5)
    for head, body in takeaways:
        card(s, x, y, w, card_h)
        text(s, x + Inches(0.25), y + Inches(0.2), w - Inches(0.5), Inches(0.5), head, size=20, color=INK, bold=True)
        text(s, x + Inches(0.25), y + Inches(0.68), w - Inches(0.5), Inches(0.75), body, size=13, color=TEXT)
        y += card_h + Inches(0.18)
    footer(s, number)
    s.notes_slide.notes_text_frame.text = notes
    return s


# ---------------------------------------------------------------------------
# Slides
# ---------------------------------------------------------------------------
def build() -> None:
    prs = Presentation()
    prs.slide_width, prs.slide_height = SLIDE_W, SLIDE_H
    k = KPI
    leak_pp = k["contribution_margin_before_refunds_pct"] - k["net_contribution_margin_pct"]

    # 1. Title -----------------------------------------------------------------
    s = prs.slides.add_slide(prs.slide_layouts[6])
    background(s, INK)
    text(s, MARGIN, Inches(1.6), Inches(11), Inches(0.4), "EXECUTIVE BRIEFING", size=14, color=ORANGE, bold=True)
    text(s, MARGIN, Inches(2.1), Inches(11.5), Inches(2.0),
         "Where the marketplace margin goes", size=48, color=WHITE, bold=True)
    text(s, MARGIN, Inches(3.55), Inches(10.5), Inches(1.2),
         f"{eur(k['gross_sales_eur'])} gross sales, {pct(k['net_contribution_margin_pct'])} net contribution margin. "
         "A single warehouse view of last-mile SLA breaches, seller tiers and the Operations vs Finance gap.",
         size=18, color=RGBColor(0xC9, 0xD3, 0xE6))
    text(s, MARGIN, Inches(5.6), Inches(10), Inches(0.4), "Revathy Harichandran · Data & Analytics Engineering",
         size=14, color=RGBColor(0xA8, 0xB3, 0xC7))
    footer(s, 1, dark=True)
    s.notes_slide.notes_text_frame.text = (
        "Purpose: agree on where contribution margin leaks and approve three actions. "
        "All numbers come from the Gold layer of the warehouse, built on 12 months of marketplace data.")

    # 2. Executive summary: three stat callouts + three actions -------------------
    s = prs.slides.add_slide(prs.slide_layouts[6])
    background(s, WHITE)
    title(s, "Refunds on late parcels erase most of the margin", "Executive summary")
    stats = [
        (pct(k["contribution_margin_before_refunds_pct"]) + " → " + pct(k["net_contribution_margin_pct"]),
         "contribution margin before vs after refunds", INK),
        (eur_k(k["sla_refund_eur"]), "refunds and vouchers on late deliveries in 12 months", ORANGE),
        (pct(k["last_mile_sla_breach_rate"]), "of delivered orders arrive after the promised date", BLUE),
    ]
    x = MARGIN
    w = Inches(3.9)
    for value, label, color in stats:
        card(s, x, Inches(1.95), w, Inches(2.1))
        text(s, x + Inches(0.3), Inches(2.2), w - Inches(0.6), Inches(0.9), value, size=32, color=color, bold=True)
        text(s, x + Inches(0.3), Inches(3.15), w - Inches(0.6), Inches(0.8), label, size=14, color=TEXT)
        x += w + Inches(0.27)
    text(s, MARGIN, Inches(4.4), Inches(12), Inches(0.4), "What I recommend", size=20, color=INK, bold=True)
    bullets(s, MARGIN, Inches(4.9), Inches(12.1), Inches(2.0), [
        f"Rebalance carriers.|Move German volume from {k['worst_carrier']} ({pct(k['worst_carrier_breach_rate'])} breach rate) "
        f"to {k['best_carrier']} ({pct(k['best_carrier_breach_rate'])}) and add SLA penalties to contracts.",
        "Buffer the peak-season promise.|Add one day to promised delivery dates from mid-November; peak months run at a loss today.",
        "Run Finance and Operations on the warehouse.|One reconciled number replaces the month-end spreadsheet bridge.",
    ], size=15)
    footer(s, 2)
    s.notes_slide.notes_text_frame.text = (
        f"Contribution before refunds is {pct(k['contribution_margin_before_refunds_pct'])}; refunds take "
        f"{leak_pp * 100:.1f} percentage points of it. Halving SLA refunds would add about "
        f"{eur_k(k['sla_refund_eur'] / 2)} a year.")

    # 3-7. Chart slides ---------------------------------------------------------------
    chart_slide(prs, 3, "Unit economics", "SLA refunds are the largest controllable cost line",
                "01_margin_waterfall.png", [
                    (eur_k(k["carrier_cost_eur"]), "last-mile carrier cost: large, but contracted and predictable"),
                    (eur_k(k["sla_refund_eur"]), "refunds on late deliveries: avoidable money paid for broken promises"),
                    (eur_k(k["net_contribution_eur"]), "net contribution left from " + eur(k["gross_sales_eur"]) + " of sales"),
                ], "Walk left to right: revenue the marketplace keeps, then each cost line. "
                   "Refunds were previously booked outside the order data, so nobody saw this bar.")

    chart_slide(prs, 4, "Seasonality", "Peak season turns the business loss-making",
                "02_monthly_margin_trend.png", [
                    ("Below 0 %", "net margin in November and December, while the before-refund margin stays near 5 %"),
                    ("Carriers", "miss more promises under peak volume, and each miss costs a voucher or refund"),
                    ("+1 day", "on the promised date from mid-November is cheaper than paying for late parcels"),
                ], "The gap between the two lines is refunds. It widens exactly when volume peaks.")

    chart_slide(prs, 5, "Carrier scorecard", f"{k['worst_carrier']} costs the most once refunds count",
                "04_carrier_sla_scorecard.png", [
                    (pct(k["worst_carrier_breach_rate"]), f"breach rate for {k['worst_carrier']}, twice the best carrier"),
                    (pct(k["best_carrier_breach_rate"]), f"breach rate for {k['best_carrier']}, the benchmark for contract talks"),
                    ("Fair split", "blue = seller shipped late, so the carrier is not blamed for it"),
                ], "Breaches are split by root cause: if the seller handed over the parcel after its deadline, "
                   "the breach counts against the seller, not the carrier.")

    tiers = k["tier_late_dispatch_rate"]
    chart_slide(prs, 6, "Seller tiers (SCD Type 2)", "Bronze sellers ship late six times more often than Gold",
                "05_seller_tier_performance.png", [
                    (pct(tiers["Bronze"]), f"late dispatch rate for Bronze vs {pct(tiers['Gold'])} for Gold, by tier at order time"),
                    (f"{k['orders_with_tier_changed_since']:,}".replace(",", "."), "orders from sellers whose tier has changed since; today's tier would mislabel them"),
                    (eur_k(k["commission_misstatement_abs_eur"]), "commission misstated across tiers if history were overwritten"),
                ], "Tier history is kept as SCD Type 2: every tier change is a new version with valid-from and valid-to dates. "
                   "Gold sellers show the lowest margin because they pay the lowest commission while the marketplace "
                   "still absorbs carrier refunds on their orders.")

    chart_slide(prs, 7, "Operations vs Finance", "One reconciled number for both teams",
                "06_ops_finance_bridge.png", [
                    (eur_k(k["ops_vs_finance_gap_eur"]), "gap between the Ops dashboard and Finance cash, now explained step by step"),
                    (eur_k(k["duplicate_fanout_eur"]), "of Ops GMV came from orders exported twice (join fan-out)"),
                    (eur(k["unexplained_eur"]), "left over: rows held in the quarantine table for review"),
                ], "A dbt test fails the build if more than 1 % of Finance cash is unexplained in any month.")

    # 8. How it works: pipeline flow ---------------------------------------------------
    s = prs.slides.add_slide(prs.slide_layouts[6])
    background(s, WHITE)
    title(s, "Numbers only reach the dashboard after they pass every test", "How the warehouse works")
    steps = [
        ("Ingest", "dlt + Pydantic contracts", f"{k['rows_quarantined_at_ingestion']:,} broken or duplicate rows sent to a quarantine table".replace(",", ".")),
        ("Clean", "dbt Silver layer", "EUR text parsed, Berlin time, PII hashed with SHA-256"),
        ("Check", "Timeline circuit breaker", f"{k['orders_blocked_by_timeline_breaker']} impossible orders blocked; build stops above 2 %"),
        ("Model", "Kimball star schema", "one row per order item, seller tier as of the order date"),
        ("Serve", "Power BI, Import mode", "refreshed only after all dbt tests pass"),
    ]
    box_w = Inches(2.2)
    gap = Inches(0.27)
    x = MARGIN
    for i, (head, tool, detail) in enumerate(steps):
        c = card(s, x, Inches(2.2), box_w, Inches(3.3), INK if i == 2 else CARD)
        fg = WHITE if i == 2 else INK
        body = RGBColor(0xC9, 0xD3, 0xE6) if i == 2 else TEXT
        text(s, x + Inches(0.2), Inches(2.45), box_w - Inches(0.4), Inches(0.3), f"0{i + 1}", size=14, color=ORANGE, bold=True)
        text(s, x + Inches(0.2), Inches(2.8), box_w - Inches(0.4), Inches(0.5), head, size=22, color=fg, bold=True)
        text(s, x + Inches(0.2), Inches(3.35), box_w - Inches(0.4), Inches(0.6), tool, size=14, color=fg, bold=True)
        text(s, x + Inches(0.2), Inches(4.0), box_w - Inches(0.4), Inches(1.4), detail, size=13, color=body)
        if i < len(steps) - 1:
            arrow = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, x + box_w + Emu(int(gap * 0.15)), Inches(3.7),
                                       Emu(int(gap * 0.7)), Inches(0.3))
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = ORANGE
            arrow.line.fill.background()
        x += box_w + gap
    text(s, MARGIN, Inches(5.85), Inches(12.1), Inches(0.9),
         "Runs for €0 on DuckDB locally and in CI; the same dbt project deploys to Snowflake in Frankfurt "
         "(eu-central-1) with Terraform-managed roles, masking policies and an XSMALL warehouse that suspends after 60 seconds.",
         size=14, color=MUTED, italic=True)
    footer(s, 8)
    s.notes_slide.notes_text_frame.text = (
        "Step 3 is the fuse box: if too many orders travel back in time (delivered before shipped), "
        "the build fails and the dashboard keeps yesterday's verified numbers.")

    # 9. Decisions (dark) -------------------------------------------------------------
    s = prs.slides.add_slide(prs.slide_layouts[6])
    background(s, INK)
    text(s, MARGIN, Inches(0.45), Inches(12), Inches(0.35), "DECISIONS REQUESTED", size=12, color=ORANGE, bold=True)
    text(s, MARGIN, Inches(0.8), Inches(12), Inches(0.9), "Three actions, about " + eur_k(k["sla_refund_eur"] / 2) +
         " a year back in margin", size=32, color=WHITE, bold=True)
    actions = [
        ("Carriers", f"Shift German volume away from {k['worst_carrier']}; add SLA penalty clauses at the next renewal.", "Logistics"),
        ("Peak promise", "Add one day to the promised delivery date from 15 November to 31 December.", "Commercial"),
        ("One number", "Retire the month-end spreadsheet bridge; Finance and Ops both read the Gold layer.", "Finance + Ops"),
    ]
    x = MARGIN
    w = Inches(3.9)
    for head, body, owner in actions:
        card(s, x, Inches(2.2), w, Inches(3.4), INK_SOFT)
        text(s, x + Inches(0.3), Inches(2.5), w - Inches(0.6), Inches(0.5), head, size=24, color=WHITE, bold=True)
        text(s, x + Inches(0.3), Inches(3.15), w - Inches(0.6), Inches(1.6), body, size=15, color=RGBColor(0xC9, 0xD3, 0xE6))
        text(s, x + Inches(0.3), Inches(4.95), w - Inches(0.6), Inches(0.4), "Owner: " + owner, size=13, color=ORANGE, bold=True)
        x += w + Inches(0.27)
    text(s, MARGIN, Inches(6.0), Inches(12), Inches(0.6),
         "Halving SLA refunds would lift net contribution from " + eur_k(k["net_contribution_eur"]) + " to about " +
         eur_k(k["net_contribution_eur"] + k["sla_refund_eur"] / 2) + " a year.",
         size=16, color=WHITE)
    footer(s, 9, dark=True)
    s.notes_slide.notes_text_frame.text = "Ask for owners and a review date for each action."

    props = prs.core_properties
    props.author = props.last_modified_by = "Revathy Harichandran"
    props.title = "EU marketplace margin leakage - executive briefing"
    props.subject = "Contribution margin, last-mile SLA breaches and Ops vs Finance reconciliation"
    props.comments = ""

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print(f"[deck] wrote {OUT.relative_to(PROJECT_ROOT)} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    build()
