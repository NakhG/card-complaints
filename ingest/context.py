"""Download the outside figures that put complaint counts in context: two Federal Reserve series and card balances by bank.

    python ingest/context.py

Writes raw/fred_<series>.csv and raw/fdic_cards.csv under CC_DATA_DIR. No key is needed.
"""
import csv
import os
import pathlib
import urllib.parse
import urllib.request

RAW = pathlib.Path(os.environ["CC_DATA_DIR"]) / "raw"
SERIES = {
    "CCLACBM027SBOG": "Credit card loans at US commercial banks, billions of dollars, monthly",
    "DRCCLACBS": "Share of credit card loans past due at US commercial banks, percent, quarterly",
}

# Intent: test the dull explanation first. If balances or late payments had grown as fast as disputes,
# the rise would only be more borrowing. Method: two national series, enough to rule that out but not to
# explain any one company.
for name, meaning in SERIES.items():
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={name}&cosd=2023-07-01"
    text = urllib.request.urlopen(url, timeout=30).read().decode()
    if not text.startswith("observation_date"):
        raise SystemExit(f"{name}: unexpected reply from FRED")
    (RAW / f"fred_{name}.csv").write_text(text, encoding="utf-8")
    print(f"{name}: {text.count(chr(10)) - 1} rows. {meaning}")

# Credit card loans at each issuer's bank, every quarter, from the reports banks file with the FDIC. Thousands of dollars.
with open(pathlib.Path(__file__).parent.parent / "dbt" / "seeds" / "issuer_bank.csv", encoding="utf-8") as f:
    certs = [r["cert"] for r in csv.DictReader(f)]
query = urllib.parse.urlencode({
    "filters": "(" + " OR ".join(f"CERT:{c}" for c in certs) + ") AND REPDTE:[20230930 TO 20260630]",
    "fields": "CERT,NAME,REPDTE,LNCRCD", "limit": 1000, "format": "csv",
})
text = urllib.request.urlopen(f"https://api.fdic.gov/banks/financials?{query}", timeout=60).read().decode()
if not text.startswith('"CERT"'):
    raise SystemExit("unexpected reply from the FDIC")
(RAW / "fdic_cards.csv").write_text(text, encoding="utf-8")
print(f"FDIC card balances: {text.strip().count(chr(10))} rows for {len(certs)} banks")
