"""Take a screenshot of every listing URL in a CSV.

Each capture goes from the top of the page down to the
"Cód. del anunciante / Cód. Inmuebles24" block. Files are numbered
in the same order as the CSV rows (001, 002, ...).

The capture logic lives in scraper/screenshots.py (shared with unificado/).

Usage:
  python scripts/screenshot_listings.py output/ventas1.csv
  python scripts/screenshot_listings.py output/ventas1.csv --column url --out capturas_test --limit 5
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd
import yaml
from dotenv import load_dotenv

from scraper.browser import BrowserSession, CloudflareBlockedError
from scraper.screenshots import capture_listing

logger = logging.getLogger("screenshots")


def main() -> None:
    parser = argparse.ArgumentParser(description="Screenshot listing URLs from a CSV")
    parser.add_argument("csv", help="CSV file with a column of listing URLs")
    parser.add_argument("--column", default="url", help="Name of the URL column (default: url)")
    parser.add_argument("--out", default="capturas_test", help="Output folder, relative to the project root")
    parser.add_argument("--limit", type=int, default=None, help="Only capture the first N rows")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    with open(ROOT / "config.yaml", "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    per_session = config["scraping"].get("details_per_session", 25)

    df = pd.read_csv(args.csv, dtype=str)
    if args.column not in df.columns:
        sys.exit(f"Column '{args.column}' not found. Available: {list(df.columns)}")
    urls = df[args.column].fillna("").str.strip().tolist()
    if args.limit:
        urls = urls[: args.limit]

    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    digits = max(3, len(str(len(urls))))

    session: BrowserSession | None = None
    session_count = 0
    ok, partial, failed = 0, 0, []

    try:
        # Numbering follows the CSV row order; empty rows keep their number
        for n, url in enumerate(urls, start=1):
            if not url:
                logger.warning("Row %s has no URL — skipped", n)
                failed.append(n)
                continue

            if session is None or session_count >= per_session:
                if session:
                    session.close()
                session = BrowserSession()
                session.start()
                session_count = 0

            path = out_dir / f"{n:0{digits}d}.png"
            logger.info("Capture %s/%s: %s", n, len(urls), url)
            try:
                session.random_delay()
                if capture_listing(session, url, path):
                    ok += 1
                else:
                    partial += 1
                session_count += 1
            except CloudflareBlockedError:
                logger.warning("Cloudflare block on row %s — restarting browser", n)
                failed.append(n)
                session.close()
                session = None
            except Exception as exc:
                logger.warning("Row %s failed: %s", n, exc)
                failed.append(n)
    finally:
        if session:
            session.close()

    print(f"Done. {ok} cropped, {partial} full page (marker not found), {len(failed)} failed.")
    if failed:
        print(f"Failed rows: {failed}")
    print(f"Screenshots: {out_dir}")


if __name__ == "__main__":
    main()
