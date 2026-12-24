"""Try to fool the alarm scan (dbt/models/marts/fct_jump.sql).

1. Calm: rebuild every company and problem with its real level, growth and month-to-month
   noise but no sudden jumps, and count the alarms the same rule still raises.
2. Planted: multiply one ordinary month and see how often the rule catches it.

The rule is repeated here in numpy so it can run thousands of times. The script first
checks that this copy raises exactly the alarms the SQL model raises.
Writes CC_DATA_DIR/raw/scan_check.json.
"""
import json
import os
import pathlib

import duckdb
import numpy as np

DATA = pathlib.Path(os.environ["CC_DATA_DIR"])
RUNS, PLANTS, SEED = 500, 4000, 20261224
rng = np.random.default_rng(SEED)
db = duckdb.connect(str(DATA / "warehouse.duckdb"), read_only=True)

raw = db.sql("""
    select case when starts_with(c.company, 'DISCOVER') then (select company from dim_issuer where starts_with(company, 'CAPITAL ONE')) else c.company end as company,
        p.problem_id, c.month_index, count(*) as n
    from stg_card_complaint c join dim_issuer i using (company) join dim_problem p using (issue, sub_issue)
    group by all""").fetchall()
cells = sorted({(c, p) for c, p, _, _ in raw})
row = {k: i for i, k in enumerate(cells)}
# Every company and problem as a row, every month as a column. Months with no complaints stay as zeros,
# since a quiet month is information too.
real = np.zeros((len(cells), 36))
for c, p, m, n in raw:
    real[row[c, p], m - 1] = n
names = sorted({p for _, p in cells})
group = np.array([names.index(p) for _, p in cells])
member = np.eye(len(names))[group]  # cell by problem


def expect(x):
    """Expected count, spread and alarm for months 13 to 36, as in the SQL model."""
    others = member @ (member.T @ x) - x
    past = np.lib.stride_tricks.sliding_window_view(x, 12, axis=1)[:, :24]
    usual, swing = past.mean(2), past.var(2, ddof=1)
    others_usual = np.lib.stride_tricks.sliding_window_view(others, 12, axis=1)[:, :24].mean(2)
    now = x[:, 12:]
    expected = np.maximum(usual, .5) * np.maximum(1, others[:, 12:] / np.maximum(others_usual, 1))
    spread = np.maximum(1, swing / np.maximum(usual, .5))
    return expected, spread, (now >= 15) & (now >= 1.8 * expected) & ((now - expected) / np.sqrt(expected * spread) >= 4)


# Prove the numpy copy is the same rule before trusting anything it says about the rule.
mine = {(*cells[i], int(m) + 13) for i, m in zip(*np.nonzero(expect(real)[2]))}
theirs = set(db.sql("select company, problem_id, month_index from fct_jump where flagged").fetchall())
if mine != theirs:
    raise SystemExit(f"the numpy rule and fct_jump disagree: {mine ^ theirs}")

# The calm version: a smooth share of each problem's industry total, plus this cell's own noise.
pad = np.pad(real, ((0, 0), (3, 3)), mode="reflect")
total = member @ (member.T @ real)
smooth_total = np.lib.stride_tricks.sliding_window_view(np.pad(total, ((0, 0), (3, 3)), mode="reflect"), 7, axis=1).mean(2)
level = np.lib.stride_tricks.sliding_window_view(pad, 7, axis=1).mean(2)
calm = level / np.maximum(smooth_total, 1e-9) * total
jumped = np.zeros_like(real, dtype=bool)
jumped[:, 12:] = expect(real)[2]


def noise_of(keep):
    """Each cell's variance over its mean, from the months kept."""
    return np.maximum(1, np.average((real - calm) ** 2 / np.maximum(calm, .5), axis=1, weights=keep) * 7 / 6)[:, None]


# Noise wider than Poisson: complaints arrive in clusters, and plain Poisson noise would make the scan
# look better than it is.
def draw(noise):
    lam = np.where(noise > 1.001, rng.gamma(np.maximum(calm, 1e-9) / np.maximum(noise - 1, 1e-3), np.maximum(noise - 1, 1e-3)), calm)
    return rng.poisson(lam).astype(float)


# Real jumps make a cell look noisier than it is, so count both with and without them.
false = [int(expect(draw(noise_of(np.ones_like(real))))[2].sum()) for _ in range(RUNS)]
false_low = [int(expect(draw(noise_of(~jumped)))[2].sum()) for _ in range(RUNS)]

# Intent: learn what the scan misses, not only what it gets wrong. Method: raise one ordinary month to
# two or three times its expected level in a busy enough cell, and count how often the rule notices.
expected, _, flagged = expect(real)
busy = np.argwhere((expected >= 10) & ~flagged)
caught = {}
for times in (2, 3):
    hit = 0
    for i, m in busy[rng.integers(len(busy), size=PLANTS)]:
        x = real[group == group[i]].copy()
        j = int(np.flatnonzero(np.flatnonzero(group == group[i]) == i)[0])
        x[j, m + 12] = round(expected[i, m] * times)
        o = x.sum(0) - x[j]
        past, now = x[j, m:m + 12], x[j, m + 12]
        e = max(past.mean(), .5) * max(1, o[m + 12] / max(o[m:m + 12].mean(), 1))
        s = max(1, past.var(ddof=1) / max(past.mean(), .5))
        hit += now >= 15 and now >= 1.8 * e and (now - e) / np.sqrt(e * s) >= 4
    caught[times] = hit / PLANTS

out = {"real": len(mine), "runs": RUNS, "false_mean": float(np.mean(false)), "false_mean_without_jumps": float(np.mean(false_low)), "false_p95": float(np.percentile(false, 95)), "false_max": max(false),
       "busy_cells": len(busy), "caught_2x": float(caught[2]), "caught_3x": float(caught[3])}
(DATA / "raw" / "scan_check.json").write_text(json.dumps(out, indent=1))
print(out)
