import json
import unittest
import urllib.parse
from unittest.mock import patch

import leads


class LeadExtractionTests(unittest.TestCase):
    def test_extracts_only_role_based_business_emails_and_public_page_details(self):
        page = leads._PageParser()
        page.feed(
            """
            <html><head><title>Acme | Solutions</title>
            <meta name="description" content="Business services"></head>
            <body>
                <p>info@acme.example and alex@acme.example</p>
                <p>Call +1 (212) 555-0199</p>
                <a href="/contact">Contact us</a>
                <script>sales@acme.example</script>
            </body></html>
            """
        )

        self.assertEqual("".join(page.title_parts), "Acme | Solutions")
        self.assertEqual(page.description, "Business services")
        self.assertEqual(
            leads._role_emails(" ".join(page.text_parts)),
            ["info@acme.example"],
        )
        self.assertEqual(
            leads._phone_numbers(" ".join(page.text_parts)),
            ["+1 (212) 555-0199"],
        )
        self.assertEqual(
            leads._contact_link(
                "https://acme.example/",
                page.links,
            ),
            "https://acme.example/contact",
        )

    def test_crawls_public_pages_and_returns_public_business_contacts(self):
        homepage = """
            <title>Acme</title>
            <p>Call +1 (212) 555-0199 or email info@acme.example</p>
            <a href="/contact">Contact us</a>
        """
        contact_page = "<p>sales@acme.example</p>"
        with (
            patch("leads._robots_allow", return_value=True),
            patch(
                "leads._read_url",
                side_effect=[
                    (homepage, "https://acme.example/"),
                    (contact_page, "https://acme.example/contact"),
                ],
            ),
            patch("leads.time.sleep"),
        ):
            details = leads.crawl_company_site("https://acme.example/")

        self.assertEqual(details["email"], "info@acme.example, sales@acme.example")
        self.assertEqual(details["phone"], "+1 (212) 555-0199")
        self.assertEqual(details["contact_page"], "https://acme.example/contact")
        self.assertEqual(details["crawl_status"], "Crawled")

    def test_rejects_private_and_non_http_urls(self):
        for url in (
            "http://127.0.0.1/admin",
            "http://192.168.1.1/",
            "file:///etc/passwd",
            "http://user:pass@example.com/",
        ):
            with self.subTest(url=url), self.assertRaises(leads.LeadResearchError):
                leads._validate_public_url(url)

    def test_google_search_uses_gemini_key_and_requires_cited_results(self):
        source_url = "https://acme.example/"

        class FakeClient:
            class Interactions:
                request = None

                @classmethod
                def create(cls, **request):
                    cls.request = request

                    class Response:
                        output_text = json.dumps(
                            [
                                {
                                    "name": "Acme",
                                    "website": "https://acme.example/",
                                    "description": "Solar services",
                                    "source_url": source_url,
                                },
                                {
                                    "name": "Uncited Co",
                                    "website": "https://uncited.example/",
                                    "description": "No cited source",
                                    "source_url": "https://uncited.example/",
                                },
                            ]
                        )
                        steps = [
                            {
                                "type": "model_output",
                                "content": [
                                    {
                                        "type": "text",
                                        "annotations": [
                                            {
                                                "type": "url_citation",
                                                "url": source_url,
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]

                    return Response()

            interactions = Interactions()

        with patch("google.genai.Client", return_value=FakeClient()) as client_factory:
            results = leads.search_google(
                "solar companies in Austin",
                max_results=3,
                api_key="test-key",
                model_name="test-model",
            )

        client_factory.assert_called_once_with(api_key="test-key")
        request = FakeClient.interactions.request
        self.assertEqual(request["model"], "test-model")
        self.assertEqual(request["tools"], [{"type": "google_search"}])
        self.assertFalse(request["store"])
        self.assertIn("solar companies in Austin", request["input"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Acme")

    def test_find_leads_deduplicates_search_results_by_domain(self):
        results = [
            {
                "name": "Acme",
                "website": "https://acme.example/",
                "description": "Summary",
                "source_url": "https://acme.example/about",
            },
            {
                "name": "Acme contact",
                "website": "https://acme.example/contact",
                "description": "",
                "source_url": "https://acme.example/contact",
            },
        ]
        details = {
            "email": "info@acme.example",
            "phone": "",
            "contact_page": "https://acme.example/contact",
            "crawl_status": "Crawled",
        }
        with (
            patch("leads.search_google", return_value=results),
            patch(
                "leads._validate_public_url",
                side_effect=lambda url: urllib.parse.urlsplit(url),
            ),
            patch("leads.crawl_company_site", return_value=details),
        ):
            found = leads.find_leads("solar companies", max_results=5, api_key="test-key")

        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["Company"], "Acme")
        self.assertEqual(found[0]["Public business email"], "info@acme.example")


if __name__ == "__main__":
    unittest.main()
