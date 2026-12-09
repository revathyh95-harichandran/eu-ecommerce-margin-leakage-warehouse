-- Gold report: seller tier performance using the tier *at order time* (SCD2),
-- plus the commission error a report would make by using today's tier.

with fct as (

    select * from {{ ref('fct_order_unit_economics') }}
    where not is_cancelled

),

current_tier as (

    select
        seller_id,
        fulfillment_tier as current_tier,
        commission_rate as current_commission_rate
    from {{ ref('dim_sellers') }}
    where is_current

)

select
    fct.fulfillment_tier_at_order,
    count(distinct fct.seller_id) as active_sellers,
    count(distinct fct.order_id) as orders,
    cast(count(distinct case when fct.is_seller_late_dispatch then fct.order_id end) as double)
    / count(distinct fct.order_id) as late_dispatch_rate,
    cast(count(distinct case when fct.is_sla_breach then fct.order_id end) as double)
    / count(distinct fct.order_id) as sla_breach_rate,
    sum(fct.gmv_eur) as gmv_eur,
    sum(fct.commission_eur) as commission_eur,
    sum(fct.gmv_eur * current_tier.current_commission_rate) as commission_if_current_tier_eur,
    sum(fct.gmv_eur * current_tier.current_commission_rate) - sum(fct.commission_eur) as commission_misstatement_eur,
    sum(fct.sla_refund_eur) as sla_refund_eur,
    sum(fct.net_contribution_eur) as net_contribution_eur,
    sum(fct.net_contribution_eur) / nullif(sum(fct.gross_sales_eur), 0) as net_contribution_margin_pct,
    count(distinct case when fct.fulfillment_tier_at_order <> current_tier.current_tier then fct.order_id end)
        as orders_with_tier_changed_since
from fct
left join current_tier
    on fct.seller_id = current_tier.seller_id
group by fct.fulfillment_tier_at_order
