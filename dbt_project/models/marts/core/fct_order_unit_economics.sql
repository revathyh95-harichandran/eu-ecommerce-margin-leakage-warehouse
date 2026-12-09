{{
    config(
        materialized='incremental',
        unique_key='order_item_sk',
        incremental_strategy='delete+insert',
        on_schema_change='append_new_columns'
    )
}}

-- Gold fact: order unit economics.
-- GRAIN: one row per order item (order_id + order_item_id) - like one line on a
-- café receipt. Order-level costs are allocated by the item's share of value.
--
-- Financial waterfall (all EUR, per item):
--   gross_sales_eur          = price + shipping fee charged to the customer
-- - cancelled_sales_eur      = gross sales of cancelled/unavailable orders
-- - seller_payout_eur        = price - commission (what the seller keeps)
-- - carrier_cost_eur         = last-mile cost paid to the carrier
-- - payment_fee_eur          = payment provider fees
-- - refund_eur               = refunds and goodwill vouchers on fulfilled orders
--                              (sla_refund_eur = the part on late deliveries)
-- = net_contribution_eur

with items as (

    select * from {{ ref('int_order_items_enriched') }}
    {% if is_incremental() %}
        -- Re-process a lookback window so late refunds and reviews are picked up.
        where purchased_at >= (
            select {{ dbt.dateadd('day', -1 * var('incremental_lookback_days'), 'max(purchased_at)') }}
            from {{ this }}
        )
    {% endif %}

),

reviews as (

    select
        order_id,
        avg(review_score) as review_score
    from {{ ref('stg_reviews') }}
    group by order_id

),

measured as (

    select
        items.*,
        reviews.review_score,
        cast(items.delivered_customer_at as date) as delivered_date,
        cast(items.purchased_at as date) as purchase_date,
        greatest(
            coalesce({{ days_between('items.estimated_delivery_date', 'items.delivered_customer_at') }}, 0),
            0
        ) as delivery_delay_days,
        items.shipped_at > items.shipping_limit_at as is_seller_late_dispatch
    from items
    left join reviews
        on items.order_id = reviews.order_id

)

select
    order_item_sk,
    order_id,
    order_item_id,
    customer_id,
    product_id,
    seller_id,
    seller_sk,
    carrier_name,
    purchase_date,
    purchased_at,
    shipped_at,
    delivered_customer_at,
    estimated_delivery_date,
    order_status,
    product_category_name,
    customer_country,
    seller_country,
    is_cross_border,
    is_cancelled,
    fulfillment_tier_at_order,
    commission_rate_at_order,

    -- Delivery performance
    delivery_delay_days,
    delivered_date > estimated_delivery_date as is_sla_breach,
    coalesce(is_seller_late_dispatch, false) as is_seller_late_dispatch,
    case
        when delivered_date is null or delivered_date <= estimated_delivery_date then 'on_time'
        when is_seller_late_dispatch then 'seller_late_dispatch'
        else 'carrier_transit_delay'
    end as breach_cause,
    review_score,

    -- Financial waterfall (EUR)
    cast(price_eur + freight_eur as decimal(14, 2)) as gross_sales_eur,
    cast(price_eur as decimal(14, 2)) as gmv_eur,
    cast(freight_eur as decimal(14, 2)) as shipping_fee_eur,
    cast(case when is_cancelled then price_eur + freight_eur else 0 end as decimal(14, 2)) as cancelled_sales_eur,
    cast(case when is_cancelled then 0 else price_eur * commission_rate_at_order end as decimal(14, 4)) as commission_eur,
    cast(case when is_cancelled then 0 else price_eur * (1 - commission_rate_at_order) end as decimal(14, 4)) as seller_payout_eur,
    cast(case when is_cancelled then 0 else order_carrier_cost_eur * item_share end as decimal(14, 4)) as carrier_cost_eur,
    cast(order_payment_fee_eur * item_share as decimal(14, 4)) as payment_fee_eur,
    cast(case when is_cancelled then 0 else order_refund_eur * item_share end as decimal(14, 4)) as refund_eur,
    cast(
        case
            when not is_cancelled and delivered_date > estimated_delivery_date then order_refund_eur * item_share
            else 0
        end
        as decimal(14, 4)
    ) as sla_refund_eur,
    cast(
        case
            when is_cancelled then -order_payment_fee_eur * item_share
            else
                price_eur * commission_rate_at_order
                + freight_eur
                - order_carrier_cost_eur * item_share
                - order_payment_fee_eur * item_share
                - order_refund_eur * item_share
        end
        as decimal(14, 4)
    ) as net_contribution_eur
from measured
