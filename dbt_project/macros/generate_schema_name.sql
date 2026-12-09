{#-
    Use the layer name ("staging", "prod", "snapshots") as the schema name
    instead of dbt's default "<target_schema>_<custom_schema>".
    Everyday example: every shelf in the library gets one clear label.
-#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema | trim }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
