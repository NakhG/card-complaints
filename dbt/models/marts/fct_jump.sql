-- The alarm scan: every company and problem, every month after the first year. A month is
-- flagged when complaints reach at least 15, at least 1.8 times what that company's last
-- 12 months and the rest of the industry's move would suggest, and well outside its usual
-- month-to-month swing. Discover's move into Capital One's name is not a jump, so Capital
-- One is compared with the two together.
with cell as (
    select case when starts_with(c.company, 'DISCOVER') then (select company from {{ ref('dim_issuer') }} where starts_with(company, 'CAPITAL ONE')) else c.company end as company,
        p.problem_id, c.month_index, count(*) as n
    from {{ ref('stg_card_complaint') }} c
    join {{ ref('dim_issuer') }} i using (company)
    join {{ ref('dim_problem') }} p using (issue, sub_issue)
    group by all
),
-- Fill in months with no complaints. Without them, a problem that appears from nowhere would have no
-- history to stand out from.
grid as (
    select k.company, k.problem_id, m.month_index, coalesce(cell.n, 0) as n
    from (select distinct company, problem_id from cell) k
    cross join (select unnest(range(1, 37)) as month_index) m
    left join cell using (company, problem_id, month_index)
),
near as (
    select *, sum(n) over (partition by problem_id, month_index) - n as others from grid
),
past as (
    select *,
        avg(n) over w as usual, var_samp(n) over w as swing, avg(others) over w as others_usual, count(*) over w as months
    from near
    window w as (partition by company, problem_id order by month_index rows between 12 preceding and 1 preceding)
),
-- Three conditions together: enough complaints to matter, a big enough multiple, and outside the usual
-- swing. A multiple alone would flag 1 complaint becoming 3.
scored as (
    select company, problem_id, month_index, n,
        greatest(usual, 0.5) * greatest(1, others / greatest(others_usual, 1)) as expected,
        greatest(1, swing / greatest(usual, 0.5)) as spread
    from past where months = 12
)
select *, n / expected as times_expected, (n - expected) / sqrt(expected * spread) as distance,
    n >= 15 and n >= 1.8 * expected and (n - expected) / sqrt(expected * spread) >= 4 as flagged
from scored
