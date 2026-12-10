# Power BI semantic model (`.pbip` / TMDL)

The model is saved as a **Power BI Project** (`MarginLeakage.pbip`), so every table, relationship,
measure and security role is a plain-text file under version control instead of a binary `.pbix`.

```
bi/
├── MarginLeakage.pbip                      # open this in Power BI Desktop
├── MarginLeakage.Report/                   # two report pages (Margin Overview, Delivery & Sellers)
└── MarginLeakage.SemanticModel/definition/
    ├── model.tmdl                          # culture de-DE, implicit measures disabled
    ├── expressions.tmdl                    # DataSource switch, folder/Snowflake parameters, GoldTable() loader
    ├── relationships.tmdl                  # star schema: fact -> 5 dimensions (many-to-one)
    ├── tables/*.tmdl                       # Gold tables (Import mode) + _Measures + Waterfall Step
    └── roles/*.tmdl                        # row-level security
```

## Storage mode: Import, refreshed only after dbt tests pass

See [ADR-001](../docs/adr/001-powerbi-import-orchestration.md). The Airflow DAG calls the Power BI REST
refresh endpoint only when `dbt build` (models + tests) succeeds. A failed circuit-breaker test leaves
yesterday's verified numbers on the dashboard.

## Key DAX measures

| Measure | Definition | Why it matters |
|---|---|---|
| `Net_Contribution_Margin_Pct` | `DIVIDE([Net Contribution], [Gross Sales])` | The one number the CFO asks for |
| `Contribution_Margin_Before_Refunds_Pct` | `DIVIDE([Net Contribution] + [Refunds], [Gross Sales])` | What the margin *would* be without refunds |
| `Margin Leakage pp` | before-refund margin minus net margin | Size of the leak in percentage points |
| `Last_Mile_SLA_Breach_Rate` | breached delivered orders / delivered orders | Operations KPI tied to the leak |
| `Carrier Caused Breach Rate` | breaches where the seller shipped on time | Fair carrier scorecard |
| `Late Dispatch Rate` | non-cancelled orders shipped after the seller's handover deadline | Seller tier performance |
| `Waterfall Amount` | `SWITCH` over the disconnected `Waterfall Step` table | Drives the financial waterfall visual |

## Two data sources, one model

| `DataSource` parameter | Reads from | When |
|---|---|---|
| `Local Parquet` (default) | `data/bi/*.parquet`, written by `dbt run-operation export_gold_for_bi` after `dbt build` passed | Laptop / portfolio demo, EUR 0 |
| `Snowflake` | `PROD.PROD.*` in eu-central-1 with `BI_READER_ROLE` | Production |

Every table calls the same M function, `GoldTable("<table>")`, so switching sources is one parameter change.
Everyday example: the same coffee machine with two water tanks - flip the lever, the coffee is identical.

## Opening the report locally

1. Run the pipeline once: `python orchestration/run_pipeline.py` (it ends by writing `data/bi/*.parquet`).
2. Open `MarginLeakage.pbip` in Power BI Desktop.
3. *Transform data -> Edit parameters*: set `LocalParquetFolder` to the full path of your `data/bi` folder.
4. *Refresh*.

## Report pages

**Margin Overview** - "Where does the margin leak?"
- KPI cards: Gross sales, margin before refunds, net contribution margin, SLA refunds, SLA breach rate.
- Waterfall: `Waterfall Step[Step]` x `[Waterfall Amount]` - from marketplace revenue to net contribution.
- Line chart: monthly margin before vs after refunds (`dim_date[month_start_date]`).

**Delivery & Sellers** - "Who causes the late parcels?"
- KPI cards: delivered orders, SLA breach rate, carrier-caused breach rate, late dispatch rate, SLA refund per order.
- Bar charts: breach rate by carrier, late parcels by root cause.
- Column chart + matrix: seller tier *at the order date* (SCD Type 2) x late dispatch, breach rate, margin, review score.

Both pages carry a customer-country slicer, which also respects the row-level security roles below.

![Margin Overview page](../docs/images/powerbi_margin_overview.png)
![Delivery & Sellers page](../docs/images/powerbi_delivery_sellers.png)

The same visuals are pre-rendered as PNGs in [`docs/images/`](../docs/images) for readers without Power BI.

## Row-level security

- `Country Manager DE` – static filter `customer_country = "DE"`.
- `Country Manager Dynamic` – derives the market from the signed-in user principal name.

Test in Desktop with *Modeling → View as → role*.

## GDPR notes

- Hashed customer identifiers are **not imported**. The model only holds city, postcode prefix and country.
- Snowflake masking policies (`infra/snowflake/rbac_masking.sql`) mask the hashes for `BI_READER_ROLE` anyway,
  as a second line of defence.
