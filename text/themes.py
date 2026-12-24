"""Find themes in the explore months only (September 2023 to August 2025).

A sparse autoencoder (the one from HypotheSAEs, ICML 2025) rewrites each complaint's 1,024
numbers as a few switched-on features out of a few hundred. Each feature is then tested for
whether it goes with money back among complaints about the same problem at the same company.

python text/themes.py tune     compare sizes: fit on months 1 to 18, score on 19 to 24
python text/themes.py fit M K  fit the chosen size on all explore months and save the shortlist
Nothing here reads an outcome from the confirm months.
"""
import json
import os
import pathlib
import sys
import time

import numpy as np
import pandas as pd
import torch
from hypothesaes.sae import SparseAutoencoder, load_model
from scipy.sparse import csr_matrix, hstack
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import OneHotEncoder

DATA = pathlib.Path(os.environ["CC_DATA_DIR"]) / "text"
EXPLORE, SHORTLIST, MIN_SHARE = 24, 30, 0.01


# Lock the last year's outcomes at load time. Overwriting them means a mistake further down can't peek.
def load():
    d = pd.read_parquet(DATA / "complaints.parquet")
    d["cell"] = d.problem_id + "|" + d.company
    d.loc[d.month_index > EXPLORE, "money"] = -1  # locked until confirm.py
    return d, np.load(DATA / "embeddings.npy").astype(np.float32)


# Intent: themes a person can read. An embedding predicts but can't be read; a sparse autoencoder allows
# only a few features per complaint, so each one tends to mean one thing. Clustering would force every
# complaint into a single theme.
def fit_sae(x, m, k, seed=0):
    torch.manual_seed(seed)
    hold = np.random.default_rng(seed).random(len(x)) < 0.1
    sae = SparseAutoencoder(1024, m, k)
    past = sae.fit(torch.tensor(x[~hold]), torch.tensor(x[hold]), batch_size=1024, n_epochs=100, show_progress=False)
    return sae, past


# What the CFPB's own categories already say: problem, company and product. Every method has to beat
# this to be worth the trouble.
def categories(d, fit_on):
    cols = ["problem_id", "company", "product", "cell"]
    return OneHotEncoder(handle_unknown="ignore", min_frequency=20).fit(d[fit_on][cols]).transform(d[cols]).tocsr()


def auc(x, y, train, check, c=1.0):
    m = LogisticRegression(C=c, max_iter=400, solver="liblinear").fit(x[train], y[train])
    return roc_auc_score(y[check], m.predict_proba(x[check])[:, 1])


# Intent: does the wording matter beyond the problem and the company? Comparing all complaints at once
# would mostly rediscover that fees get refunded more often than denied applications.
def within_cell(on, y, cell):
    """Difference in money-back rate with the theme on or off, inside each problem and company. Robust error."""
    on, y = on.astype(float), y.astype(float)
    c = pd.factorize(cell)[0]
    size = np.bincount(c)
    a = on - (np.bincount(c, on) / size)[c]
    b = y - (np.bincount(c, y) / size)[c]
    s = (a * a).sum()
    if s == 0:
        return 0.0, np.inf
    effect = (a * b).sum() / s
    return effect, np.sqrt((a * a * (b - effect * a) ** 2).sum()) / s


# Test every feature that is common enough to matter. Rare ones are skipped, since they could pass on
# luck and would describe very few people.
def table(act, d, rows):
    out = []
    for j in range(act.shape[1]):
        on = act[rows, j] > 0
        share = on.mean()
        if share < MIN_SHARE:
            continue
        effect, err = within_cell(on, d.money.to_numpy()[rows], d.cell.to_numpy()[rows])
        out.append((j, share, effect, err, 2 * norm.sf(abs(effect / err))))
    return pd.DataFrame(out, columns=["feature", "share", "effect", "error", "p"])


if __name__ == "__main__":
    d, x = load()
    month, y = d.month_index.to_numpy(), d.money.to_numpy()
    # Choose the size on months 19 to 24, inside the explore period. Choosing it on the final year would
    # use up the only fair test.
    if sys.argv[1] == "tune":
        train, check = month <= 18, (month > 18) & (month <= EXPLORE)
        cats = categories(d, train)
        print("categories", round(auc(cats, y, train, check), 4), flush=True)
        print("categories + embeddings", round(auc(hstack([cats, csr_matrix(x * 8)]).tocsr(), y, train, check, 0.1), 4), flush=True)
        for m, k in ((128, 8), (256, 8), (512, 16)):
            t = time.time()
            sae, past = fit_sae(x[train], m, k)
            act = sae.get_activations(x, show_progress=False)
            print(f"categories + {m} features, {k} on:", round(auc(hstack([cats, csr_matrix(act)]).tocsr(), y, train, check), 4),
                  f"unexplained {min(past['val_loss']):.2f}, never on {np.mean((act[train] > 0).mean(0) == 0):.0%}, {time.time() - t:.0f} s", flush=True)
    else:
        m, k = int(sys.argv[2]), int(sys.argv[3])
        rows = np.flatnonzero(month <= EXPLORE)
        sae, _ = fit_sae(x[rows], m, k)
        sae.save(str(DATA / "sae.pt"))
        act = sae.get_activations(x, show_progress=False).astype(np.float32)
        np.save(DATA / "features.npy", act)
        t = table(act, d, rows)
        t["passes"] = t.p < 0.05 / len(t)
        short = t[t.passes].assign(size=lambda r: r.effect.abs()).sort_values("size", ascending=False).head(SHORTLIST)
        short.drop(columns="size").to_csv(DATA / "shortlist.csv", index=False)
        print(len(t), "themes tested,", int(t.passes.sum()), "pass after correction")
        print(short.round(4).to_string())
        # Reading sheet: strongest examples from the explore months, and random ones where the theme is off.
        rng, sheet = np.random.default_rng(0), {}
        for j in short.feature:
            on = rows[np.argsort(-act[rows, j])[:200]]
            mid = rows[act[rows, j] > 0]
            sheet[int(j)] = {"strong": d.clean.iloc[on[:6]].str.slice(0, 500).tolist(),
                             "ordinary": d.clean.iloc[rng.choice(mid, 5, replace=False)].str.slice(0, 500).tolist(),
                             "problems": d.problem_id.iloc[mid].value_counts(normalize=True).head(3).round(2).to_dict()}
        (DATA / "reading.json").write_text(json.dumps(sheet, indent=1), encoding="utf-8")
