-- The card issuers with the most complaints in the window. Stopping at the largest keeps each
-- company's rates steady enough to compare. issuer_id follows a hash of the name, so the order
-- of the ids never reads as a ranking.
with ranked as (
    select company, count(*) as complaints
    from {{ ref('stg_card_complaint') }}
    group by company
    order by complaints desc
    limit {{ var("issuers_kept") }}
)
select row_number() over (order by md5(company)) as issuer_id, company, complaints
from ranked
