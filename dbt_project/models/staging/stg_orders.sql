-- Silver: one row per order (latest known version), timestamps in Europe/Berlin.
-- Duplicates: the source can export the same order_id twice (an old "shipped"
-- version and the final "delivered" version). QUALIFY keeps the newest version.

with source as (

    select * from {{ source('raw', 'orders') }}

),

typed as (

    select
        order_id,
        customer_id,
        lower(order_status) as order_status,
        carrier_name,
        {{ parse_ts('order_purchase_timestamp') }} as purchased_at_utc,
        {{ parse_ts('order_approved_at') }} as approved_at_utc,
        {{ parse_ts('order_delivered_carrier_date') }} as shipped_at_utc,
        {{ parse_ts('order_delivered_customer_date') }} as delivered_customer_at_utc,
        -- The delivery promise is a calendar date shown to the customer, not an instant.
        cast({{ parse_ts('order_estimated_delivery_date') }} as date) as estimated_delivery_date,
        {{ parse_ts('order_updated_at') }} as source_updated_at_utc,
        cast(_ingested_at as timestamp) as ingested_at
    from source

),

deduplicated as (

    select *
    from typed
    qualify row_number() over (
        partition by order_id
        order by source_updated_at_utc desc nulls last, ingested_at desc
    ) = 1

)

select
    order_id,
    customer_id,
    order_status,
    carrier_name,
    purchased_at_utc,
    {{ to_business_tz('purchased_at_utc') }} as purchased_at,
    {{ to_business_tz('approved_at_utc') }} as approved_at,
    {{ to_business_tz('shipped_at_utc') }} as shipped_at,
    {{ to_business_tz('delivered_customer_at_utc') }} as delivered_customer_at,
    estimated_delivery_date,
    ingested_at
from deduplicated
