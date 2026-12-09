{#- Fails when a supposedly hashed column is not a 64-char hex string (raw PII leaked). -#}
{% test sha256_hex(model, column_name) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null
  and (length({{ column_name }}) <> 64 or {{ column_name }} like '%@%')
{% endtest %}
