"""Phase 1: discover property URLs from search result pages."""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, Callable

from scraper.browser import BrowserSession, CloudflareBlockedError
from scraper.parsers import build_listing_page_url, extract_listing_urls, listing_page_number
from scraper.storage import Storage

logger = logging.getLogger(__name__)


def discover_urls(
    config: dict[str, Any],
    storage: Storage,
    listing_types: list[str] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> int:
    """Crawl search pages and append unique property URLs. Returns count of new URLs.

    should_stop is checked before each page; when it returns True the crawl ends
    early and the checkpoint keeps the last page done, so a later call resumes.
    When every page has been crawled the checkpoint gets discover_done=True.

    Inmuebles24 never returns an empty page: asking for a page past the last one
    redirects to the last page. So the crawl also ends when the browser lands on
    a lower page number than requested, or when a page repeats the previous one.
    """
    listing_types = ["sale"]#listing_types or ["sale", "rent"]
    checkpoint = storage.load_checkpoint()
    pages_done = checkpoint.get("listing_pages_done", {})
    new_count = 0
    pages_per_session = config["scraping"].get("listing_pages_per_session", 4)
    max_pages = config["scraping"].get("max_listing_pages")

    for listing_type in listing_types:
        search_cfg = config["search_urls"][listing_type]
        base = search_cfg["base"]
        pattern = search_cfg["page_pattern"]
        page = pages_done.get(listing_type, 0) + 1
        prev_urls: list[str] | None = None

        while True:
            if max_pages and page > max_pages:
                break
            if should_stop and should_stop():
                logger.info("[%s] Discovery stopped before page %s", listing_type, page)
                return new_count

            url = build_listing_page_url(base, page, pattern)
            logger.info("[%s] Listing page %s: %s", listing_type, page, url)

            try:
                urls, final_url = _fetch_with_session_rotation(url, pages_per_session, page)
            except CloudflareBlockedError:
                logger.warning("Cloudflare block on page %s — saving checkpoint", page)
                pages_done[listing_type] = max(page - 1, 0)
                storage.save_checkpoint({"listing_pages_done": pages_done})
                return new_count

            if not urls:
                logger.info("[%s] No listings on page %s — done", listing_type, page)
                pages_done[listing_type] = page
                break

            landed = listing_page_number(final_url) if final_url else page
            if page > 1 and (landed < page or urls == prev_urls):
                logger.info("[%s] Page %s does not exist (site shows page %s, the last one) — done",
                            listing_type, page, landed if landed < page else page - 1)
                pages_done[listing_type] = page - 1
                break
            prev_urls = urls

            for prop_url in urls:
                lid_match = re.search(r"-(\d+)\.html", prop_url)
                listing_id = lid_match.group(1) if lid_match else None
                if storage.append_url(prop_url, listing_type, url, listing_id=listing_id):
                    new_count += 1

            pages_done[listing_type] = page
            storage.save_checkpoint({"listing_pages_done": pages_done, "phase": "discover"})
            page += 1

    storage.save_checkpoint({"listing_pages_done": pages_done, "discover_done": True})
    return new_count


# Module-level session cache for page-batch rotation
_session: BrowserSession | None = None
_session_page_count = 0


def _fetch_with_session_rotation(url: str, pages_per_session: int, page_num: int) -> tuple[list[str], str | None]:
    """Listing URLs of the page and the URL the browser ended on (None if unknown)."""
    global _session, _session_page_count

    if _session is None or _session_page_count >= pages_per_session:
        if _session:
            _session.close()
            time.sleep(2)
        _session = BrowserSession()
        _session.start()
        _session_page_count = 0
        logger.debug("Started new browser session at page %s", page_num)

    _session.random_delay()
    html = _session.fetch(url, wait_selector="/propiedades/")
    _session_page_count += 1
    try:
        # With FLARESOLVERR_URL the page is fetched elsewhere and the browser URL means nothing
        final_url = None if os.getenv("FLARESOLVERR_URL") else _session.page.url
    except Exception:
        final_url = None
    return extract_listing_urls(html), final_url


def close_discovery_session() -> None:
    global _session, _session_page_count
    if _session:
        _session.close()
        _session = None
        _session_page_count = 0
