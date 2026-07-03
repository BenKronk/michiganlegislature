# Michigan Legislature — Legislatively Directed Spending Items scraper

Downloads every PDF linked from the Michigan House's
[Legislatively Directed Spending Items](https://www.house.mi.gov/LegislativelyDirectedSpendingItems)
page and extracts each one's text/tables into structured JSON and CSV.

## Why this exists

`house.mi.gov` cannot be reached from network-restricted sandboxes (it returns
403 to some automated clients, and some sandboxed environments block the
domain at the network-policy level entirely). This script is meant to be run
from a machine/network that has normal access to the public internet.

## Setup

```bash
pip install -r requirements.txt
```

## Usage

```bash
# Scrape the default/current listing page
python scripts/scrape_spending_pdfs.py --output-dir output

# Scrape specific years (the site supports a ?Year=YYYY query param)
python scripts/scrape_spending_pdfs.py --years 2024 2025 2026 --output-dir output

# Just list the discovered PDF links without downloading anything
python scripts/scrape_spending_pdfs.py --skip-download
```

Output layout:

```
output/
  pdfs/            downloaded PDF files
  text/            extracted raw text per PDF
  extracted.json   full structured data per document (metadata + text + tables + parsed fields)
  extracted.csv    flattened summary for spreadsheet use
```

Each entry includes: source link text/context, item ID (if present), the
download URL, path to the local PDF/text file, the full extracted text, any
extracted tables, and a best-effort set of parsed fields (representative,
district, recipient, project name, amount requested, category, fiscal year,
description).

## A note on the field-parsing regexes

`FIELD_PATTERNS` in `scripts/scrape_spending_pdfs.py` was written from the
Michigan House's typical appropriations-request form labels, but it hasn't
been validated against a live document text extract from this environment
(the site was unreachable when this script was built). After your first real
run, check `output/extracted.json` — if fields come back `null` for text that
clearly contains the data, open one `output/text/*.txt` file, see the actual
label wording/layout, and adjust the regexes accordingly.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests cover link discovery/parsing (using a static HTML fixture) and the
field-extraction regexes; they don't hit the network.
