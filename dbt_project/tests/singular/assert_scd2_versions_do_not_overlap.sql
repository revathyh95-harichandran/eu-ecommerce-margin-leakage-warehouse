-- SCD2 integrity: a seller can only be in one tier at any moment.

select
    a.seller_id,
    a.seller_sk,
    b.seller_sk as overlapping_sk
from {{ ref('dim_sellers') }} as a
inner join {{ ref('dim_sellers') }} as b
    on
        a.seller_id = b.seller_id
        and a.seller_sk <> b.seller_sk
        and a.valid_from < b.valid_to
        and b.valid_from < a.valid_to
