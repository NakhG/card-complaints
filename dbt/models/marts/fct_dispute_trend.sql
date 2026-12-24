-- Money back on unresolved purchase disputes by year, as filed and with the mix of
-- issuers held at the first year's, to see whether the fall is only a change in who
-- the complaints are about.
with y as (
    select issuer_id, year_index, sum(finished) as n, sum(money_back) as m
    from {{ ref('fct_complaint_outcome') }}
    where problem_id = 'purchase_dispute'
    group by all
),
w as (select issuer_id, n / sum(n) over () as weight from y where year_index = 1)
select
    y.year_index,
    sum(y.n)                                as finished,
    sum(y.m) / sum(y.n)                     as rate_as_filed,
    sum(w.weight * y.m / y.n)               as rate_same_issuer_mix,
    count(*) filter (y.m / y.n < f.m / f.n) as issuers_below_first_year
from y
join w using (issuer_id)
join y f on f.issuer_id = y.issuer_id and f.year_index = 1
group by y.year_index
