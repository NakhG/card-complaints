-- Joins must not lose or repeat a complaint: the fact table adds up to the source file.
with source as (
    select count(*) as n, count(*) filter ("Company response to consumer" = 'Closed with monetary relief') as m
    from read_parquet('{{ var("data_dir") }}/raw/cards.parquet')
    where "Product" = 'Credit card'
      and "Date received" >= '{{ var("window_start") }}' and "Date received" < '{{ var("window_end") }}'
      and "Company response to consumer" like 'Closed%'
      and "Company" in (select company from {{ ref('dim_issuer') }})
),
fact as (select sum(finished) as n, sum(money_back) as m from {{ ref('fct_complaint_outcome') }})
select * from source, fact where source.n <> fact.n or source.m <> fact.m
