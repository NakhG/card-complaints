"""Open the confirm months (September 2025 to July 2026) once, after the shortlist is named.

1. Methods: train on the explore months, score the confirm months, compare with categories alone.
2. Themes: same direction, same problem and company, p below 0.05 after correction.
3. Fool it: shuffled outcomes should pass nothing; an effect planted on a quiet theme should be found.
Writes CC_DATA_DIR/raw/themes.json.
"""
import json

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, hstack
from scipy.stats import norm
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from themes import DATA, EXPLORE, MIN_SHARE, categories, table, within_cell

# Themes are named before the results are opened, so a name can't be bent to fit the outcome.
names = json.loads((DATA / "names.json").read_text(encoding="utf-8"))  # written after reading the examples in reading.json
short = pd.read_csv(DATA / "shortlist.csv")
if set(names) != {str(f) for f in short.feature}:
    raise SystemExit("name every theme on the shortlist before opening the confirm months")

d = pd.read_parquet(DATA / "complaints.parquet")
d["cell"] = d.problem_id + "|" + d.company
x, act = np.load(DATA / "embeddings.npy").astype(np.float32), np.load(DATA / "features.npy")
y = d.money.to_numpy()
explore = d.month_index.to_numpy() <= EXPLORE
confirm = ~explore
# Four ways to predict money back, each added to the same categories. Word counts are there on purpose:
# if a simple method does as well as a language model, the reader should know.
cats = categories(d, explore)
words = TfidfVectorizer(min_df=20, max_df=0.5, ngram_range=(1, 2), sublinear_tf=True, max_features=60000).fit(d[explore].clean).transform(d.clean)
sets = {"CFPB categories": (cats, 1), "plus word counts": (hstack([cats, words]).tocsr(), 1),
        "plus embeddings": (hstack([cats, csr_matrix(x * 8)]).tocsr(), 0.1), "plus themes": (hstack([cats, csr_matrix(act)]).tocsr(), 1)}
score = {n: LogisticRegression(C=c, max_iter=400, solver="liblinear").fit(m[explore], y[explore]).predict_proba(m[confirm])[:, 1] for n, (m, c) in sets.items()}
yc, rng = y[confirm], np.random.default_rng(0)
# Resample the test complaints 300 times to get a range for each gain, so a lucky split can't pass as an
# improvement.
draws = [rng.integers(len(yc), size=len(yc)) for _ in range(300)]
base = np.array([roc_auc_score(yc[i], score["CFPB categories"][i]) for i in draws])
methods = []
for n, s in score.items():
    gain = np.array([roc_auc_score(yc[i], s[i]) for i in draws]) - base
    methods.append({"name": n, "auc": roc_auc_score(yc, s), "gain": roc_auc_score(yc, s) - roc_auc_score(yc, score["CFPB categories"]), "low": np.percentile(gain, 2.5), "high": np.percentile(gain, 97.5)})
print(pd.DataFrame(methods).round(4).to_string())

# A theme holds only if it points the same way in the unseen year and clears a bar corrected for how
# many were tested.
rows = np.flatnonzero(confirm)
themes = []
for r in short.itertuples():
    on = act[rows, r.feature] > 0
    t = table(act[:, [r.feature]], d, rows)
    if len(t) == 0:
        themes.append({"feature": r.feature, "name": names[str(r.feature)], "explore": r.effect, "confirm": None, "holds": False})
        continue
    t = t.iloc[0]
    themes.append({"feature": r.feature, "name": names[str(r.feature)], "explore": r.effect, "confirm": t.effect, "error": t.error, "share": t.share, "p": t.p,
                   "rate_on": y[rows][on].mean(), "rate_off": y[rows][~on].mean(), "n_on": int(on.sum()), "holds": bool(np.sign(t.effect) == np.sign(r.effect) and t.p < 0.05 / len(short))})
print(pd.DataFrame(themes).round(4).to_string())

# Shuffle outcomes inside each problem and company, then rerun discovery and confirmation.
ex, live = np.flatnonzero(explore), [j for j in range(act.shape[1]) if (act[explore, j] > 0).mean() >= MIN_SHARE]
fake, found, survived = d[["money", "cell"]].copy(), [], []
for run in range(20):
    fake["money"] = d.groupby([d.cell, explore]).money.transform(lambda s: rng.permutation(s.to_numpy()))
    a = table(act[:, live], fake, ex)
    hit = a[a.p < 0.05 / len(a)]
    found.append(len(hit))
    good = 0
    for h in hit.itertuples():
        e, err = within_cell(act[rows, live[h.feature]] > 0, fake.money.to_numpy()[rows], d.cell.to_numpy()[rows])
        good += np.sign(e) == np.sign(h.effect) and 2 * norm.sf(abs(e / err)) < 0.05 / len(hit)
    survived.append(int(good))
print("shuffled: discovered per run", np.mean(found), "survived", np.mean(survived))

# Plant a 10 point effect on themes that had none.
real = table(act[:, live], d, ex)
quiet, caught = real[real.p > 0.2].feature.to_numpy(), 0
for j in quiet:
    on, m = act[ex, live[j]] > 0, y[ex].copy()
    flip = on & (m == 0)
    m[flip] = rng.random(flip.sum()) < 0.10 / (1 - m[on].mean())
    e, err = within_cell(on, m, d.cell.to_numpy()[ex])
    caught += e > 0 and 2 * norm.sf(abs(e / err)) < 0.05 / len(live)
print("planted: caught", caught, "of", len(quiet))

(DATA.parent / "raw" / "themes.json").write_text(json.dumps({"complaints": len(d), "explore": int(explore.sum()), "confirm": int(confirm.sum()), "tested": len(live), "methods": methods, "themes": themes,
    "shuffled_found": float(np.mean(found)), "shuffled_survived": float(np.mean(survived)), "planted": int(len(quiet)), "planted_caught": int(caught)}, indent=1, default=float), encoding="utf-8")
