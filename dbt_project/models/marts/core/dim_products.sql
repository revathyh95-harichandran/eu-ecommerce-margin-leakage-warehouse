-- Gold: product dimension with a simple size band used for carrier cost analysis.

select
    product_id,
    product_category_name,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm,
    case
        when product_weight_g is null then 'unknown'
        when product_weight_g < 1000 then 'small (<1 kg)'
        when product_weight_g < 5000 then 'medium (1-5 kg)'
        else 'bulky (5 kg+)'
    end as parcel_size_band
from {{ ref('stg_products') }}
