-- Gold: SCD Type 2 seller dimension. One row per seller *version*.
-- Join facts with: purchased_at >= valid_from and purchased_at < valid_to.
-- The first version of each seller is open-ended to the past (Kimball practice):
-- a seller who joined *between* two snapshot runs and changed tier before the
-- next run would otherwise have orders with no matching version.

with snapshot_rows as (

    select * from {{ ref('snap_sellers') }}

),

versioned as (

    select
        *,
        row_number() over (partition by seller_id order by dbt_valid_from) as version_number,
        case
            when row_number() over (partition by seller_id order by dbt_valid_from) = 1
                then cast('1900-01-01' as timestamp)
            else dbt_valid_from
        end as effective_from
    from snapshot_rows

),

current_attributes as (

    select * from {{ ref('stg_sellers') }}

)

select
    history.dbt_scd_id as seller_sk,
    history.seller_id,
    current_attributes.seller_name,
    current_attributes.seller_city,
    current_attributes.seller_country,
    current_attributes.seller_email_hash,
    current_attributes.seller_onboarded_date,
    history.fulfillment_tier,
    cast(history.commission_rate as decimal(8, 4)) as commission_rate,
    history.effective_from as valid_from,
    history.dbt_valid_from as recorded_at,
    coalesce(history.dbt_valid_to, cast('9999-12-31' as timestamp)) as valid_to,
    history.dbt_valid_to is null as is_current,
    history.version_number
from versioned as history
left join current_attributes
    on history.seller_id = current_attributes.seller_id
