-- The sharpest step in how one company labels purchase disputes: the three months
-- before a month against the three from it. A company that starts closing the same
-- cases as "explanation" would look worse overnight with no change for customers.
with m as (
    select i.issuer_id, date_trunc('month', c.received_on) as month, count(*) as n,
        sum((c.response = 'Closed with non-monetary relief')::int) as other_fix,
        sum((c.response = 'Closed with monetary relief')::int)     as money_back
    from {{ ref('stg_card_complaint') }} c
    join {{ ref('dim_issuer') }} i using (company)
    join {{ ref('dim_problem') }} p using (issue, sub_issue)
    where p.problem_id = 'purchase_dispute' and c.response like 'Closed%'
    group by all
),
w as (
    select issuer_id, month, min(n) over around as fewest, count(*) over around as months,
        sum(other_fix) over prior / sum(n) over prior   as other_fix_before,
        sum(other_fix) over since / sum(n) over since   as other_fix_after,
        sum(money_back) over prior / sum(n) over prior  as money_back_before,
        sum(money_back) over since / sum(n) over since  as money_back_after
    from m
    window
        prior as (partition by issuer_id order by month rows between 3 preceding and 1 preceding),
        since as (partition by issuer_id order by month rows between current row and 2 following),
        around as (partition by issuer_id order by month rows between 3 preceding and 2 following)
)
select * from w
where months = 6 and fewest >= 100
order by abs(other_fix_after - other_fix_before) desc
limit 1
