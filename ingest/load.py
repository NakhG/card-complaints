"""Download the CFPB complaint file and keep the credit card rows.

    python ingest/load.py              # download if missing, then filter
    python ingest/load.py --refresh    # download again

Writes raw/cards.parquet and raw/snapshot.json under CC_DATA_DIR.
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
KEEP = {"Credit card", "Credit card or prepaid card"}


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    archive, rows_csv, out = RAW / "complaints.csv.zip", RAW / "cards.csv", RAW / "cards.parquet"
    if "--refresh" in sys.argv or not archive.exists():
        urllib.request.urlretrieve(URL, archive)
    total = kept = 0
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
    stored = duckdb.sql(f"select count(*) from '{out.as_posix()}'").fetchall()[0][0]
    if stored != kept:
        raise SystemExit(f"parquet holds {stored} rows, expected {kept}")
    rows_csv.unlink()
    day = datetime.date.fromtimestamp(archive.stat().st_mtime).isoformat()
    (RAW / "snapshot.json").write_text(json.dumps(
        {"source": URL, "downloaded": day, "rows_in_file": total, "card_rows": kept}, indent=1))
    print(f"{total:,} complaints in the file, {kept:,} about cards, downloaded {day}")


if __name__ == "__main__":
    main()
