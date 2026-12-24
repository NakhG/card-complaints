-- The card issuers with the most complaints in the window. issuer_id is ordered by a
-- hash so that nothing published hints at size; company stays in the warehouse.
with ranked as (
    select company, count(*) as complaints
    from {{ ref('stg_card_complaint') }}
    group by company
    order by complaints desc
    limit {{ var("issuers_kept") }}
)
select row_number() over (order by md5(company)) as issuer_id, company, complaints
from ranked
