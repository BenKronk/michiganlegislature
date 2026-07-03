import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from scrape_spending_pdfs import parse_links_from_html, extract_fields, safe_filename

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class ParseLinksTests(unittest.TestCase):
    def setUp(self):
        self.html = (FIXTURES / "sample_listing.html").read_text()
        self.page_url = "https://www.house.mi.gov/LegislativelyDirectedSpendingItems"

    def test_finds_only_pdf_links(self):
        links = parse_links_from_html(self.html, self.page_url)
        self.assertEqual(len(links), 3)

    def test_resolves_absolute_urls(self):
        links = parse_links_from_html(self.html, self.page_url)
        for link in links:
            self.assertTrue(link["url"].startswith("https://www.house.mi.gov/"))

    def test_extracts_item_id_and_context(self):
        links = parse_links_from_html(self.html, self.page_url)
        by_item = {l["item_id"]: l for l in links if l["item_id"]}
        self.assertIn("224", by_item)
        self.assertIn("Rep. Joe Tate", by_item["224"]["context"])
        self.assertIn("432", by_item)
        self.assertIn("Rep. Sample Person", by_item["432"]["context"])

    def test_handles_pdf_named_link_without_item_id(self):
        links = parse_links_from_html(self.html, self.page_url)
        pdf_named = [l for l in links if "Dievendorf" in l["url"]]
        self.assertEqual(len(pdf_named), 1)
        self.assertIsNone(pdf_named[0]["item_id"])


class ExtractFieldsTests(unittest.TestCase):
    def test_extracts_known_labels(self):
        text = (
            "Representative: Jane Doe\n"
            "District: 42\n"
            "Recipient: City of Example\n"
            "Project Name: New Park Pavilion\n"
            "Amount Requested: $150,000.00\n"
            "Category: Local Infrastructure\n"
            "Fiscal Year: 2026\n"
            "Description: Construction of a new pavilion.\n"
        )
        fields = extract_fields(text)
        self.assertEqual(fields["representative"], "Jane Doe")
        self.assertEqual(fields["district"], "42")
        self.assertEqual(fields["recipient"], "City of Example")
        self.assertEqual(fields["project_name"], "New Park Pavilion")
        self.assertEqual(fields["amount_requested"], "150,000.00")
        self.assertEqual(fields["category"], "Local Infrastructure")
        self.assertEqual(fields["fiscal_year"], "2026")
        self.assertEqual(fields["description"], "Construction of a new pavilion.")

    def test_missing_labels_are_none(self):
        fields = extract_fields("No matching labels here.")
        self.assertTrue(all(v is None for v in fields.values()))


class SafeFilenameTests(unittest.TestCase):
    def test_prefers_item_id(self):
        link = {"item_id": "224", "link_text": "Download", "url": "https://x/y"}
        self.assertEqual(safe_filename(link), "224.pdf")

    def test_falls_back_to_link_text(self):
        link = {"item_id": None, "link_text": "Rep Joe Tate", "url": "https://x/y"}
        self.assertEqual(safe_filename(link), "Rep Joe Tate.pdf")

    def test_falls_back_to_hash_when_empty(self):
        link = {"item_id": None, "link_text": "", "url": "https://x/y"}
        name = safe_filename(link)
        self.assertTrue(name.endswith(".pdf"))
        self.assertNotEqual(name, ".pdf")


if __name__ == "__main__":
    unittest.main()
