-- Multi-stage timeline circuit breaker.
-- An order must move forward in time: purchased <= approved <= shipped <= delivered.
-- Rows that travel back in time are flagged here, kept out of Gold, and counted
-- by tests/singular/assert_timeline_quarantine_rate_below_threshold.sql.
-- Everyday example: a parcel tracking page that says "delivered" before
-- "handed to courier" is a broken fuse - we cut that row off before it spreads.

with orders as (

    select * from {{ ref('stg_orders') }}

),

checks as (

    select
        *,
        purchased_at is null as is_missing_purchase_time,
        approved_at < purchased_at as is_approved_before_purchase,
        shipped_at < purchased_at as is_shipped_before_purchase,
        delivered_customer_at < shipped_at as is_delivered_before_shipped,
        delivered_customer_at < purchased_at as is_delivered_before_purchase
    from orders

)

select
    *,
    case
        when is_missing_purchase_time then 'missing_purchase_time'
        when is_shipped_before_purchase then 'shipped_before_purchase'
        when is_delivered_before_shipped then 'delivered_before_shipped'
        when is_delivered_before_purchase then 'delivered_before_purchase'
        when is_approved_before_purchase then 'approved_before_purchase'
        else 'valid'
    end as timeline_status
from checks
