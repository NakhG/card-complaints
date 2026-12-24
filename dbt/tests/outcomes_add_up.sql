select * from {{ ref('fct_complaint_outcome') }} where money_back + other_fix + explained <> finished
