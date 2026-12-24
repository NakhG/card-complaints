-- Each metric names its believable range. A published value outside it is more likely a broken join
-- than news.
select * from {{ ref('complaint_metrics') }} where publishable and any_implausible
