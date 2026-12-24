-- Each CFPB sub-issue, with a plain name and the kind of work it takes to resolve.
--
-- The lane is a judgment made from the problem alone, in seeds/problem.csv. It never
-- looks at how complaints ended, so a lane's share of refunds is a finding and not a
-- result of how the lanes were drawn.
--   settle       the bank's own charge, payment or offer, on its own records
--   investigate  someone else may be involved, so it takes evidence
--   correct      an account, card or credit report has to be put right
--   explain      a decision the bank made on purpose
--   unsorted     too vague, or needs something else, such as a hardship plan
select problem_id, issue, sub_issue, plain_name, lane
from {{ ref('problem') }}
