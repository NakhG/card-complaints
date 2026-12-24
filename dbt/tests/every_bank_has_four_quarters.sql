-- A missing quarter would shrink a company's balances and inflate its rate.
select * from {{ ref('fct_dispute_by_size') }} where quarters <> 4
union all
select size_group, null, null, null, count(*), null from {{ ref('fct_dispute_by_size') }} group by 1 having count(*) <> 3
