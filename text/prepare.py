"""Pick the complaints to model: final outcome, published text, one copy of each template.

Reads CC_DATA_DIR/raw/card_text.parquet and the warehouse. Writes CC_DATA_DIR/text/complaints.parquet.
Near copies are found with 5-word shingles and MinHash (128 hashes, 32 bands of 4) and
confirmed at 0.7 estimated overlap. The earliest copy is kept, with a count of the copies.
"""
import os
import pathlib
import re
import zlib

import duckdb
import numpy as np
import pandas as pd

DATA = pathlib.Path(os.environ["CC_DATA_DIR"])
OUT = DATA / "text"
OUT.mkdir(exist_ok=True)

db = duckdb.connect(str(DATA / "warehouse.duckdb"), read_only=True)
d = db.sql(f"""
    select t.cid, t.d, t.problem_id, t.company, t.product, t.txt,
        (t.response = 'Closed with monetary relief')::int as money,
        (year(t.d) - 2023) * 12 + month(t.d) - 8 as month_index
    from read_parquet('{(DATA / "raw" / "card_text.parquet").as_posix()}') t
    where t.big14 and t.problem_id is not null and t.txt is not null
      and t.response like 'Closed%' and t.d >= '2023-09-01' and t.d < '2026-08-01'
    order by t.d, t.cid""").df()
print("with text", len(d), "money back", round(d.money.mean(), 3))

# Remove the CFPB's XXXX redactions and exact dollar amounts, so complaints group by what happened and
# not by how they were redacted or how much was involved.
clean = d.txt.str.replace(r"[X]{2,}[/X\d]*", " ", regex=True).str.replace(r"\{?\$[\d,. ]+\}?", " $ ", regex=True)
d["clean"] = clean.str.replace(r"\s+", " ", regex=True).str.strip()
d["words"] = d.clean.str.split().str.len()
d = d[d.words >= 15].reset_index(drop=True)

rng = np.random.default_rng(1)
P = (1 << 31) - 1
a, b = rng.integers(1, P, 128, dtype=np.uint64), rng.integers(0, P, 128, dtype=np.uint64)


# Intent: one popular template should count once, or a form letter would look like a theme. Method:
# MinHash, which compares short fingerprints. Comparing every pair of texts directly would take billions
# of comparisons.
def sketch(text):
    w = re.findall(r"[a-z']+", text.lower())
    grams = {zlib.crc32(" ".join(w[i:i + 5]).encode()) for i in range(max(1, len(w) - 4))}
    h = np.fromiter(grams, dtype=np.uint64)[:, None] % P
    return ((h * a + b) % P).min(0)


sig = np.stack([sketch(t) for t in d.clean])
parent = np.arange(len(d))


def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


# Only complaints that share a band are compared, and only those at 0.7 overlap are joined. A looser
# cutoff would merge people who simply describe the same problem.
for band in range(32):
    first = {}
    for i, key in enumerate(map(bytes, sig[:, band * 4:band * 4 + 4])):
        j = first.setdefault(key, i)
        if j != i and find(i) != find(j) and (sig[i] == sig[j]).mean() >= 0.7:
            parent[max(find(i), find(j))] = min(find(i), find(j))
d["template"] = [find(i) for i in range(len(d))]
d["copies"] = d.groupby("template").cid.transform("size")
kept = d.drop_duplicates("template").reset_index(drop=True)
print("at least 15 words", len(d), "after removing copies", len(kept), "largest template", d.copies.max())
print(kept.assign(part=np.where(kept.month_index <= 24, "explore", "confirm")).groupby("part").money.agg(["size"]))
print("words, middle and 95th percentile", kept.words.quantile([.5, .95]).tolist())
kept.drop(columns=["txt"]).to_parquet(OUT / "complaints.parquet")
