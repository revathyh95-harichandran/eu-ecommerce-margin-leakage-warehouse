-- Gold: customer dimension. Contains no direct identifiers - only salted hashes,
-- postcode prefix, city and country (GDPR Art. 25 "privacy by design").

select
    customer_id,
    customer_person_key,
    customer_email_hash,
    has_valid_email,
    customer_zip_code_prefix,
    customer_city,
    customer_country,
    customer_created_date
from {{ ref('stg_customers') }}
