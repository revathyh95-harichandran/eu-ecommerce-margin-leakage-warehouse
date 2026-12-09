-- GDPR guard: no e-mail addresses may reach the Gold customer or seller dimensions.

select
    'dim_customers' as model_name,
    customer_email_hash as value
from {{ ref('dim_customers') }}
where customer_email_hash like '%@%'

union all

select
    'dim_sellers' as model_name,
    seller_email_hash as value
from {{ ref('dim_sellers') }}
where seller_email_hash like '%@%'
