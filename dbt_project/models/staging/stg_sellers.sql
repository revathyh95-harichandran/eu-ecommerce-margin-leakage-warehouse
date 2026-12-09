-- Silver: current seller master (latest state per seller). Contact details are
-- business data, but the e-mail/phone are still hashed to keep Gold PII-free.
-- Tier history lives in the snapshot (snapshots/snap_sellers.sql).

with source as (

    select * from {{ source('raw', 'sellers') }}

),

typed as (

    select
        seller_id,
        seller_name,
        {{ hash_pii('seller_email') }} as seller_email_hash,
        {{ hash_pii('seller_phone') }} as seller_phone_hash,
        seller_zip_code_prefix,
        seller_city,
        upper(seller_country) as seller_country,
        fulfillment_tier,
        {{ parse_eu_decimal('commission_rate', 8, 4) }} / 100 as commission_rate,
        cast({{ parse_ts('seller_onboarded_at') }} as date) as seller_onboarded_date,
        {{ parse_ts('seller_updated_at') }} as seller_updated_at
    from source

)

select *
from typed
qualify row_number() over (
    partition by seller_id
    order by seller_updated_at desc
) = 1
