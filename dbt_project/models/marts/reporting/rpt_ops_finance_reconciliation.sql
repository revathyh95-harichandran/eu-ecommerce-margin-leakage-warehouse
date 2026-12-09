-- Gold report: why Operations and Finance report different numbers.
-- Operations' dashboard joins raw orders to raw items (every exported version,
-- UTC months). Finance counts cash by order in Berlin months, net of refunds.
-- This bridge explains the gap step by step, so both teams can agree on one number.

with raw_orders as (

    select
        order_id,
        {{ parse_ts('order_purchase_timestamp') }} as purchased_at_utc
    from {{ source('raw', 'orders') }}

),

raw_items as (

    select
        order_id,
        {{ parse_eu_decimal('price') }} as price_eur
    from {{ source('raw', 'order_items') }}

),

ops_naive as (

    -- The classic fan-out: one order exported twice doubles its items.
    select
        cast({{ dbt.date_trunc('month', 'raw_orders.purchased_at_utc') }} as date) as month_start_date,
        sum(raw_items.price_eur) as ops_reported_gmv_eur
    from raw_orders
    inner join raw_items
        on raw_orders.order_id = raw_items.order_id
    group by 1

),

clean_items as (

    select
        orders.order_id,
        cast({{ dbt.date_trunc('month', 'orders.purchased_at_utc') }} as date) as utc_month,
        cast({{ dbt.date_trunc('month', 'orders.purchased_at') }} as date) as berlin_month,
        items.price_eur,
        items.freight_eur
    from {{ ref('stg_orders') }} as orders
    inner join {{ ref('stg_order_items') }} as items
        on orders.order_id = items.order_id

),

clean_utc as (

    select
        utc_month as month_start_date,
        sum(price_eur) as clean_gmv_utc_eur
    from clean_items
    group by 1

),

clean_berlin as (

    select
        berlin_month as month_start_date,
        sum(price_eur) as clean_gmv_eur,
        sum(freight_eur) as shipping_fee_eur
    from clean_items
    group by 1

),

order_months as (

    select
        order_id,
        cast({{ dbt.date_trunc('month', 'purchased_at') }} as date) as month_start_date
    from {{ ref('stg_orders') }}

),

finance as (

    select
        order_months.month_start_date,
        sum(payments.voucher_eur) as voucher_eur,
        sum(payments.refund_eur) as refund_eur,
        sum(payments.cash_charged_eur - payments.refund_eur) as finance_net_cash_eur
    from {{ ref('int_order_payments') }} as payments
    inner join order_months
        on payments.order_id = order_months.order_id
    group by 1

),

bridge as (

    select
        clean_berlin.month_start_date,
        coalesce(ops_naive.ops_reported_gmv_eur, 0) as ops_reported_gmv_eur,
        coalesce(ops_naive.ops_reported_gmv_eur, 0) - coalesce(clean_utc.clean_gmv_utc_eur, 0) as duplicate_fanout_eur,
        coalesce(clean_utc.clean_gmv_utc_eur, 0) - clean_berlin.clean_gmv_eur as timezone_cutoff_eur,
        clean_berlin.clean_gmv_eur,
        clean_berlin.shipping_fee_eur,
        coalesce(finance.voucher_eur, 0) as voucher_eur,
        coalesce(finance.refund_eur, 0) as refund_eur,
        clean_berlin.clean_gmv_eur
        + clean_berlin.shipping_fee_eur
        - coalesce(finance.voucher_eur, 0)
        - coalesce(finance.refund_eur, 0) as expected_finance_cash_eur,
        coalesce(finance.finance_net_cash_eur, 0) as finance_net_cash_eur
    from clean_berlin
    left join clean_utc
        on clean_berlin.month_start_date = clean_utc.month_start_date
    left join ops_naive
        on clean_berlin.month_start_date = ops_naive.month_start_date
    left join finance
        on clean_berlin.month_start_date = finance.month_start_date

)

select
    *,
    finance_net_cash_eur - expected_finance_cash_eur as unexplained_eur,
    ops_reported_gmv_eur - finance_net_cash_eur as ops_vs_finance_gap_eur
from bridge
