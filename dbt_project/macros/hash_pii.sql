{#-
    GDPR pseudonymisation: salted SHA-256 of a normalised value.
    Everyday example: a cloakroom ticket. The ticket number lets you match the
    coat to its owner again, but nobody can read the owner's name from it.
    The salt lives in an env var (DBT_PII_SALT), never in the repository.
-#}
{% macro hash_pii(column_name) -%}
    {{ return(adapter.dispatch('hash_pii')(column_name)) }}
{%- endmacro %}

{% macro default__hash_pii(column_name) -%}
    case
        when {{ column_name }} is null then null
        else sha256(concat('{{ var("pii_salt") }}', lower(trim(cast({{ column_name }} as varchar)))))
    end
{%- endmacro %}

{% macro snowflake__hash_pii(column_name) -%}
    case
        when {{ column_name }} is null then null
        else sha2(concat('{{ var("pii_salt") }}', lower(trim(cast({{ column_name }} as varchar)))), 256)
    end
{%- endmacro %}


{#- Surrogate key: SHA-256 of the business key columns joined with '|' -#}
{% macro surrogate_key(columns) -%}
    {%- set parts = [] -%}
    {%- for col in columns -%}
        {%- do parts.append("coalesce(cast(" ~ col ~ " as varchar), '~')") -%}
    {%- endfor -%}
    {{ return(adapter.dispatch('surrogate_key')(parts)) }}
{%- endmacro %}

{% macro default__surrogate_key(parts) -%}
    md5({{ parts | join(" || '|' || ") }})
{%- endmacro %}

{% macro snowflake__surrogate_key(parts) -%}
    md5({{ parts | join(" || '|' || ") }})
{%- endmacro %}
