-- Silver: product catalogue with numeric dimensions.

with source as (

    select * from {{ source('raw', 'products') }}

)

select
    product_id,
    coalesce(product_category_name, 'unknown') as product_category_name,
    try_cast(product_weight_g as integer) as product_weight_g,
    try_cast(product_length_cm as integer) as product_length_cm,
    try_cast(product_height_cm as integer) as product_height_cm,
    try_cast(product_width_cm as integer) as product_width_cm
from source
qualify row_number() over (
    partition by product_id
    order by cast(_ingested_at as timestamp) desc
) = 1
