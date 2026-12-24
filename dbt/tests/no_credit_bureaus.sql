select * from {{ ref('dim_issuer') }} where regexp_matches(lower(company), 'equifax|transunion|experian')
