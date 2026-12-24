"""Download the CFPB complaint file and keep the credit card rows.

    python ingest/load.py              # download if missing, then filter
    python ingest/load.py --refresh    # download again

Writes raw/cards.csv, raw/cards.parquet and raw/snapshot.json under CC_DATA_DIR.
"""
import csv
import datetime
import io
import json
import os
import pathlib
import sys
import urllib.request
import zipfile

import duckdb

URL = "https://files.consumerfinance.gov/ccdb/complaints.csv.zip"
RAW = pathlib.Path(os.environ["CC_DATA_DIR"]) / "raw"
# The CFPB renamed the product during the file's life, so both names are kept here and the models narrow
# it to one. Keeping only the current name would silently cut off the earlier years.
KEEP = {"Credit card", "Credit card or prepaid card"}


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    archive, rows_csv, out = RAW / "complaints.csv.zip", RAW / "cards.csv", RAW / "cards.parquet"
    if "--refresh" in sys.argv or not archive.exists():
        urllib.request.urlretrieve(URL, archive)
    total = kept = 0
    # Stream the zip and keep card rows as they pass. The full file is many times larger than what we
    # need, so it is never unpacked to disk or held in memory. Everything stays text; types are set in
    # the staging model.
    with zipfile.ZipFile(archive) as z:
        name = next(n for n in z.namelist() if n.endswith(".csv"))
        with z.open(name) as f, open(rows_csv, "w", newline="", encoding="utf-8") as o:
            reader, writer = csv.reader(io.TextIOWrapper(f, encoding="utf-8", newline="")), csv.writer(o)
            header = next(reader)
            writer.writerow(header)
            product = header.index("Product")
            for row in reader:
                total += 1
                if row[product] in KEEP:
                    writer.writerow(row)
                    kept += 1
    duckdb.sql(f"copy (select * from read_csv('{rows_csv.as_posix()}', all_varchar=true, header=true)) "
               f"to '{out.as_posix()}'")
    # A quoted line break can make a CSV reader lose rows without an error, so count both sides.
    stored = duckdb.sql(f"select count(*) from '{out.as_posix()}'").fetchall()[0][0]
    if stored != kept:
        raise SystemExit(f"parquet holds {stored} rows, expected {kept}")
    day = datetime.date.fromtimestamp(archive.stat().st_mtime).isoformat()
    (RAW / "snapshot.json").write_text(json.dumps(
        {"source": URL, "downloaded": day, "rows_in_file": total, "card_rows": kept}, indent=1))
    print(f"{total:,} complaints in the file, {kept:,} about cards, downloaded {day}")


if __name__ == "__main__":
    main()
