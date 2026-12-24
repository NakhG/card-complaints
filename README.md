# Credit Card Complaints: What Gets Fixed

Which credit card problems end in money back once a customer complains to the government, what has changed, and what is worth monitoring? One page, built from the public complaints the Consumer Financial Protection Bureau (CFPB) publishes.

**Live page:** https://nakhg.github.io/card-complaints/

Built by [George Nakhleh](https://nakhg.github.io/), using an AI agent (Claude) to run the analysis. My career has been primarily in healthcare. Nearly all of the methods apply in other industries, and this project uses them on credit cards.

## How it works

| Step | Where |
| --- | --- |
| Download the CFPB file and keep credit card complaints | `ingest/load.py` |
| Download balances and late payments from the Federal Reserve, and each bank's card balances from the FDIC | `ingest/context.py` |
| Run the alarm scan on data with no real jumps, then with planted ones | `checks/fool_the_scan.py` |
| Describe every chart once: question, takeaway, measures, filters, caveat | `metrics/charts.yaml`, published as `site/charts.json` |
| Count formal and legal stock phrases in the published complaint text | `ingest/wording.py` |
| Find themes in the complaint text on two years, then test them once on the third | `text/` |
| Clean, name and group the problems, with tests | `dbt/` |
| Define each measure once, in the Apache Ossie format, and compile it to SQL | `metrics/` |
| Check that every headline claim still holds, then fill the page | `export/export_site.py` |
| The page itself, plain HTML, CSS and JavaScript | `page/` |

Numbers in the page's text are placeholders filled from the metric table, so the words and charts can't disagree. If new data makes a headline claim untrue, the build stops.

## Run it

```bash
export CC_DATA_DIR=/path/to/data        # keep this outside the repo
python -m venv $CC_DATA_DIR/.venv       # then install requirements.txt into it
python ingest/load.py                   # once: about 400 MB
python ingest/context.py                # once: Federal Reserve and FDIC figures
./build.sh                              # writes site/ (stops at the page the first time, until the next step has run)
python ingest/wording.py                # once: about 1.1 GB of complaint text, then run ./build.sh again
```

The page also needs the themes, a slower step with its own environment (PyTorch, sentence-transformers, scikit-learn, hypothesaes) and about an hour on a small graphics card:

```bash
python text/prepare.py && python text/embed.py
python text/themes.py tune && python text/themes.py fit 512 16
# read text/reading.json in the data folder and name every theme in text/names.json, then:
python text/confirm.py                  # opens the third year, writes raw/themes.json
```

The theme numbers in `export/export_site.py` come from my run. A new fit can number them differently.

## Read with care

- Themes in the text are patterns, not causes, and their names are approximate.
- Money back does not prove the company was wrong. The company picks which outcome to report.
- The file has no refund amounts and no resolution dates.
- People who complain to a regulator are not typical customers.
- The company chart is not a quality score. A low rate can mean a company refunds people before they complain.

Covers complaints received September 2023 to August 2026, downloaded once. `metrics/NOTICE.md` credits the Ossie schema.
