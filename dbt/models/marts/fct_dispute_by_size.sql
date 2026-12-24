-- Purchase disputes against the size of each company's card business: complaints per
-- $1 billion of card balances, by year. Balances average the four quarter ends in the
-- year. Discover's bank merged into Capital One's in 2025, so the two count as one.
-- Navy Federal is a credit union and files elsewhere, so it is left out.
with bank as (
    select b.size_group, 1 + (year(q) * 12 + month(q) - (2023 * 12 + 9)) // 12 as year_index, q, sum(loans) as loans
    from (
        select CERT as cert, strptime(REPDTE::varchar, '%Y%m%d')::date as q, LNCRCD / 1e6 as loans
        from read_csv('{{ env_var("CC_DATA_DIR") }}/raw/fdic_cards.csv')
    ) f
    join {{ ref('issuer_bank') }} b using (cert)
    where q < date '2026-09-01'
    group by all
),
-- Balances stand in for size because account counts aren't public. A bank with many small accounts
-- could look better or worse on a per-account basis.
balance as (
    select size_group, year_index, avg(loans) as balance_bn, count(*) as quarters from bank group by all
),
dispute as (
    select g.size_group, c.year_index, count(*) as disputes
    from {{ ref('stg_card_complaint') }} c
    join {{ ref('dim_issuer') }} i using (company)
    join {{ ref('dim_problem') }} p using (issue, sub_issue)
    join (select distinct company_starts, size_group from {{ ref('issuer_bank') }}) g on starts_with(c.company, g.company_starts)
    where p.problem_id = 'purchase_dispute' and c.response like 'Closed%'
    group by all
)
select size_group, year_index, disputes, balance_bn, quarters, disputes / balance_bn as disputes_per_bn
from dispute join balance using (size_group, year_index)
