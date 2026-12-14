"""Listing screenshots: from the top of the page down to the end-of-listing markers.

Each capture goes from the top of the page down to the
"Cód. del anunciante / Cód. Inmuebles24" block. Used by
scripts/screenshot_listings.py and by the unified pipeline (unificado/).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from scraper.browser import BrowserSession

logger = logging.getLogger(__name__)

# Texts that mark the end of the capture; it goes down to the lowest one found.
# Not every listing shows the codes, so the fraud link is the main marker.
END_MARKERS = ("Cómo evitar fraudes inmobiliarios", "Cód. Inmuebles24")
# Optional text just below the end markers ("Publicado hace 13 días").
# If it is on the page the capture extends to it; otherwise it is ignored.
OPTIONAL_MARKER = "Publicado hace"
# Max distance (px) below the end markers to accept the optional marker
OPTIONAL_MAX_GAP = 300
# Extra pixels below the marker so it is fully visible
BOTTOM_MARGIN = 30


# Seconds to wait for a visible end marker after the page loads
MARKER_WAIT = 10
# Button text of the cookie banner (see _dismiss_cookie_banner)
COOKIE_BUTTON = "Acepto"


def _visible(page, text: str) -> list:
    """Return the elements containing text that are actually rendered.

    The same text also appears inside <script> tags, which have no position
    or size; asking for their rect raises, so those matches are skipped.
    """
    found = []
    for ele in page.eles(f"text:{text}", timeout=0.5):
        try:
            if ele.states.has_rect and ele.rect.size[1] > 0:
                found.append(ele)
        except Exception:
            continue
    return found


def _visible_markers(page) -> list:
    """Return the first rendered element of each end marker."""
    return [eles[0] for eles in (_visible(page, t) for t in END_MARKERS) if eles]


def _optional_bottom(page, base_bottom: float) -> float | None:
    """Bottom of the optional marker if it sits just below base_bottom."""
    for ele in _visible(page, OPTIONAL_MARKER):
        try:
            top = ele.rect.location[1]
            if base_bottom <= top <= base_bottom + OPTIONAL_MAX_GAP:
                return top + ele.rect.size[1]
        except Exception:
            continue
    return None


def _dismiss_cookie_banner(page) -> None:
    """Click "Acepto" on the cookie banner, which otherwise covers the price.

    It only shows up with a fresh browser profile (e.g. in Docker); once accepted
    the profile remembers it.
    """
    for ele in _visible(page, COOKIE_BUTTON):
        try:
            if ele.tag == "button" or ele.parent().tag == "button":
                ele.click()
                time.sleep(0.5)
                return
        except Exception:
            continue


def capture_page(page, url: str, path: Path) -> bool:
    """Screenshot the listing already loaded in page. Returns True if an end marker was found.

    url is only used in log messages.
    """

    # Markers may render a bit after load, so poll for a visible one
    deadline = time.time() + MARKER_WAIT
    markers = _visible_markers(page)
    while not markers and time.time() < deadline:
        time.sleep(1)
        markers = _visible_markers(page)
    _dismiss_cookie_banner(page)

    if not markers:
        logger.warning("No end marker found — saving full page: %s", url)
        page.get_screenshot(path=str(path), full_page=True)
        return False

    # Bring the markers into view once so lazy-loaded content above them renders
    try:
        markers[-1].scroll.to_see()
        markers[0].scroll.to_see()
        time.sleep(1)
        page.scroll.to_top()
        time.sleep(0.5)
    except Exception:
        pass

    # Scrolling makes the page re-render that section and replace the marker
    # nodes, so the old references lose their rect: look them up again
    bottom = None
    for _ in range(5):
        try:
            markers = _visible_markers(page)
            if markers:
                bottom = max(m.rect.location[1] + m.rect.size[1] for m in markers)
                extra = _optional_bottom(page, bottom)
                if extra is not None:
                    bottom = extra
                else:
                    logger.info("'%s' not found below the markers — keeping the usual length", OPTIONAL_MARKER)
                break
        except Exception:
            pass
        time.sleep(1)
    if bottom is None:
        logger.warning("End marker vanished after scrolling — saving full page: %s", url)
        page.get_screenshot(path=str(path), full_page=True)
        return False

    width, page_height = page.rect.size
    bottom = min(bottom + BOTTOM_MARGIN, page_height)
    page.get_screenshot(path=str(path), left_top=(0, 0), right_bottom=(width, bottom))
    return True


def capture_listing(session: BrowserSession, url: str, path: Path) -> bool:
    """Open url and save the screenshot. Returns True if an end marker was found."""
    session.fetch(url)
    return capture_page(session.page, url, path)
