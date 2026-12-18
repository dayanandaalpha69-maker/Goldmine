import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from urllib.robotparser import RobotFileParser

import httpx
from google.genai.errors import APIError

USER_AGENT = "GoldmineLeadResearch/1.0"
MAX_RESULTS = 20
MAX_PAGE_BYTES = 1_000_000
TIMEOUT_SECONDS = 10
REQUEST_INTERVAL_SECONDS = 1
ROLE_EMAIL_NAMES = {
    "admin",
    "contact",
    "enquiries",
    "hello",
    "info",
    "inquiries",
    "office",
    "sales",
    "support",
    "team",
}


class LeadResearchError(RuntimeError):
    pass


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.text_parts = []
        self.links = []
        self.description = ""
        self._in_title = False
        self._ignored_depth = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag in {"script", "style", "noscript"}:
            self._ignored_depth += 1
        elif tag == "meta" and attributes.get("name", "").lower() == "description":
            self.description = attributes.get("content", "").strip()
        elif tag == "a" and attributes.get("href"):
            self.links.append((attributes["href"], attributes.get("title", "")))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in {"script", "style", "noscript"} and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
        if not self._ignored_depth:
            self.text_parts.append(data)


def _validate_public_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise LeadResearchError("Only public HTTP and HTTPS websites can be crawled.")
    if parsed.username or parsed.password:
        raise LeadResearchError("URLs containing credentials cannot be crawled.")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise LeadResearchError("Local and private network addresses cannot be crawled.")

    try:
        addresses = [ipaddress.ip_address(hostname)]
    except ValueError:
        try:
            addresses = [
                ipaddress.ip_address(result[4][0])
                for result in socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
            ]
        except OSError as error:
            raise LeadResearchError(f"Could not resolve website host: {hostname}") from error

    if not addresses or any(not address.is_global for address in addresses):
        raise LeadResearchError("Local and private network addresses cannot be crawled.")
    return parsed


class _PublicRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        _validate_public_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def _read_url(url):
    _validate_public_url(url)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain,*/*;q=0.5"},
    )
    opener = urllib.request.build_opener(_PublicRedirectHandler())
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "text/plain"}:
            raise LeadResearchError("Website did not return an HTML or text page.")
        body = response.read(MAX_PAGE_BYTES + 1)
        if len(body) > MAX_PAGE_BYTES:
            raise LeadResearchError("Website page is larger than the 1 MB crawl limit.")
        charset = response.headers.get_content_charset() or "utf-8"
        return body.decode(charset, errors="replace"), response.geturl()


def _robots_allow(url):
    parsed = _validate_public_url(url)
    robots_url = urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, "/robots.txt", "", "")
    )
    try:
        content, _ = _read_url(robots_url)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return True
        return False
    except (LeadResearchError, urllib.error.URLError, TimeoutError, OSError):
        return False

    robots = RobotFileParser()
    robots.parse(content.splitlines())
    return robots.can_fetch(USER_AGENT, url)


def _role_emails(text):
    found = []
    for email in re.findall(
        r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b", text
    ):
        local_part = email.split("@", 1)[0].split("+", 1)[0].lower()
        if local_part in ROLE_EMAIL_NAMES and email not in found:
            found.append(email)
    return found


def _phone_numbers(text):
    found = []
    for candidate in re.findall(r"(?<!\w)\+?\d[\d().\s-]{6,}\d(?!\w)", text):
        digits = re.sub(r"\D", "", candidate)
        if 8 <= len(digits) <= 15:
            normalized = " ".join(candidate.split())
            if normalized not in found:
                found.append(normalized)
    return found


def _contact_link(page_url, links):
    keywords = ("contact", "about", "get-in-touch")
    for href, label in links:
        target = urllib.parse.urljoin(page_url, href)
        parsed_target = urllib.parse.urlsplit(target)
        parsed_page = urllib.parse.urlsplit(page_url)
        searchable = f"{label} {parsed_target.path}".lower()
        if (
            parsed_target.scheme in {"http", "https"}
            and parsed_target.hostname == parsed_page.hostname
            and any(keyword in searchable for keyword in keywords)
            and not parsed_target.path.lower().endswith((".pdf", ".jpg", ".png"))
        ):
            return target
    return None


def crawl_company_site(url):
    if not _robots_allow(url):
        return {
            "email": "",
            "phone": "",
            "contact_page": "",
            "crawl_status": "Skipped (robots.txt or site unavailable)",
        }

    try:
        time.sleep(REQUEST_INTERVAL_SECONDS)
        html, final_url = _read_url(url)
    except (LeadResearchError, urllib.error.URLError, TimeoutError, OSError) as error:
        return {
            "email": "",
            "phone": "",
            "contact_page": "",
            "crawl_status": f"Could not read website: {error}",
        }

    parser = _PageParser()
    parser.feed(html)
    page_text = " ".join(
        parser.text_parts + [href for href, _ in parser.links]
    )
    emails = _role_emails(page_text)
    phones = _phone_numbers(page_text)
    contact_page = _contact_link(final_url, parser.links)

    if contact_page and _robots_allow(contact_page):
        try:
            time.sleep(REQUEST_INTERVAL_SECONDS)
            contact_html, _ = _read_url(contact_page)
            contact_parser = _PageParser()
            contact_parser.feed(contact_html)
            contact_text = " ".join(
                contact_parser.text_parts + [href for href, _ in contact_parser.links]
            )
            emails.extend(
                email for email in _role_emails(contact_text) if email not in emails
            )
            phones.extend(
                phone
                for phone in _phone_numbers(contact_text)
                if phone not in phones
            )
        except (LeadResearchError, urllib.error.URLError, TimeoutError, OSError):
            contact_page = ""

    return {
        "email": ", ".join(emails[:5]),
        "phone": ", ".join(phones[:3]),
        "contact_page": contact_page or "",
        "crawl_status": "Crawled",
    }


def _value(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _cited_urls(interaction):
    urls = set()
    for step in _value(interaction, "steps", []) or []:
        if _value(step, "type") != "model_output":
            continue
        for content in _value(step, "content", []) or []:
            if _value(content, "type") != "text":
                continue
            for annotation in _value(content, "annotations", []) or []:
                if _value(annotation, "type") == "url_citation":
                    url = _value(annotation, "url")
                    if isinstance(url, str):
                        urls.add(url)
    return urls


def search_google(query, max_results=10, api_key=None, model_name=None, client=None):
    if not isinstance(query, str) or not query.strip():
        raise LeadResearchError("Enter an industry and/or location to search.")
    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= MAX_RESULTS
    ):
        raise LeadResearchError(f"Choose between 1 and {MAX_RESULTS} search results.")

    api_key = api_key or os.environ.get("GEMINI_API_KEY")
    if client is None and not api_key:
        raise LeadResearchError(
            "GEMINI_API_KEY is missing. Add your Gemini API key to the environment or Streamlit secrets."
        )
    model_name = model_name or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    if client is None:
        from google import genai

        client = genai.Client(api_key=api_key)

    prompt = (
        "Use Google Search to find real businesses that match the search criteria. "
        "Prefer each business's official website. Return only a JSON array, with up "
        f"to {max_results} objects, each having these string fields: name, website, "
        "description, source_url. source_url must be a URL cited in this response. "
        "Do not guess contact details or invent businesses. "
        f"Search criteria: {query}"
    )
    try:
        interaction = client.interactions.create(
            model=model_name,
            input=prompt,
            tools=[{"type": "google_search"}],
            store=False,
        )
    except APIError as error:
        raise LeadResearchError(f"Gemini Google Search failed: {error}") from error
    except (httpx.HTTPError, OSError, TimeoutError) as error:
        raise LeadResearchError(f"Could not reach Gemini Search: {error}") from error
    except (ValueError, TypeError) as error:
        raise LeadResearchError(f"Gemini Search returned an invalid request: {error}") from error

    cited_urls = _cited_urls(interaction)
    output = _value(interaction, "output_text", "")
    if not isinstance(output, str) or not output.strip():
        raise LeadResearchError("Gemini returned no lead results.")
    output = output.strip()
    if output.startswith("```"):
        output = re.sub(r"^```(?:json)?\s*|\s*```$", "", output, flags=re.IGNORECASE)
    try:
        results = json.loads(output)
    except json.JSONDecodeError as error:
        raise LeadResearchError("Gemini returned results in an invalid format.") from error

    if not isinstance(results, list):
        raise LeadResearchError("Gemini did not return a list of lead results.")
    return [
        result
        for result in results[:max_results]
        if isinstance(result, dict)
        and isinstance(result.get("source_url"), str)
        and result["source_url"] in cited_urls
    ]


def find_leads(query, max_results=10, api_key=None, model_name=None, client=None):
    results = search_google(
        query,
        max_results=max_results,
        api_key=api_key,
        model_name=model_name,
        client=client,
    )
    leads = []
    seen_hosts = set()

    for result in results:
        if not isinstance(result, dict):
            continue
        url = result.get("website", "")
        source_url = result.get("source_url", "")
        if not isinstance(url, str) or not isinstance(source_url, str):
            continue
        try:
            parsed = _validate_public_url(url)
            source = _validate_public_url(source_url)
        except LeadResearchError:
            continue
        website_host = parsed.hostname.lower().removeprefix("www.")
        source_host = source.hostname.lower().removeprefix("www.")
        if website_host != source_host:
            continue

        host = parsed.hostname.lower()
        if host in seen_hosts:
            continue
        seen_hosts.add(host)

        details = crawl_company_site(url)
        title = result.get("name")
        if not isinstance(title, str):
            title = ""
        content = result.get("description")
        if not isinstance(content, str):
            content = ""
        leads.append(
            {
                "Company": title or host,
                "Website": f"{parsed.scheme}://{parsed.netloc}",
                "Description": content.strip(),
                "Public business email": details["email"],
                "Public business phone": details["phone"],
                "Contact page": details["contact_page"],
                "Search source": source_url,
                "Crawl status": details["crawl_status"],
            }
        )
        if len(leads) >= max_results:
            break
    return leads
