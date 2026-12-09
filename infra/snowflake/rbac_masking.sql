-- ---------------------------------------------------------------------------
-- Column masking for PROD (run once as SECURITYADMIN after terraform apply).
-- Hashed identifiers are already pseudonymous, but BI users still do not need
-- them: BI_READER_ROLE sees '***MASKED***', TRANSFORM_ROLE sees the hash.
-- ---------------------------------------------------------------------------

use role securityadmin;

create schema if not exists prod.governance;

create masking policy if not exists prod.governance.mask_pseudonymous_id
    as (val string) returns string ->
    case
        when current_role() in ('TRANSFORM_ROLE', 'SYSADMIN') then val
        else '***MASKED***'
    end;

alter table prod.prod.dim_customers modify column customer_email_hash
    set masking policy prod.governance.mask_pseudonymous_id;
alter table prod.prod.dim_customers modify column customer_person_key
    set masking policy prod.governance.mask_pseudonymous_id;
alter table prod.prod.dim_sellers modify column seller_email_hash
    set masking policy prod.governance.mask_pseudonymous_id;

-- Row access: a country manager only sees orders shipped to their market.
create table if not exists prod.governance.bi_country_access (
    role_name string,
    customer_country string
);

create row access policy if not exists prod.governance.rap_customer_country
    as (customer_country string) returns boolean ->
    current_role() in ('TRANSFORM_ROLE', 'SYSADMIN', 'BI_READER_ROLE')
    or exists (
        select 1
        from prod.governance.bi_country_access as access
        where access.role_name = current_role()
          and access.customer_country = customer_country
    );

alter table prod.prod.fct_order_unit_economics
    add row access policy prod.governance.rap_customer_country on (customer_country);
