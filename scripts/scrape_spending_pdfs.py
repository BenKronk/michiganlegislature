#!/usr/bin/env python3
"""
Scrape Legislatively Directed Spending Item PDFs from the Michigan House
website (house.mi.gov) and extract their content.

Discovers every PDF link on the listing page, downloads each PDF, extracts
its text (and any tables), and writes a combined JSON/CSV summary.

Usage:
    python scripts/scrape_spending_pdfs.py --years 2024 2025 2026 --output-dir output

Must be run from a network that can actually reach house.mi.gov (the site
returns 403 to some automated/sandboxed clients) - it will not work from a
network-restricted environment.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

BASE_PAGE = "https://www.house.mi.gov/LegislativelyDirectedSpendingItems"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

PDF_LINK_RE = re.compile(r"(handler=DownloadDocument|handler=Download|\.pdf(\?|$))", re.IGNORECASE)

# Best-effort label patterns for the fields typically found on Michigan
# legislative appropriations-request forms. The exact wording/layout could
# not be verified without network access to a real PDF, so adjust/extend
# these once you've inspected actual extracted text.
FIELD_PATTERNS = {
    "representative": r"(?:Representative|Sponsor|Member)\s*[:\-]\s*(.+)",
    "district": r"District\s*[:\-]\s*(\d+)",
    "recipient": r"(?:Recipient|Local Unit of Government|Grantee)\s*[:\-]\s*(.+)",
    "project_name": r"(?:Project (?:Name|Title)|Program Name)\s*[:\-]\s*(.+)",
    "amount_requested": r"Amount(?:\s+Requested)?\s*[:\-]\s*\$?([\d,]+(?:\.\d{2})?)",
    "category": r"Category\s*[:\-]\s*(.+)",
    "fiscal_year": r"Fiscal Year\s*[:\-]\s*(\S+)",
    "description": r"(?:Description|Justification|Purpose)\s*[:\-]\s*(.+)",
}


def fetch(session, url, **kwargs):
    for attempt in range(1, 4):
        try:
            resp = session.get(url, headers=HEADERS, timeout=30, **kwargs)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            print(f"  [warn] attempt {attempt} failed for {url}: {exc}", file=sys.stderr)
            if attempt < 3:
                time.sleep(2 * attempt)
            else:
                raise


def parse_links_from_html(html, page_url):
    """Extract PDF link metadata from a listing page's HTML."""
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not PDF_LINK_RE.search(href):
            continue
        abs_url = urljoin(page_url, href)

        row = a.find_parent(["tr", "li"])
        context = row.get_text(" ", strip=True) if row else ""

        qs = parse_qs(urlparse(abs_url).query)
        item_id = qs.get("ItemId", [None])[0]

        links.append({
            "url": abs_url,
            "link_text": a.get_text(strip=True),
            "context": context,
            "item_id": item_id,
            "source_page": page_url,
        })
    return links


def discover_links(session, years, delay):
    """Fetch the listing page (optionally per-year) and collect PDF link metadata."""
    pages_to_fetch = [BASE_PAGE]
    if years:
        pages_to_fetch = [f"{BASE_PAGE}?Year={y}" for y in years]

    found = {}
    for page_url in pages_to_fetch:
        print(f"Fetching listing page: {page_url}")
        resp = fetch(session, page_url)
        for link in parse_links_from_html(resp.text, page_url):
            found[link["url"]] = link
        time.sleep(delay)

    links = list(found.values())
    print(f"Discovered {len(links)} unique PDF link(s).")
    return links


def safe_filename(link):
    base = link.get("item_id") or link.get("link_text") or ""
    name = re.sub(r"[^\w\-. ]", "_", base).strip()[:120]
    if not name:
        name = hashlib.sha1(link["url"].encode()).hexdigest()[:10]
    return f"{name}.pdf"


def download_pdfs(session, links, pdf_dir, delay):
    pdf_dir.mkdir(parents=True, exist_ok=True)
    for link in links:
        filename = safe_filename(link)
        dest = pdf_dir / filename
        link["local_pdf_path"] = str(dest)
        if dest.exists() and dest.stat().st_size > 0:
            print(f"  [skip] already downloaded: {filename}")
            continue
        print(f"  Downloading {link['url']} -> {filename}")
        try:
            resp = fetch(session, link["url"])
            dest.write_bytes(resp.content)
        except requests.RequestException as exc:
            print(f"  [error] failed to download {link['url']}: {exc}", file=sys.stderr)
            link["download_error"] = str(exc)
        time.sleep(delay)


def extract_fields(text):
    fields = {}
    for name, pattern in FIELD_PATTERNS.items():
        match = re.search(pattern, text, re.IGNORECASE)
        fields[name] = match.group(1).strip() if match else None
    return fields


def extract_pdf_content(link, text_dir):
    import pdfplumber

    pdf_path = link.get("local_pdf_path")
    if not pdf_path or not Path(pdf_path).exists():
        link["extraction_error"] = "PDF not downloaded"
        return

    text_dir.mkdir(parents=True, exist_ok=True)
    all_text = []
    tables = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                all_text.append(page.extract_text() or "")
                for table in page.extract_tables():
                    tables.append(table)
    except Exception as exc:
        link["extraction_error"] = str(exc)
        return

    full_text = "\n".join(all_text)
    text_filename = Path(pdf_path).stem + ".txt"
    (text_dir / text_filename).write_text(full_text, encoding="utf-8")

    link["text_path"] = str(text_dir / text_filename)
    link["extracted_text"] = full_text
    link["tables"] = tables
    link.update(extract_fields(full_text))


def ensure_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_outputs(links, output_dir):
    json_path = output_dir / "extracted.json"
    json_path.write_text(json.dumps(links, indent=2), encoding="utf-8")

    csv_path = output_dir / "extracted.csv"
    fieldnames = [
        "item_id", "link_text", "context", "url", "local_pdf_path", "text_path",
        *FIELD_PATTERNS.keys(), "download_error", "extraction_error",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for link in links:
            writer.writerow(link)

    print(f"Wrote {json_path} and {csv_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="*", type=int, default=None,
                         help="Year values to pass as ?Year=YYYY (e.g. 2024 2025 2026). "
                              "If omitted, only the default/current listing page is fetched.")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--delay", type=float, default=1.0,
                         help="Seconds to wait between HTTP requests (politeness delay).")
    parser.add_argument("--skip-download", action="store_true",
                         help="Only discover and list PDF links; don't download or extract.")
    args = parser.parse_args()

    session = requests.Session()
    output_dir = ensure_dir(args.output_dir)

    links = discover_links(session, args.years, args.delay)

    if args.skip_download or not links:
        write_outputs(links, output_dir)
        return

    pdf_dir = output_dir / "pdfs"
    text_dir = output_dir / "text"

    download_pdfs(session, links, pdf_dir, args.delay)

    print("Extracting PDF content...")
    for link in links:
        extract_pdf_content(link, text_dir)

    write_outputs(links, output_dir)


if __name__ == "__main__":
    main()
