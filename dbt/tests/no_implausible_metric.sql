select * from {{ ref('complaint_metrics') }} where publishable and any_implausible
