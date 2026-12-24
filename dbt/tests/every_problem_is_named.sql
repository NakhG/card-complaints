-- A category the CFPB adds later must be named before it can be counted.
select distinct c.issue, c.sub_issue
from {{ ref('stg_card_complaint') }} c
join {{ ref('dim_issuer') }} i using (company)
left join {{ ref('dim_problem') }} p using (issue, sub_issue)
where p.problem_id is null and c.response like 'Closed%'
