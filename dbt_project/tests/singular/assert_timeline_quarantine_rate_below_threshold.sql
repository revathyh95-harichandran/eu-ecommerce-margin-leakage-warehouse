-- CIRCUIT BREAKER: if more than 2% of orders fail the timeline checks, the
-- source system is probably broken. Fail the build instead of publishing
-- numbers nobody should trust (like a fuse cutting the power).

with stats as (

    select
        count(*) as total_orders,
        sum(case when timeline_status <> 'valid' then 1 else 0 end) as invalid_orders
    from {{ ref('int_orders_timeline_checked') }}

)

select *
from stats
where cast(invalid_orders as double) / nullif(total_orders, 0) > {{ var('max_timeline_quarantine_rate') }}
