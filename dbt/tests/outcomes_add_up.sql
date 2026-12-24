-- Money back, another fix and explanation must cover every finished complaint, or the bars wouldn't
-- reach 100.
select * from {{ ref('fct_complaint_outcome') }} where money_back + other_fix + explained <> finished
