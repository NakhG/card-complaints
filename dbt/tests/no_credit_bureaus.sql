-- Bureau complaints are about credit reports and would pull every refund rate down.
select * from {{ ref('dim_issuer') }} where regexp_matches(lower(company), 'equifax|transunion|experian')
