-- Silver: customers with PII pseudonymised (salted SHA-256) or removed.
-- Names and street addresses are dropped; e-mail and phone are hashed so
-- Finance and CRM can still match records without seeing the raw values.

with source as (

    select * from {{ source('raw', 'customers') }}

),

latest as (

    select *
    from source
    qualify row_number() over (
        partition by customer_id
        order by cast(_ingested_at as timestamp) desc
    ) = 1

)

select
    customer_id,
    {{ hash_pii('customer_unique_id') }} as customer_person_key,
    {{ hash_pii('customer_email') }} as customer_email_hash,
    {{ hash_pii('customer_phone') }} as customer_phone_hash,
    customer_email like '%_@_%.__%' as has_valid_email,
    customer_zip_code_prefix,
    customer_city,
    upper(customer_country) as customer_country,
    cast({{ parse_ts('customer_created_at') }} as date) as customer_created_date
from latest
