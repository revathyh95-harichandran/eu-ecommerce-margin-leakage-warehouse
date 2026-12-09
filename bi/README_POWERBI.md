# Power BI semantic model (`.pbip` / TMDL)

The model is saved as a **Power BI Project** (`MarginLeakage.pbip`), so every table, relationship,
measure and security role is a plain-text file under version control instead of a binary `.pbix`.

```
bi/
├── MarginLeakage.pbip                      # open this in Power BI Desktop
├── MarginLeakage.Report/                   # report shell (one "Margin Overview" page)
└── MarginLeakage.SemanticModel/definition/
    ├── model.tmdl                          # culture de-DE, implicit measures disabled
    ├── expressions.tmdl                    # parameters: SnowflakeServer, SnowflakeWarehouse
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
| `Late Dispatch Rate` | orders shipped after the seller's handover deadline | Seller tier performance |
| `Waterfall Amount` | `SWITCH` over the disconnected `Waterfall Step` table | Drives the financial waterfall visual |

## Building the report page (offline, about 20 minutes)

1. Open `MarginLeakage.pbip`, set the two parameters (Transform data → Edit parameters) and sign in with a
   key-pair or OAuth user that holds `BI_READER_ROLE`.
2. **Waterfall visual:** Category = `Waterfall Step[Step]` (sorted by `Sort Order`), Y = `[Waterfall Amount]`.
3. **KPI cards:** `Net_Contribution_Margin_Pct`, `Last_Mile_SLA_Breach_Rate`, `SLA Refunds`, `Gross Sales`.
4. **Line chart:** `dim_date[month_start_date]` × `Net_Contribution_Margin_Pct` and
   `Contribution_Margin_Before_Refunds_Pct`.
5. **Bar chart:** `dim_carriers[carrier_name]` × `Last_Mile_SLA_Breach_Rate`.
6. **Matrix:** `fct_order_unit_economics[fulfillment_tier_at_order]` × `Late Dispatch Rate`, `Net_Contribution_Margin_Pct`.

The same visuals are pre-rendered as PNGs in [`docs/images/`](../docs/images) for readers without Power BI.

## Row-level security

- `Country Manager DE` – static filter `customer_country = "DE"`.
- `Country Manager Dynamic` – derives the market from the signed-in user principal name.

Test in Desktop with *Modeling → View as → role*.

## GDPR notes

- Hashed customer identifiers are **not imported**. The model only holds city, postcode prefix and country.
- Snowflake masking policies (`infra/snowflake/rbac_masking.sql`) mask the hashes for `BI_READER_ROLE` anyway,
  as a second line of defence.
