-- One row per complaint about a credit card, inside the window, against a card
-- company. The credit bureaus also receive complaints filed under "Credit card";
-- those are about credit reports and never end in money back, so they come out here.
select
    "Complaint ID"                                      as complaint_id,
    cast("Date received" as date)                       as received_on,
    datediff('month', date '{{ var("window_start") }}', cast("Date received" as date)) // 12 + 1 as year_index,
    datediff('month', date '{{ var("window_start") }}', cast("Date received" as date)) // 3 + 1 as quarter_index,
    datediff('month', date '{{ var("window_start") }}', cast("Date received" as date)) + 1 as month_index,
    "Issue"                                             as issue,
    coalesce(nullif("Sub-issue", ''), '(none)')         as sub_issue,
    "Company"                                           as company,
    case when "Sub-product" ilike 'store%' then 'store' else 'general' end as card_type,
    coalesce("Tags", '') ilike '%older american%'       as older_customer,
    "Company response to consumer"                      as response
from read_parquet('{{ var("data_dir") }}/raw/cards.parquet')
where "Product" = 'Credit card'
  and "Date received" >= '{{ var("window_start") }}'
  and "Date received" < '{{ var("window_end") }}'
  and not regexp_matches(lower("Company"), '^(equifax|transunion|experian)')
