# Before / after: what the warehouse changed

Period analysed: **1 July 2025 – 30 June 2026**, 48,562 orders across 8 EU markets (synthetic data with the
same shape and flaws as a real marketplace export).

## 1. The headline: margin is almost gone, and I can say where it went

| Step | EUR | % of gross sales |
|---|---:|---:|
| Gross sales (merchandise + shipping fees) | 4,134,836 | 100.0 % |
| Commission revenue | 529,971 | 12.8 % |
| Shipping fees charged | ~152,000 | 3.7 % |
| − Last-mile carrier cost | 381,864 | 9.2 % |
| − Payment provider fees | 87,446 | 2.1 % |
| **= Contribution before refunds** | **~209,400** | **5.1 %** |
| − Refunds and goodwill vouchers | 191,555 | 4.6 % |
| … of which on late deliveries (SLA breaches) | 124,065 | 3.0 % |
| **= Net contribution** | **17,866** | **0.4 %** |

**Before:** the commercial team believed the marketplace ran at "around 5 % contribution". That is true only
*before* refunds. Refunds were booked in a customer-service tool and never joined to orders.

**After:** `fct_order_unit_economics` carries every cost line per order item. Refunds eat 4.7 percentage points
of a 5.1 % margin. Two thirds of the refund money (€124k) goes to customers whose parcel arrived late.

![Waterfall](images/01_margin_waterfall.png)

## 2. Peak season turns the business loss-making

In November and December the net margin drops **below zero** (-1.1 % and -1.2 %), while the before-refund margin
stays flat at about 5 %. Carriers miss more promises under peak volume, and every miss costs a voucher or a refund.

![Monthly margin](images/02_monthly_margin_trend.png)

**Action:** add peak-season capacity clauses to carrier contracts, or widen the promised delivery window
from mid-November, instead of paying for broken promises afterwards.

## 3. A fair carrier scorecard

Before, every late parcel was "the carrier's fault". The fact table now separates
`breach_cause = carrier_transit_delay` from `seller_late_dispatch` (seller handed the parcel over after its deadline).

| Carrier | SLA breach rate | Refund cost per delivered order |
|---|---:|---:|
| NordParcel | 14.8 % | €1.59 |
| AlpenFreight | 15.5 % | €2.15 |
| RheinExpress | 16.7 % | €2.14 |
| EuroLink Logistics | 18.4 % | €2.66 |
| CityHop Couriers | **29.5 %** | **€4.43** |

CityHop is the cheapest carrier on the rate card (€3.95 base), but after refunds it is the most expensive per
order. **Action:** shift volume away from CityHop in Germany, or renegotiate with an SLA penalty clause.

![Carriers](images/04_carrier_sla_scorecard.png)

## 4. Seller tiers, measured at the time of the order (SCD Type 2)

| Tier at order time | Late dispatch rate | Net contribution margin |
|---|---:|---:|
| Gold | 2.4 % | -0.8 % |
| Silver | 4.4 % | 1.0 % |
| Bronze | 14.3 % | 2.1 % |

- Bronze sellers ship late **6× more often** than Gold sellers. That is visible only because each order is joined
  to the tier the seller held *on that day*. 13,507 orders belong to sellers whose tier has changed since.
- Re-pricing history with *today's* tier would misstate commission revenue by €14.5k across tiers (€6.0k net).
- Gold sellers still have the lowest margin: they pay the lowest commission (12 %) but the marketplace still
  absorbs the carrier refunds on their orders. **Action:** review whether the Gold discount should depend on
  delivered-on-time performance, not only on dispatch speed.

![Tiers](images/05_seller_tier_performance.png)

## 5. One number for Operations and Finance

| Bridge step (12 months) | EUR |
|---|---:|
| Ops dashboard GMV (raw join, UTC months) | 4,038,284 |
| − Duplicate fan-out (orders exported twice) | 29,198 |
| = Clean GMV | ~4,009,000 |
| + Shipping fees, − vouchers, − refunds and cancellations | … |
| = Finance net cash (Berlin months) | 3,872,968 |
| Unexplained (rows held in the quarantine table) | 8,883 |

Before: a €165k gap that took Finance days of spreadsheet work each month-end. After: `rpt_ops_finance_reconciliation`
explains it line by line, and a dbt test fails the build if more than 1 % is left unexplained in any month.

![Bridge](images/06_ops_finance_bridge.png)

## 6. Data quality: what the pipeline refused to trust

- **2,039 rows** quarantined at ingestion (duplicates, missing keys, unparseable dates, "N/A" prices,
  review score 7), each with its reason, in `raw.quarantine_events`.
- **310 orders** blocked by the timeline circuit breaker (delivered before shipped, shipped before purchase).
  They stay out of Gold and are listed in `rpt_data_quality_summary`.
- If either share grows past its threshold, the build fails and Power BI keeps the last verified numbers.

## 7. Estimated value

If SLA refunds were halved (for example by moving German volume from CityHop to NordParcel and adding a
peak-season buffer to the promised date), net contribution would rise by about **€62k a year**. On this business
that is about **3.5× today's net contribution**. The warehouse itself runs on a €0 local stack; in Snowflake a daily run needs a few
minutes of an XSMALL warehouse that suspends itself after 60 seconds.
