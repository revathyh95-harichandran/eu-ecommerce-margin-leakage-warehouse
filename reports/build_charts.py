"""
Render the executive charts from the Gold reporting models.

Reads only aggregated prod.rpt_* tables (no row-level or personal data) and writes:
    docs/images/*.png         high-resolution charts for README, docs and the deck
    docs/kpi_summary.json     headline KPIs used by the deck and the docs

    python reports/build_charts.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("DUCKDB_PATH", PROJECT_ROOT / "data" / "warehouse.duckdb"))
IMG_DIR = PROJECT_ROOT / "docs" / "images"
KPI_FILE = PROJECT_ROOT / "docs" / "kpi_summary.json"

# One consistent visual system for every chart.
BLUE = "#257de0"     # revenue / positive steps / primary series
ORANGE = "#f47230"   # cost steps / leakage
AQUA = "#00b894"     # second series
TOTAL = "#4a4a4a"    # subtotal and total bars
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.edgecolor": GRID,
    "axes.labelcolor": TEXT_2,
    "axes.titlecolor": TEXT,
    "axes.titlesize": 14,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "xtick.color": TEXT_2,
    "ytick.color": TEXT_2,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "axes.axisbelow": True,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
    "figure.facecolor": "white",
})


def eur(value: float, digits: int = 0) -> str:
    """European money format: 1234567.8 -> '1.234.568 €'."""
    text = f"{value:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} €"


def pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f} %".replace(".", ",")


def eur_axis(ax, axis: str = "y", thousands: bool = True) -> None:
    def fmt(v, _):
        return eur(v / 1000) .replace(" €", "k €") if thousands else eur(v)
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(mticker.FuncFormatter(fmt))


def subtitle(ax, text: str) -> None:
    ax.text(0, 1.02, text, transform=ax.transAxes, color=TEXT_2, fontsize=10, va="bottom")


def waterfall(ax, labels, values, kinds, label_offset: float | None = None) -> None:
    """kinds: 'up' (adds), 'down' (subtracts), 'total' (absolute bar from zero)."""
    running = 0.0
    label_offset = label_offset if label_offset is not None else abs(max(values)) * 0.012
    for i, (label, value, kind) in enumerate(zip(labels, values, kinds)):
        if kind == "total":
            bottom, height, color = 0, value, TOTAL
            running = value
        elif kind == "up":
            bottom, height, color = running, value, BLUE
            running += value
        else:
            bottom, height, color = running - value, value, ORANGE
            running -= value
        ax.bar(i, height, bottom=bottom, color=color, width=0.62, edgecolor="white", linewidth=2)
        sign = "" if kind == "total" else ("+" if kind == "up" else "−")
        ax.text(i, bottom + height + label_offset, f"{sign}{eur(value / 1000)}".replace(" €", "k €"),
                ha="center", va="bottom", fontsize=9.5, color=TEXT)
    ax.set_xticks(range(len(labels)), labels, fontsize=9.5)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)


def main() -> None:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    q = lambda sql: con.execute(sql).df()  # noqa: E731

    # Only full business months (purchases late on 30 June UTC fall into July in Berlin time).
    monthly = q("""select * from prod.rpt_margin_waterfall_monthly
                   where month_start_date between '2025-07-01' and '2026-06-01' order by month_start_date""")
    carriers = q("select * from prod.rpt_carrier_sla_scorecard order by last_mile_sla_breach_rate")
    tiers = q("""select * from prod.rpt_seller_tier_performance
                 order by case fulfillment_tier_at_order when 'Gold' then 1 when 'Silver' then 2 else 3 end""")
    recon = q("select * from prod.rpt_ops_finance_reconciliation order by month_start_date")
    dq = q("select quality_gate, sum(affected_rows) as rows from prod.rpt_data_quality_summary group by 1")
    con.close()

    t = monthly.sum(numeric_only=True)
    sla_refund = float(t.sla_refund_eur)
    other_refund = float(t.refund_eur - t.sla_refund_eur)
    net_revenue = float(t.commission_eur + t.shipping_fee_eur)

    # --- 1. Annual unit-economics waterfall ---------------------------------
    fig, ax = plt.subplots(figsize=(12.5, 5.6))
    labels = ["Commission\nrevenue", "Shipping fees\ncharged", "Marketplace\nnet revenue", "Last-mile\ncarrier cost",
              "Payment\nfees", "Other\nrefunds", "SLA breach\nrefunds", "Net\ncontribution"]
    values = [float(t.commission_eur), float(t.shipping_fee_eur), net_revenue, float(t.carrier_cost_eur),
              float(t.payment_fee_eur), other_refund, sla_refund, float(t.net_contribution_eur)]
    waterfall(ax, labels, values, ["up", "up", "total", "down", "down", "down", "down", "total"])
    eur_axis(ax)
    ax.set_title("SLA refunds are the largest controllable leak in marketplace margin", pad=24)
    subtitle(ax, "12 months, Jul 2025 – Jun 2026, all EU markets, EUR")
    fig.savefig(IMG_DIR / "01_margin_waterfall.png")
    plt.close(fig)

    # --- 2. Monthly margin before vs after refunds ---------------------------
    fig, ax = plt.subplots(figsize=(11, 5))
    x = monthly["month_start_date"]
    before = monthly["contribution_margin_before_refunds_pct"]
    after = monthly["net_contribution_margin_pct"]
    ax.fill_between(x, after, before, color=ORANGE, alpha=0.15, linewidth=0)
    ax.plot(x, before, color=BLUE, linewidth=2, marker="o", markersize=5)
    ax.plot(x, after, color=ORANGE, linewidth=2, marker="o", markersize=5)
    ax.text(x.iloc[-1], before.iloc[-1], "  before refunds", color=TEXT, va="center", fontsize=10)
    ax.text(x.iloc[-1], after.iloc[-1], "  after refunds (net)", color=TEXT, va="center", fontsize=10)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: pct(v, 0)))
    ax.set_ylim(bottom=min(0, after.min() * 1.2))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b %y"))
    ax.set_title("Net contribution margin collapses in peak season", pad=24)
    subtitle(ax, "Contribution margin as % of gross sales; shaded gap = refunds and goodwill vouchers")
    ax.margins(x=0.02)
    ax.set_xlim(right=x.iloc[-1] + (x.iloc[-1] - x.iloc[0]) * 0.2)
    ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=[1, 3, 5, 7, 9, 11]))
    fig.savefig(IMG_DIR / "02_monthly_margin_trend.png")
    plt.close(fig)

    # --- 3. SLA breach rate per month ----------------------------------------
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.bar(monthly["month_start_date"], monthly["last_mile_sla_breach_rate"], width=20, color=BLUE)
    for xi, yi in zip(monthly["month_start_date"], monthly["last_mile_sla_breach_rate"]):
        ax.text(xi, yi + 0.004, pct(yi, 0), ha="center", fontsize=9, color=TEXT)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: pct(v, 0)))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b %y"))
    ax.grid(axis="x", visible=False)
    ax.set_title("Last-mile SLA breach rate by month", pad=24)
    subtitle(ax, "Share of delivered orders that arrived after the promised date")
    fig.savefig(IMG_DIR / "03_sla_breach_rate_monthly.png")
    plt.close(fig)

    # --- 4. Carrier scorecard -------------------------------------------------
    fig, ax = plt.subplots(figsize=(11, 4.6))
    y = range(len(carriers))
    ax.barh(y, carriers["carrier_caused_breach_rate"], color=ORANGE, height=0.55, label="Carrier transit delay")
    ax.barh(y, carriers["last_mile_sla_breach_rate"] - carriers["carrier_caused_breach_rate"],
            left=carriers["carrier_caused_breach_rate"], color=BLUE, height=0.55, label="Late seller dispatch",
            edgecolor="white", linewidth=2)
    for yi, row in zip(y, carriers.itertuples()):
        ax.text(row.last_mile_sla_breach_rate + 0.004, yi,
                f"{pct(row.last_mile_sla_breach_rate)}  ·  {eur(row.sla_refund_per_order_eur, 2)} refunds / order",
                va="center", fontsize=9.5, color=TEXT)
    ax.set_yticks(list(y), carriers["carrier_name"])
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: pct(v, 0)))
    ax.set_xlim(right=carriers["last_mile_sla_breach_rate"].max() * 1.75)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", frameon=False)
    ax.set_title("Carrier scorecard: who breaks the delivery promise?", pad=24)
    subtitle(ax, "SLA breach rate of delivered orders, split by root cause")
    fig.savefig(IMG_DIR / "04_carrier_sla_scorecard.png")
    plt.close(fig)

    # --- 5. Seller tier performance (SCD2 tier at order time) ---------------
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    for ax, col, title in [
        (axes[0], "late_dispatch_rate", "Late seller dispatch rate"),
        (axes[1], "net_contribution_margin_pct", "Net contribution margin"),
    ]:
        ax.bar(tiers["fulfillment_tier_at_order"], tiers[col], color=BLUE, width=0.55)
        for xi, yi in enumerate(tiers[col]):
            offset = abs(tiers[col]).max() * 0.03
            ax.text(xi, yi + offset if yi >= 0 else yi - offset, pct(yi), ha="center",
                    va="bottom" if yi >= 0 else "top", fontsize=10, color=TEXT)
        ax.margins(y=0.12)
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: pct(v, 1)))
        ax.axhline(0, color=TEXT_2, linewidth=0.8)
        ax.grid(axis="x", visible=False)
        ax.set_title(title, fontsize=12)
    fig.suptitle("Seller tier at the time of the order (SCD Type 2)", x=0.01, ha="left",
                 fontsize=14, fontweight="bold", color=TEXT)
    fig.tight_layout()
    fig.savefig(IMG_DIR / "05_seller_tier_performance.png")
    plt.close(fig)

    # --- 6. Ops vs Finance bridge --------------------------------------------
    r = recon.sum(numeric_only=True)
    fig, ax = plt.subplots(figsize=(11, 5.6))
    labels = ["Ops dashboard\nGMV", "Duplicate\nfan-out", "Clean GMV", "Shipping\nfees",
              "Vouchers", "Refunds &\ncancellations", "Finance\nnet cash"]
    values = [float(r.ops_reported_gmv_eur), float(r.duplicate_fanout_eur), float(r.clean_gmv_eur),
              float(r.shipping_fee_eur), float(r.voucher_eur), float(r.refund_eur), float(r.finance_net_cash_eur)]
    floor = round(min(values[0], values[-1]) * 0.85, -5)
    waterfall(ax, labels, values, ["total", "down", "total", "up", "down", "down", "total"],
              label_offset=(max(values) - floor) * 0.015)
    eur_axis(ax)
    ax.set_ylim(bottom=floor)
    tz_monthly = float(recon["timezone_cutoff_eur"].abs().max())
    ax.set_title("One number: bridging the Operations and Finance views", pad=42)
    subtitle(ax, f"12 months, EUR (axis starts at {eur(floor / 1000)})".replace(" €)", "k €)") +
             f". Unexplained remainder: {eur(float(r.unexplained_eur))} (quarantined rows).\n"
             f"Separately, the UTC vs Berlin month cut-off moves up to {eur(tz_monthly)} between months.")
    fig.savefig(IMG_DIR / "06_ops_finance_bridge.png")
    plt.close(fig)

    # --- KPI summary for docs and the deck -----------------------------------
    gross = float(t.gross_sales_eur)
    kpis = {
        "period": "2025-07-01 to 2026-06-30",
        "orders": int(t.orders),
        "delivered_orders": int(t.delivered_orders),
        "gross_sales_eur": round(gross, 2),
        "commission_eur": round(float(t.commission_eur), 2),
        "carrier_cost_eur": round(float(t.carrier_cost_eur), 2),
        "payment_fee_eur": round(float(t.payment_fee_eur), 2),
        "refund_eur": round(float(t.refund_eur), 2),
        "sla_refund_eur": round(sla_refund, 2),
        "net_contribution_eur": round(float(t.net_contribution_eur), 2),
        "net_contribution_margin_pct": round(float(t.net_contribution_eur) / gross, 4),
        "contribution_margin_before_refunds_pct": round(float(t.net_contribution_eur + t.refund_eur) / gross, 4),
        "last_mile_sla_breach_rate": round(float(t.sla_breached_orders) / float(t.delivered_orders), 4),
        "worst_carrier": carriers.iloc[-1]["carrier_name"],
        "worst_carrier_breach_rate": round(float(carriers.iloc[-1]["last_mile_sla_breach_rate"]), 4),
        "best_carrier": carriers.iloc[0]["carrier_name"],
        "best_carrier_breach_rate": round(float(carriers.iloc[0]["last_mile_sla_breach_rate"]), 4),
        "tier_late_dispatch_rate": {row.fulfillment_tier_at_order: round(float(row.late_dispatch_rate), 4) for row in tiers.itertuples()},
        "commission_misstatement_if_current_tier_eur": round(float(tiers["commission_misstatement_eur"].sum()), 2),
        "commission_misstatement_abs_eur": round(float(tiers["commission_misstatement_eur"].abs().sum()), 2),
        "orders_with_tier_changed_since": int(tiers["orders_with_tier_changed_since"].sum()),
        "ops_reported_gmv_eur": round(float(r.ops_reported_gmv_eur), 2),
        "finance_net_cash_eur": round(float(r.finance_net_cash_eur), 2),
        "ops_vs_finance_gap_eur": round(float(r.ops_vs_finance_gap_eur), 2),
        "duplicate_fanout_eur": round(float(r.duplicate_fanout_eur), 2),
        "unexplained_eur": round(float(r.unexplained_eur), 2),
        "rows_quarantined_at_ingestion": int(dq.loc[dq.quality_gate == "ingestion_dlq", "rows"].sum()),
        "orders_blocked_by_timeline_breaker": int(dq.loc[dq.quality_gate == "timeline_circuit_breaker", "rows"].sum()),
    }
    KPI_FILE.write_text(json.dumps(kpis, indent=2), encoding="utf-8")
    print(json.dumps(kpis, indent=2))


if __name__ == "__main__":
    main()
