"""Count how many published card complaints use formal or legal stock phrases, by month.

    python ingest/wording.py

Downloads the CFPB's complaint text archive once (about 1.1 GB) into raw/narratives/all under CC_DATA_DIR,
then writes raw/wording.csv (counts only, for the page) and raw/card_text.parquet (one row per complaint with its
text, for the themes in text/). Needs warehouse.duckdb, so run build.sh first.

The phrase list was fixed before the results were seen. A match shows a style of writing. It can't show who or
what wrote the complaint: people used these phrases before ChatGPT too, which is why the years before it are kept.
"""
import csv
import io
import os
import pathlib
import urllib.request
import zipfile

import duckdb
import pandas as pd

DATA = pathlib.Path(os.environ["CC_DATA_DIR"])
FOLDER = DATA / "raw" / "narratives" / "all"
FILES = """3_May_2021_through_October_2022 4_November_2022_through_August_2023 5_September_2023_through_March_2024
6_April_2024_through_July_2024 7_August_2024_through_October_2024 8_November_2024_through_December_2024
9_January_2025_through_February_2025 10_March_2025_through_April_2025 11_May_2025_through_June_2025
12_July_2025_through_August_2025 13_September_2025_through_October_2025 14_November_2025_through_December_2025
15_January_2026_through_February_2026 16_March_2026 17_April_2026 18_May_2026 19_June_2026 20_July_2026 21_August_2026""".split()
# Intent: see whether complaints are starting to sound alike, a possible trace of AI help or shared
# templates. Method: a fixed phrase list, because anyone can read it and argue with it. An AI-text
# detector would give a score nobody could check, and would claim to know who wrote the complaint.
FORMAL = (r"i am writing to (?:formally|request|file|dispute|express)|i respectfully request|formally (?:dispute|request)"
          r"|failed to (?:provide|conduct|properly|adequately)|supporting documentation|despite (?:providing|multiple|repeated|my)"
          r"|in good faith|clear evidence|thorough(?:ly)? (?:investigat|review)|resolution (?:requested|sought)|desired resolution"
          r"|summary of|this (?:raises|demonstrates|constitutes|reflects)|furthermore|additionally")
# A temporary credit given during a dispute and then taken back. In a check of 30 matches, about 27 were right.
_CREDIT = r"(?:temporary|provisional|conditional|temporarily|provisionally|conditionally|initial(?:ly)?)[^.]{0,40}(?:credit|refund)"
_BACK = (r"(?:revers|re-?charg|re-?bill|remov|revok|rescind|t(?:ook|aken|ake) (?:it |the \w+ |that )?back"
         r"|charged (?:me |it )?(?:back|again)|put (?:the charge|it) back|reinstat|re-?appl)")
CREDIT_BACK = (rf"{_CREDIT}[^.]{{0,160}}{_BACK}|{_BACK}[^.]{{0,60}}(?:temporary|provisional|conditional) (?:credit|refund)"
               r"|(?:credit|refund)(?:ed)? (?:was|were|had been|has been|and)?[^.]{0,40}(?:then|later|subsequently)[^.]{0,40}(?:revers|re-?charged|re-?billed|removed|taken back)")
LEGAL = r"fair credit billing|\bfcba\b|regulation z\b|15 u\.?s\.?c|12 c\.?f\.?r|truth in lending|§ ?1666|§ ?1026"

FOLDER.mkdir(parents=True, exist_ok=True)
csv.field_size_limit(10**9)
# Read each archive in place and keep card complaints with real text. The column layout shifts between
# archives, so columns are found by name.
rows = []
for name in FILES:
    path = FOLDER / f"{name}.zip"
    if not path.exists():
        part = path.with_suffix(".part")
        urllib.request.urlretrieve(f"https://files.consumerfinance.gov/f/documents/CCDB_Export_{name}.zip", part)
        part.rename(path)
    archive = zipfile.ZipFile(path)
    for member in archive.namelist():
        if not member.lower().endswith(".csv") or "MACOSX" in member:
            continue
        reader = csv.reader(io.TextIOWrapper(archive.open(member), encoding="utf8", errors="replace", newline=""))
        head = [h.strip().lower() for h in next(reader)]
        product, text, cid = head.index("product"), next(i for i, h in enumerate(head) if "narrative" in h), next(i for i, h in enumerate(head) if "complaint id" in h)
        rows += [(r[cid], r[text]) for r in reader if len(r) == len(head) and r[product].startswith("Credit card") and len(r[text]) > 20]

# Flag each complaint, then count by month. Disputes and everything else stay separate, because a change
# that shows up in both isn't about disputes.
told = pd.DataFrame(rows, columns=["complaint_id", "text"]).drop_duplicates("complaint_id")
told["stock"] = told.text.str.contains(FORMAL, case=False) | told.text.str.contains(LEGAL, case=False)
told["legal"] = told.text.str.contains(LEGAL, case=False)
told["credit_back"] = told.text.str.contains(CREDIT_BACK, case=False)
flags = told[["complaint_id", "stock", "legal", "credit_back"]]
db = duckdb.connect()
db.register("flags", flags)
db.sql(f"attach '{(DATA / 'warehouse.duckdb').as_posix()}' as w (read_only)")
db.sql(f"""
copy (
  select strftime(a."Date received"::date, '%Y-%m') as month, coalesce(p.problem_id = 'purchase_dispute', false) as dispute,
         count(*) as complaints, count(f.stock) as with_text, count(*) filter (f.stock) as stock, count(*) filter (f.legal) as legal,
         count(*) filter (f.credit_back) as credit_back
  from '{(DATA / 'raw' / 'cards.parquet').as_posix()}' a
  join w.dim_issuer i on i.company = a."Company"
  left join w.dim_problem p on p.issue = a."Issue" and p.sub_issue is not distinct from a."Sub-issue"
  left join flags f on f.complaint_id = a."Complaint ID"
  where a."Date received"::date between '2021-05-01' and '2026-08-31'
  group by 1, 2 order by 1, 2
) to '{(DATA / 'raw' / 'wording.csv').as_posix()}' (header)""")
# One row per card complaint, with its text where the customer agreed to publish it. text/prepare.py starts from this.
db.register("told", told[["complaint_id", "text"]])
db.sql(f"""
copy (
  select a."Complaint ID" as cid, a."Date received"::date as d, a."Product" as product, a."Company" as company,
         a."Company response to consumer" as response, p.problem_id, i.company is not null as big14, t.text as txt
  from '{(DATA / 'raw' / 'cards.parquet').as_posix()}' a
  left join told t on t.complaint_id = a."Complaint ID"
  left join w.dim_problem p on p.issue = a."Issue" and p.sub_issue is not distinct from a."Sub-issue"
  left join w.dim_issuer i on i.company = a."Company"
  where a."Date received"::date between '2021-05-01' and '2026-08-31'
) to '{(DATA / 'raw' / 'card_text.parquet').as_posix()}'""")
print(f"{len(told):,} complaint texts read, written to raw/wording.csv and raw/card_text.parquet")
