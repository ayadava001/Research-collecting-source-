import unittest

from research_agent.discovery import (
    DiscoveryError,
    extract_email,
    matches_keywords,
    parse_json_listings,
    parse_rss_listings,
    parse_source_text,
)


SOURCE = {"name": "Test feed", "url": "https://example.com/feed", "format": "auto"}


class DiscoveryTests(unittest.TestCase):
    def test_arbeitnow_style_json_is_normalized(self):
        payload = {
            "data": [
                {
                    "title": "Research Assistant Wanted",
                    "description": "We need a researcher for source verification.",
                    "url": "https://example.com/jobs/1",
                    "company_name": "Example Labs",
                    "tags": ["research", "remote"],
                    "contact_email": "jobs@acme.test",
                }
            ]
        }
        listings = parse_json_listings(payload, SOURCE)
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["title"], "Research Assistant Wanted")
        self.assertEqual(listings[0]["email"], "jobs@acme.test")
        self.assertTrue(matches_keywords(listings[0], ("research",)))

    def test_remoteok_style_list_and_deduplication(self):
        payload = [
            {"id": 1, "date": "today"},
            {
                "position": "Content Editor",
                "url": "https://example.com/jobs/2",
                "description": "Edit and proofread content",
                "company": "Example Media",
                "tags": "editor, writing",
            },
            {
                "position": "Content Editor",
                "url": "https://example.com/jobs/2",
                "description": "duplicate",
            },
        ]
        listings = parse_json_listings(payload, SOURCE)
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["company"], "Example Media")

    def test_rss_mailto_is_explicit_contact(self):
        xml = """<?xml version='1.0'?>
        <rss><channel><item>
          <title>Fact Checker Needed</title>
          <link>https://example.com/jobs/3</link>
          <description>Research and fact checking. <a href='mailto:editor@news.test'>Email us</a></description>
        </item></channel></rss>"""
        listings = parse_rss_listings(xml, SOURCE)
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["email"], "editor@news.test")

    def test_no_email_is_inferred(self):
        payload = [{"title": "Researcher", "description": "No contact here", "url": "https://example.com/jobs/4"}]
        listing = parse_json_listings(payload, SOURCE)[0]
        self.assertEqual(listing["email"], "")
        self.assertEqual(extract_email("Contact the hiring team"), "")

    def test_placeholder_and_no_reply_addresses_are_rejected(self):
        self.assertEqual(extract_email("jobs@example.com"), "")
        self.assertEqual(extract_email("noreply@example.org"), "")

    def test_unsafe_listing_url_falls_back_to_source(self):
        payload = [{"title": "Researcher", "url": "javascript:alert(1)"}]
        listing = parse_json_listings(payload, SOURCE)[0]
        self.assertEqual(listing["url"], SOURCE["url"])

    def test_json_and_rss_auto_detection(self):
        json_listings = parse_source_text('[{"title":"Researcher","url":"https://example.com/1"}]', SOURCE)
        self.assertEqual(len(json_listings), 1)
        rss_listings = parse_source_text("<rss><channel><item><title>Researcher</title></item></channel></rss>", SOURCE)
        self.assertEqual(len(rss_listings), 1)

    def test_rss_entity_declarations_are_rejected(self):
        with self.assertRaises(DiscoveryError):
            parse_rss_listings("<!DOCTYPE rss [<!ENTITY x 'value'>]><rss/>", SOURCE)


if __name__ == "__main__":
    unittest.main()
