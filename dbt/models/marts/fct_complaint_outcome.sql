-- Counts of finished complaints. Every column after the keys adds up, so any rate can
-- be rebuilt at any cut. expected_money_back is what the count would be if each
-- complaint ended in money back as often as its problem does across all the issuers.
with finished as (
    select c.year_index, c.quarter_index, c.month_index, p.problem_id, p.lane, i.issuer_id, c.card_type, c.older_customer,
        (c.response = 'Closed with monetary relief')::int       as money,
        (c.response = 'Closed with non-monetary relief')::int   as other_fix,
        (c.response = 'Closed with explanation')::int           as explained
    from {{ ref('stg_card_complaint') }} c
    join {{ ref('dim_issuer') }} i using (company)
    join {{ ref('dim_problem') }} p using (issue, sub_issue)
    where c.response like 'Closed%'
),
problem_rate as (
    select problem_id, avg(money) as rate from finished group by problem_id
)
select
    year_index, quarter_index, month_index, problem_id, lane, issuer_id, card_type, older_customer,
    count(*)        as finished,
    sum(money)      as money_back,
    sum(other_fix)  as other_fix,
    sum(explained)  as explained,
    sum(rate)       as expected_money_back
from finished
join problem_rate using (problem_id)
group by all
