"""Build site/ from page/ and the metric model.

Every number in the page's text is a {{name}} filled here from complaint_metrics, so
the words and the charts cannot drift apart. The claims the page leans on are asserted
first: if a data refresh makes one untrue, the build stops until the text is rewritten.
"""
import csv
import datetime
import html
import json
import os
import pathlib
import re
import shutil
import statistics
import sys

import duckdb
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "metrics"))
import compile as catalog  # noqa: E402

DATA = pathlib.Path(os.environ["CC_DATA_DIR"])
PAGE, SITE = ROOT / "page", ROOT / "site"
PEER_FLOOR = 200    # complaints an issuer needs before its rate for one problem is shown
SHOWN_FLOOR = 900   # complaints a problem needs to be listed in a lane
LANES = ["settle", "investigate", "correct", "explain"]
CALLS = ["fees", "opened_without_consent", "purchase_dispute", "application_denied", "rewards"]
COMPANY = {  # legal name in the CFPB file: name readers know
    "BANK OF AMERICA, NATIONAL ASSOCIATION": "Bank of America", "CITIBANK, N.A.": "Citi",
    "Bread Financial Holdings, Inc.": "Bread Financial", "GOLDMAN SACHS BANK USA": "Goldman Sachs",
    "TD BANK US HOLDING COMPANY": "TD Bank", "SYNCHRONY FINANCIAL": "Synchrony",
    "AMERICAN EXPRESS COMPANY": "American Express", "CAPITAL ONE FINANCIAL CORPORATION": "Capital One",
    "NAVY FEDERAL CREDIT UNION": "Navy Federal", "WELLS FARGO & COMPANY": "Wells Fargo",
    "JPMORGAN CHASE & CO.": "JPMorgan Chase", "U.S. BANCORP": "U.S. Bank",
    "DISCOVER BANK": "Discover", "BARCLAYS BANK DELAWARE": "Barclays",
}

# CFPB, The Consumer Credit Card Market, December 2025. US figures for 2024 from large issuers.
MARKET = {
    "interest": 160,          # interest charged, $ billion
    "fees": 31.3,             # all fees paid, $ billion
    "purchase_dispute": 9.8,  # charges disputed, $ billion
}
AVERAGE_CREDIT = {"general": 197, "store": 288}  # average credit after a dispute, $
DISPUTED_SHARE = {"general": 0.85, "store": 0.15}  # share of disputed dollars ("more than 85 percent" is general)
CREDITED_SHARE = {"general": 0.66, "store": 0.23}  # share of disputed dollars credited back
CREDITED = 5.9                                     # all dispute credits, $ billion

db = duckdb.connect(str(DATA / "warehouse.duckdb"), read_only=True)


def rows(sql):
    cur = db.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


held = []


# The page's safety catch. A claim is a sentence the page depends on, written as a test. Alternative:
# footnote the date and hope the wording still fits, which is how dashboards go stale.
def claim(true, text):
    if not true:
        raise SystemExit(f"This claim no longer holds, so rewrite the page: {text}")
    held.append(text)
    print(f"  holds: {text}")


def pct(x):
    return round(100 * float(x))


def hundred(r):
    """Whole numbers out of 100 that add to 100 (largest remainder)."""
    parts = [100 * float(r[k]) for k in ("money_back_rate", "other_fix_rate", "explained_rate")]
    out = [int(p) for p in parts]
    for i in sorted(range(3), key=lambda i: out[i] - parts[i])[:100 - sum(out)]:
        out[i] += 1
    return out


# Everything below reads from the one metric table. No rate is defined here, only picked out, compared
# or rounded.
metrics = rows("select m.*, p.plain_name, p.lane as problem_lane from complaint_metrics m left join dim_problem p using (problem_id)")
cut = lambda name: [r for r in metrics if r["cut"] == name]  # noqa: E731

names = {r["issuer_id"]: r["company"] for r in rows("select issuer_id, company from dim_issuer")}
problems = {r["problem_id"]: r for r in cut("problem")}
lead = sorted(problems.values(), key=lambda r: -r["refund_share"])[:5]
five = [r["problem_id"] for r in lead]
total = cut("all")[0]
years = {r["year_index"]: r for r in cut("year")}
dispute = {r["year_index"]: r for r in cut("problem_year") if r["problem_id"] == "purchase_dispute"}
trend = {r["year_index"]: r for r in rows("select * from fct_dispute_trend")}
lanes = {r["lane"]: r for r in cut("lane")}
issuers = sorted({r["issuer_id"] for r in cut("issuer")})

five_by_issuer = {}
for i in issuers:
    own = [r for r in cut("issuer_problem") if r["issuer_id"] == i]
    five_by_issuer[i] = float(sum(r["refund_share"] for r in own if r["problem_id"] in five))

peers = {p: sorted(float(r["money_back_rate"]) for r in cut("issuer_problem")
                   if r["problem_id"] == p and r["complaints"] >= PEER_FLOOR) for p in five}

print("claims")
# Intent: show that the five leading problems are a pattern and not one year or one large bank. Method:
# check the order in each year, and their share at every company.
for y in (1, 2, 3):
    own = sorted((r for r in cut("problem_year") if r["year_index"] == y), key=lambda r: -r["refund_share"])
    claim([r["problem_id"] for r in own[:5]] == five, f"the same five problems lead refunds, in the same order, in year {y}")
claim(min(five_by_issuer.values()) > 0.5, "the five make most of the refunds at every issuer")
claim(trend[3]["issuers_below_first_year"] >= 12, "dispute refunds fell at nearly every issuer")
claim(trend[3]["rate_same_issuer_mix"] < trend[1]["rate_as_filed"] - 0.05, "the fall survives holding the issuer mix fixed")
claim(abs(years[1]["money_back_rate"] - years[3]["money_back_rate"]) < 0.025, "the overall rate moved by less than 2.5 points")
claim(peers["purchase_dispute"][-1] > 4 * peers["purchase_dispute"][0], "the top issuer refunds disputes over four times as often as the bottom")

by_year = {(r["problem_id"], r["year_index"]): float(r["money_back_rate"]) for r in cut("problem_year")}
for p in ("fees", "interest", "payment_process"):
    claim(by_year[p, 3] < by_year[p, 1] - 0.03, f"{p} refunds also became less common")


def ranks(xs):
    return [sorted(xs).index(x) for x in xs]


# Is a low dispute refund rate about disputes, or about the company? Rank companies on disputes and on
# everything else, then compare the two orders. A high match suggests company policy or labeling, which
# is why the page doesn't call it a quality score.
own_rate, rest_rate = [], []
for i in issuers:
    mine = [r for r in cut("issuer_problem") if r["issuer_id"] == i]
    d = next(r for r in mine if r["problem_id"] == "purchase_dispute")
    rest = [r for r in mine if r is not d]
    own_rate.append(d["money_back_rate"])
    rest_rate.append(sum(r["money_back_rate"] * r["complaints"] for r in rest) / sum(r["complaints"] for r in rest))
a, b, n = ranks(own_rate), ranks(rest_rate), len(issuers)
same_order = 1 - 6 * sum((x - y) ** 2 for x, y in zip(a, b)) / (n * (n * n - 1))
claim(same_order > 0.7, f"issuers that refund disputes more often refund other problems more often ({same_order:.2f})")
refunded = {y: float(dispute[y]["money_back_rate"]) * float(dispute[y]["complaints"]) for y in (1, 3)}
claim(refunded[3] > refunded[1], "more disputes were refunded in number, even as the share fell")

ends = sorted((r for r in cut("issuer_problem") if r["problem_id"] == "purchase_dispute"), key=lambda r: r["money_back_rate"])
claim((COMPANY[names[ends[-1]["issuer_id"]]], COMPANY[names[ends[0]["issuer_id"]]]) == ("Bank of America", "Barclays"), "Bank of America and Barclays are the two ends on disputes")
snap = json.loads((DATA / "raw" / "snapshot.json").read_text())
day = datetime.date.fromisoformat(snap["downloaded"])
model, ds = catalog.load(ROOT / "metrics" / "complaint_outcomes.ossie.yaml")
# Every number the text can use, already rounded. Rounding in one place keeps a sentence and its chart
# from disagreeing by a point.
N = {
    "complaints": f"{round(total['complaints'], -3):,}",
    "issuers": len(issuers),
    "five_refunds": pct(sum(r["refund_share"] for r in lead)),
    "fees_rate": pct(problems["fees"]["money_back_rate"]), "dispute_refunds": pct(problems["purchase_dispute"]["refund_share"]),
    "five_volume": pct(sum(r["volume_share"] for r in lead)),
    "issuer_low": pct(min(five_by_issuer.values())),
    "issuer_high": pct(max(five_by_issuer.values())),
    **{f"{k}_{s}": pct(lanes[k][f"{v}_share"]) for k in LANES for s, v in (("refunds", "refund"), ("volume", "volume"))},
    **{f"{k}_y{y}": pct(by_year[p, y]) for k, p in (("fees", "fees"), ("interest", "interest"), ("payment", "payment_process")) for y in (1, 3)},
    "refunded_growth": pct(refunded[3] / refunded[1] - 1),
    "dispute_growth": pct(dispute[3]["complaints"] / dispute[1]["complaints"] - 1),
    "dispute_y1": pct(dispute[1]["money_back_rate"]), "dispute_y3": pct(dispute[3]["money_back_rate"]),
    "all_y1": pct(years[1]["money_back_rate"]), "all_y3": pct(years[3]["money_back_rate"]),
    "dispute_mix_y3": pct(trend[3]["rate_same_issuer_mix"]),
    "dispute_fell": trend[3]["issuers_below_first_year"],
    "dispute_vol_y1": f"{round(dispute[1]['complaints'], -2):,}", "dispute_vol_y3": f"{round(dispute[3]['complaints'], -2):,}",
    "dispute_share_y1": pct(dispute[1]["volume_share"]), "dispute_share_y3": pct(dispute[3]["volume_share"]),
    "peer_low": pct(peers["purchase_dispute"][0]), "peer_high": pct(peers["purchase_dispute"][-1]),
    "peer_floor": PEER_FLOOR, "shown_floor": SHOWN_FLOOR,
    "downloaded": f"{day:%B} {day.day}, {day.year}", "rows_in_file": f"{snap['rows_in_file'] / 1e6:.0f} million",
}
listed = [r for r in problems.values() if r["complaints"] >= SHOWN_FLOOR and r["problem_lane"] in LANES]
N["listed_share"] = pct(sum(r["volume_share"] for r in listed))

# A plain control chart: limits from the first 12 months, a flag after two months in a row outside.
month_name = lambda i: f"{datetime.date(2023 + (i + 7) // 12, (i + 7) % 12 + 1, 1):%B %Y}"  # noqa: E731
disputes_by_month = sorted((r for r in cut("problem_month") if r["problem_id"] == "purchase_dispute"), key=lambda r: r["month_index"])


# Limits come from the average month-to-month change, a standard control chart, which works on a series
# that drifts. A plain average with two standard deviations would let the trend widen its own limits.
# Two months in a row trades a month of speed for fewer false alarms.
def monitor(xs, base=12):
    moves = [abs(b - a) for a, b in zip(xs[:base], xs[1:base])]
    mid, reach = statistics.mean(xs[:base]), 2.66 * statistics.mean(moves)
    lo, hi = mid - reach, mid + reach
    flag = next((i + 1 for i in range(base + 1, len(xs)) if all(x > hi for x in xs[i - 1:i + 1]) or all(x < lo for x in xs[i - 1:i + 1])), None)
    return lo, hi, flag


counts = [int(r["complaints"]) for r in disputes_by_month]
v_lo, v_hi, v_flag = monitor(counts)
r_flag = monitor([float(r["money_back_rate"]) for r in disputes_by_month])[2]
jump = max(range(12, 36), key=lambda i: counts[i] - counts[i - 1]) + 1
claim(month_name(v_flag) == "May 2025" and month_name(r_flag) == "December 2025" and month_name(jump) == "December 2025", "volume flags in May 2025, the refund rate in December 2025, the month of the biggest jump")
all_months = {r["month_index"]: r["complaints"] for r in cut("month")}
claim(all(all_months[i] > max(all_months[i - 1], all_months[i + 1]) for i in (5, 17, 29)), "January is above December and February in all three years")
# The company picks the outcome label, so check whether a change in labeling could pass for a change in
# treatment.
shift = rows("select * from fct_label_shift")[0]
claim(shift["other_fix_before"] - shift["other_fix_after"] > 0.15 and abs(shift["money_back_before"] - shift["money_back_after"]) < 0.05, "one company's label shifted while its refunds held")


def fred(name, year):
    """Average of a Federal Reserve series over one September to August year."""
    with open(DATA / "raw" / f"fred_{name}.csv", encoding="utf-8") as f:
        got = [float(v) for d, v in list(csv.reader(f))[1:] if v and f"{2022 + year}-09" <= d[:7] <= f"{2023 + year}-08"]
    return statistics.mean(got)


loans = fred("CCLACBM027SBOG", 3) / fred("CCLACBM027SBOG", 1) - 1
late = fred("DRCCLACBS", 1), fred("DRCCLACBS", 3)
claim(0 < loans < 0.15 and late[1] < late[0], "card balances grew far less than disputes, and late payments fell")
N.update({
    "month_flag": month_name(v_flag), "rate_flag": month_name(r_flag), "jump": month_name(jump), "flag_lead": {7: "seven"}[jump - v_flag],
    "loans_growth": pct(loans), "late_y1": f"{late[0]:.1f}", "late_y3": f"{late[1]:.1f}",
    "shift_month": f"{shift['month']:%B %Y}", "shift_before": pct(shift["other_fix_before"]), "shift_after": pct(shift["other_fix_after"]),
    "shift_money_before": pct(shift["money_back_before"]), "shift_money_after": pct(shift["money_back_after"]),
    "opened_rate": pct(problems["opened_without_consent"]["money_back_rate"]),
})
claim(N["investigate_refunds"] in (49, 50, 51), "problems that need evidence are half of refunds")
# How complaints are written: counts of formal or legal stock phrases in the published text (ingest/wording.py).
with open(DATA / "raw" / "wording.csv", encoding="utf-8") as f:
    wording = [{**r, "dispute": r["dispute"] == "true", **{k: int(r[k]) for k in ("complaints", "with_text", "stock", "legal", "credit_back")}} for r in csv.DictReader(f)]


def styled(dispute, first, last, kind="stock"):
    """(share, estimated complaints written this way, all complaints). Each month counts by its complaints, not its published texts."""
    got = [r for r in wording if r["dispute"] == dispute and first <= r["month"] <= last and r["with_text"]]
    total = sum(r["complaints"] for r in got)
    est = sum(r["complaints"] * r[kind] / r["with_text"] for r in got)
    return est / total, est, total


# August 2026 has no published text yet, so years here run September to July.
YEARS = [("2021-09", "2022-07"), ("2023-09", "2024-07"), ("2025-09", "2026-07")]
w_disp, w_other = [styled(True, *y) for y in YEARS], [styled(False, *y) for y in YEARS]
w_legal, w_legal_other = [styled(True, *y, "legal")[0] for y in YEARS], [styled(False, *y, "legal")[0] for y in YEARS]
flat = [styled(True, *y)[0] for y in (("2021-05", "2021-12"), ("2022-01", "2022-06"), ("2022-07", "2022-11"))]
claim(max(flat) - min(flat) < 0.03, "stock phrases were flat in the year and a half before ChatGPT")
claim(w_disp[2][0] > 3 * w_disp[0][0] and w_other[2][0] > 2.5 * w_other[0][0], "stock phrases at least tripled in disputes and rose over 2.5 times elsewhere")
claim(w_legal[2] > 5 * w_legal[1] and w_legal_other[2] < 2 * w_legal_other[1], "legal citations jumped in disputes and not elsewhere")
plain = [(t - e) for _, e, t in (w_disp[1], w_disp[2])]
claim(1.1 < plain[1] / plain[0] < 1.5, "disputes without stock phrases grew far less than the total")
quarter_months = [[f"{2023 + (8 + 3 * q + k) // 12}-{(8 + 3 * q + k) % 12 + 1:02d}" for k in range(3)] for q in range(12)]
stock_q = [{d: round(100 * styled(d, m[0], m[2])[0], 1) for d in (True, False)} for m in quarter_months]
N.update({
    "stock_before": pct(w_disp[0][0]), "stock_y1": pct(w_disp[1][0]), "stock_y3": pct(w_disp[2][0]),
    "stock_other_before": pct(w_other[0][0]), "stock_other_y3": pct(w_other[2][0]),
    "legal_y1": pct(w_legal[1]), "legal_y3": pct(w_legal[2]), "legal_other_y3": pct(w_legal_other[2]),
    "plain_growth": pct(plain[1] / plain[0] - 1), "growth_11": pct(w_disp[2][2] / w_disp[1][2] - 1), "other_growth_11": pct(w_other[2][2] / w_other[1][2] - 1),
})
back = [styled(True, *y, "credit_back")[0] for y in YEARS]
claim(back[2] > 2 * back[1], "mentions of a temporary credit taken back more than doubled in two years")
N.update({"back_y1": pct(back[1]), "back_y3": pct(back[2])})

# Disputes against the size of each company's card business.
size = {}
for g, y, r in db.sql("select size_group, year_index, disputes_per_bn from fct_dispute_by_size").fetchall():
    size.setdefault(g, {})[y] = r
by_size = sorted(size, key=lambda g: size[g][3])
growth = {g: size[g][3] / size[g][1] - 1 for g in size}
claim(by_size[0] == "JPMorgan Chase" and by_size[-1] == "Goldman Sachs", "for its size, JPMorgan Chase draws the fewest dispute complaints and Goldman Sachs the most")
claim(size["Goldman Sachs"][3] > 2.5 * size[by_size[-2]][3], "Goldman Sachs is far above the next company")
claim(growth["JPMorgan Chase"] < 0.25 and min(v for g, v in growth.items() if g != "JPMorgan Chase") > 0.65, "every other company's rate rose by at least two thirds, Chase's by under a quarter")
N.update({
    "size_low": f"{size['JPMorgan Chase'][3]:.0f}", "size_high": f"{size['Goldman Sachs'][3]:.0f}", "size_groups": len(size),
    "chase_growth": pct(growth["JPMorgan Chase"]), "others_growth": pct(min(v for g, v in growth.items() if g != "JPMorgan Chase")),
})

# The alarm scan. The page explains a few alarms from the complaints behind them, so the build stops if
# any of those alarms is no longer raised.
scan = db.sql("select count(*), count(*) filter (flagged) from fct_jump").fetchall()[0]
alarm = {(c.split()[0], p, m): (n, e) for c, p, m, n, e in db.sql("select company, problem_id, month_index, n, expected from fct_jump where flagged").fetchall()}
SHOWN = [("AMERICAN", "card_declined", 17), ("NAVY", "fees", 17), ("AMERICAN", "closed_by_company", 21), ("CITIBANK,", "closed_by_company", 26), ("CITIBANK,", "closed_by_company", 27)]
claim(all(k in alarm for k in SHOWN), "the alarms described on the page are still raised")
fooled = json.loads((DATA / "raw" / "scan_check.json").read_text())  # checks/fool_the_scan.py
claim(fooled["real"] == scan[1] and 6 < fooled["false_mean_without_jumps"] <= fooled["false_mean"] < 7.5, "the scan raises about 7 alarms on data with nothing to find")
claim(fooled["caught_3x"] > 0.9 and fooled["caught_2x"] < 0.5, "the scan catches planted jumps at three times normal and misses most at twice normal")
N.update({"calm_alarms": round(fooled["false_mean"]), "calm_width": round(62 * round(fooled["false_mean"]) / scan[1]), "calm_runs": fooled["runs"],
          "caught_3x": pct(fooled["caught_3x"]), "caught_2x": pct(fooled["caught_2x"])})
N.update({"checks": f"{round(scan[0], -2):,}", "alarms": scan[1]})
for name, k in zip(("a_decl", "a_navy", "a_amex", "a_citi1", "a_citi2"), SHOWN):
    N[name], N[name + "_e"] = alarm[k][0], round(alarm[k][1])

# Dollars against complaints, both for calendar 2024 (months 5 to 16 of the window).
in_2024 = {p: sum(int(r["complaints"]) for r in cut("problem_month") if r["problem_id"] == p and 5 <= r["month_index"] <= 16) for p in MARKET}
by_dollars = sorted(MARKET, key=lambda p: -MARKET[p])
claim(by_dollars == sorted(in_2024, key=in_2024.get), "the more dollars a problem covers, the fewer complaints it draws")
claim(5.5 < in_2024["purchase_dispute"] / in_2024["interest"] < 6.5, "disputes draw about six times the complaints of interest")
# The report gives no count of credits, so it is dollars credited over average credit, by card type.
# Built up from parts because the report gives no count. The parts are checked against the report's own
# total before the estimate is used.
credited = {k: MARKET["purchase_dispute"] * DISPUTED_SHARE[k] * CREDITED_SHARE[k] for k in AVERAGE_CREDIT}
claim(abs(sum(credited.values()) - CREDITED) < 0.15, "the report's parts add up to its total of dispute credits")
credit_count = sum(credited[k] * 1e9 / AVERAGE_CREDIT[k] for k in credited)
per_complaint = credit_count / in_2024["purchase_dispute"]
claim(2750 < per_complaint < 3500, f"banks gave about 3,000 dispute credits for each dispute complaint ({per_complaint:,.0f})")
unrecognized = sum(int(r["complaints"]) for r in cut("problem_month") if r["problem_id"] == "unrecognized_charge" and 5 <= r["month_index"] <= 16)
N["credits_wide"] = f"{round(credit_count / (in_2024['purchase_dispute'] + unrecognized), -2):,.0f}"
N["credits_m"] = round(credit_count / 1e6)
N["disputes_2024"] = f"{round(in_2024['purchase_dispute'], -2):,}"
per_billion = {p: in_2024[p] / MARKET[p] for p in MARKET}
credits = {r["card_type"]: float(r["money_back_rate"]) * float(r["complaints"]) for r in cut("card_type_problem") if r["problem_id"] == "purchase_dispute"}
refund_dollars = sum(credits[k] * AVERAGE_CREDIT[k] for k in AVERAGE_CREDIT) / 1e6
claim(2 < refund_dollars < 2.5, "refunds in these dispute complaints come to $2 to $2.5 million at average size, so under $25 million at ten times")
N.update({
    "per_dispute": int(round(per_billion["purchase_dispute"], -1)), "per_interest": round(per_billion["interest"]),
    "refunded_disputes": f"{round(sum(credits.values()), -2):,.0f}", "refund_dollars": f"{refund_dollars:.1f}",
})
# What grew, year one to year three. Credit report problems are many small categories, so they are one group here.
# Intent: disputes are the headline, so check what they might be hiding. Method: growth for every
# sizable problem, then whether one company explains it.
kinds = {}
for r in cut("issuer_problem_year"):
    k = kinds.setdefault("report" if r["problem_id"].startswith("report_") else r["problem_id"], {1: 0, 2: 0, 3: 0, "by": {}})
    k[r["year_index"]] += int(r["complaints"])
    k["by"].setdefault(r["issuer_id"], {1: 0, 2: 0, 3: 0})[r["year_index"]] += int(r["complaints"])
rise = {k: v[3] / v[1] - 1 for k, v in kinds.items()}
big = sorted((k for k, v in kinds.items() if v[3] >= 2000 and k != "other_problem"), key=lambda k: -rise[k])
report_ends = [float(sum(r[c] * r["complaints"] for r in cut("problem_year") if r["problem_id"].startswith("report_") and r["year_index"] == 3)) / kinds["report"][3] for c in ("money_back_rate", "other_fix_rate")]
report_up = sum(v[3] > v[1] for v in kinds["report"]["by"].values())
rewards_up = sum(v[3] > v[1] for v in kinds["rewards"]["by"].values())
top_share = max(v[3] - v[1] for v in kinds["rewards"]["by"].values()) / (kinds["rewards"][3] - kinds["rewards"][1])
claim(big[0] == "rewards" and rise["rewards"] > rise["purchase_dispute"], f"rewards grew fastest of the large kinds, ahead of disputes {[(k, pct(rise[k])) for k in big]}")
claim(rewards_up >= 11 and top_share < 0.35, f"rewards complaints rose at {rewards_up} companies, with no one company making up a third of the rise")
claim(0.95 < rise["report"] < 1.25 and report_up >= 12, "credit report complaints about doubled, at nearly every company")
claim(report_ends[0] < 0.05, f"credit report problems rarely end in money back {report_ends}")
claim(rise["application_denied"] < -0.35, "complaints about denied applications fell")
others = {y: sum(v[y] for k, v in kinds.items() if k != "purchase_dispute") for y in (1, 3)}
N.update({"rewards_up": rewards_up, "rewards_money": pct(by_year["rewards", 3]),
          "report_money": pct(report_ends[0]), "report_fix": pct(report_ends[1]), "denied_fall": -pct(rise["application_denied"]),
          "others_rise": pct(others[3] / others[1] - 1), "others_share": pct(others[3] / sum(v[3] for v in kinds.values())), "rewards_rise": pct(rise["rewards"])})

# Themes in the complaint text (text/confirm.py). Only themes that held up and whose names fit when two AI readers checked them.
found = json.loads((DATA / "raw" / "themes.json").read_text(encoding="utf-8"))
THEMES = {346: "A fee was charged", 118: "Waiving a fee or interest", 42: "Late fee or late payment", 335: "A paper check", 388: "A card benefit",
          125: "Settling a debt", 89: "Interest rates or charges"}
theme = {t["feature"]: t for t in found["themes"]}
method = {m["name"]: m for m in found["methods"]}
points = {k: pct(theme[k]["confirm"]) for k in THEMES}
themes_held = sum(t["holds"] for t in found["themes"])
claim(all(theme[k]["holds"] for k in THEMES), "every theme shown held up on the third year")
claim(max(points, key=points.get) == 346 and points[125] < 0, "a fee has the largest rise among the themes shown, and settling a debt goes with fewer refunds")
claim(method["plus themes"]["low"] > 0.01, "themes improve on the CFPB categories by more than the bar set beforehand")
claim(abs(method["plus word counts"]["auc"] - method["plus embeddings"]["auc"]) < 0.01 and method["plus word counts"]["auc"] >= method["plus themes"]["auc"], "word counts do as well as the language model")
claim(found["shuffled_survived"] == 0 and found["planted_caught"] / found["planted"] > 0.9, "shuffled outcomes pass nothing and planted effects are found")
N.update({"texts": f"{found['complaints']:,}", "themes_short": len(theme), "themes_held": themes_held, "shuffled": "none",
          "planted": found["planted"], "planted_caught": found["planted_caught"], "theme_fee": points[346], "theme_settle": -points[125],
          "themes_shown": {7: "seven"}[len(THEMES)]})

# Who usually pays for a refund, by type of problem. Anything not listed is unclear.
# A judgment, stated openly: who normally bears the cost for each type of problem. The file doesn't say
# who paid, so anything uncertain goes to unclear.
PAYS = {
    "merchant": ["purchase_dispute", "overcharged"],
    "bank": ["fees", "interest", "rewards", "promo_not_received", "rate_increase", "balance_transfer", "cash_advance", "add_ons", "convenience_check"],
    "either": ["unrecognized_charge"],
}
purse = {k: pct(sum(problems[p]["refund_share"] for p in v)) for k, v in PAYS.items()}
purse["unclear"] = 100 - sum(purse.values())
claim(purse["merchant"] > purse["bank"] > purse["unclear"] > purse["either"], f"more refunds usually come from the merchant than from the bank {purse}")
N.update({f"purse_{k}": v for k, v in purse.items()})
page = {
    "themes": [{"name": THEMES[k], "points": points[k], "n": theme[k]["n_on"]} for k in sorted(THEMES, key=lambda k: -theme[k]["confirm"])],
    "methods": [{"name": label, "right": pct(method[k]["auc"])} for k, label in (("CFPB categories", "Problem and company only"), ("plus word counts", "Plus word counts"), ("plus embeddings", "Plus language model"), ("plus themes", "Plus themes"))],
    "grew": [{"name": "Credit report errors" if k == "report" else problems[k]["plain_name"], "rise": pct(rise[k]), "n": kinds[k][3], "focus": k in ("rewards", "report")} for k in big],
    "size": [{"name": g, "rate": round(size[g][3]), "change": round(size[g][3] - size[g][1])} for g in by_size],
    "stakes": [{"name": {"interest": "Interest charged", "fees": "Fees paid", "purchase_dispute": "Purchases disputed"}[p],
                "billions": MARKET[p], "complaints": round(in_2024[p], -2)} for p in by_dollars],
    "calls": [{"id": c, "name": problems[c]["plain_name"], "of100": hundred(problems[c])} for c in CALLS],
    "five": [{"name": r["plain_name"], "refunds": pct(r["refund_share"]), "volume": pct(r["volume_share"])} for r in lead],
    "five_by_issuer": sorted(pct(v) for v in five_by_issuer.values()),
    "lanes": {lane: {"refunds": pct(lanes[lane]["refund_share"]), "volume": pct(lanes[lane]["volume_share"]),
                     "problems": [{"name": r["plain_name"], "n": int(r["complaints"]), "of100": hundred(r)}
                                  for r in sorted(listed, key=lambda r: -r["complaints"]) if r["problem_lane"] == lane]}
              for lane in LANES},
    "quarters": [{"q": q["quarter_index"], "stock": stock_q[q["quarter_index"] - 1][True], "stock_other": stock_q[q["quarter_index"] - 1][False], "all": round(100 * float(q["money_back_rate"]), 1),
                  "dispute": round(100 * float(d["money_back_rate"]), 1), "disputes": int(d["complaints"])}
                 for q, d in zip(sorted(cut("quarter"), key=lambda r: r["quarter_index"]),
                                 sorted((r for r in cut("problem_quarter") if r["problem_id"] == "purchase_dispute"), key=lambda r: r["quarter_index"]))],
    "monitor": {"counts": counts, "lo": round(v_lo), "hi": round(v_hi), "flag": v_flag, "jump": jump},
    "trend_years": [N["dispute_y1"], N["dispute_y3"]],
    "peers": [{"name": COMPANY[names[r["issuer_id"]]], "rate": pct(r["money_back_rate"]), "n": int(r["complaints"])}
              for r in sorted((r for r in cut("issuer_problem") if r["problem_id"] == "purchase_dispute"), key=lambda r: -r["money_back_rate"])],
}
table = "".join(
    "<tr><th scope=\"row\">{}</th><td>{}</td><td><code>{}</code></td><td>{}</td></tr>".format(
        html.escape(catalog.ext(m)["label"]), html.escape(m["description"]), html.escape(m["expression"]["sql"]), html.escape(catalog.ext(m)["caveat"]))
    for m in ds["metrics"])

N["claims"] = len(held)

# The chart catalog: titles for the page, and the whole analysis as one small file.
charts = yaml.safe_load((ROOT / "metrics" / "charts.yaml").read_text(encoding="utf-8"))
fill = lambda s: re.sub(r"\{\{(\w+)\}\}", lambda m: str(N[m[1]]), s)  # noqa: E731
measures = {m["name"]: m["description"] for m in ds["metrics"]}

# Lineage. dbt's own manifest gives the links between tables, and the SQL names the raw files, so none of it is typed by hand.
manifest = json.loads((ROOT / "dbt" / "target" / "manifest.json").read_text(encoding="utf-8"))["nodes"]
tables = {n["name"]: n for n in manifest.values() if n["resource_type"] in ("model", "seed")}


# Lineage is read from dbt's own record. A diagram drawn by hand would be out of date after the next
# change.
def parents(name):
    n = tables[name]
    if n["resource_type"] == "seed":
        return [n["original_file_path"].replace("\\", "/")]
    return sorted(manifest[p]["name"] for p in n["depends_on"]["nodes"]) + sorted(set(re.findall(r"raw/[\w.]+", n["raw_code"])))


def path_of(name, seen=None):
    """Every table and file behind a table, each with what it is built from."""
    seen = {} if seen is None else seen
    if name in tables and name not in seen:
        seen[name] = parents(name)
        for p in seen[name]:
            path_of(p, seen)
    return seen


# Tie each chart to its measures and every table behind them. A chart that names a missing measure stops
# the build.
model_of = catalog.ext(model)["dbt_model"]
for c in charts:
    behind = {}
    for m in c["measures"]:
        if m.startswith("source: "):
            continue
        path_of(model_of if m in measures else m.partition(".")[0], behind)
    c["built_from"] = behind
    for m in c["measures"]:
        if m.startswith("source: ") or m in measures:
            continue
        table_name, _, column = m.partition(".")
        db.sql(f"select {column} from {table_name} limit 0")  # fails if the model or column is gone
    c["takeaway"] = fill(c["takeaway"])
    c["data"] = page[c["data"]] if isinstance(c["data"], str) else {k: N[k] for k in c["data"]}
    N[f"chart_{c['id']}"] = html.escape(c["title"], quote=False)
used = re.findall(r"<figcaption>\{\{chart_(\w+)\}\}</figcaption>", (PAGE / "index.html").read_text(encoding="utf-8"))
figures = (PAGE / "index.html").read_text(encoding="utf-8").count("<figure")
if sorted(used) != sorted(c["id"] for c in charts) or figures != len(charts):
    raise SystemExit("metrics/charts.yaml and the figures on the page don't match")
# The same links backwards: what a changed file, table or measure touches.
used_by = {}
for c in charts:
    for node in {*c["measures"], *c["built_from"], *(p for ps in c["built_from"].values() for p in ps)}:
        used_by.setdefault(node, []).append(c["id"])
claim(set(used_by["raw/cards.parquet"]) == {c["id"] for c in charts if c["built_from"]} and "size" in used_by["raw/fdic_cards.csv"], "every chart built from tables traces back to a downloaded file")
N["claims"] = len(held)
N["rate_charts"] = {2: "two", 3: "three", 4: "four"}[len(used_by["money_back_rate"])]
# The analysis as data: a colleague or an AI agent can ask what a chart means, or what a change would
# touch, without opening the raw files.
book = json.dumps({"about": "Every chart on the page: question, takeaway, measures, filters, caveat and plotted numbers.",
                   "window": "Complaints received September 2023 to August 2026, 14 card companies", "downloaded": N["downloaded"],
                   "measures": measures, "used_by": dict(sorted(used_by.items())), "claims_tested": held, "charts": charts}, ensure_ascii=False, separators=(",", ":"))
N["charts_kb"] = round(len(book.encode()) / 1000)
N["raw_mb"] = round((DATA / "raw" / "cards.csv").stat().st_size / 1e6)
chart_table = "".join(
    "<tr><th scope=\"row\">{}</th><td>{}</td><td>{}</td><td>{}</td></tr>".format(
        html.escape(c["question"]), html.escape(c["takeaway"]), "<br>".join(f"<code>{html.escape(m.removeprefix('source: '))}</code>" for m in c["measures"]), html.escape(c["caveat"]))
    for c in charts)
text = (PAGE / "index.html").read_text(encoding="utf-8")
# Fail on a missing number here, so a reader never sees an empty placeholder.
unknown = set(re.findall(r"\{\{(\w+)\}\}", text)) - set(N) - {"catalog", "data", "chart_table"}
if unknown:
    raise SystemExit(f"page/index.html asks for unknown numbers: {sorted(unknown)}")
for k, v in N.items():
    text = text.replace("{{" + k + "}}", str(v))
text = text.replace("{{catalog}}", table).replace("{{chart_table}}", chart_table).replace("{{data}}", json.dumps(page, separators=(",", ":")).replace("<", "\\u003c"))
SITE.mkdir(exist_ok=True)
(SITE / "charts.json").write_text(book, encoding="utf-8", newline="\n")
(SITE / "index.html").write_text(text, encoding="utf-8", newline="\n")
for f in ("styles.css", "app.js"):
    shutil.copy(PAGE / f, SITE / f)
print(json.dumps(N, indent=1))
print("wrote", SITE)
