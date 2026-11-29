"""Refresh the public ANTIK WebTV guide. Run with uv run refresh_channels.py."""

import argparse
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from antik_remote.browser_choice import CHOICES, configured_choice, launch_options, resolve_browser
from antik_remote.native_browser import start_driver

GUIDE = "https://webtv.sk/tv"
OUTPUT = Path(__file__).with_name("channels.json")
LINKS = 'a[href*="/tv/"]:has(img[alt^="Channel logo:"])'


READ_ROWS = """links => links.map(link => [
    link.href, link.querySelector('img[alt^="Channel logo:"]').alt
])"""


@contextmanager
def guide_reader(browser):
    if browser in {"chrome", "edge", "chromium", "brave"}:
        with sync_playwright() as playwright:
            instance = playwright.chromium.launch(**launch_options(browser))
            page = instance.new_page()
            page.goto(GUIDE, wait_until="domcontentloaded")
            links = page.locator(LINKS)
            links.first.wait_for(state="attached")

            def read():
                rows = links.evaluate_all(READ_ROWS)
                links.last.scroll_into_view_if_needed(timeout=5000)
                return rows

            yield read
    else:
        with start_driver(browser) as driver:
            driver.get(GUIDE)
            WebDriverWait(driver, 20).until(lambda d: d.find_elements(By.CSS_SELECTOR, LINKS))

            def read():
                return driver.execute_script("""
                    const links = Array.from(document.querySelectorAll(arguments[0]));
                    links.at(-1)?.scrollIntoView();
                    return (""" + READ_ROWS + """)(links);
                """, LINKS)

            yield read


def discover(browser_channel):
    with guide_reader(resolve_browser(browser_channel)) as read:
        previous = None
        for _ in range(30):
            rows = read()
            if rows == previous:
                break
            previous = rows
            time.sleep(1)
        else:
            raise ValueError("Guide did not settle. Existing catalog was preserved.")

    channels = {}
    for url, label in rows:
        match = re.fullmatch(r"https://webtv\.sk/tv/([\w.-]+)/?", url)
        name = label.removeprefix("Channel logo:").strip()
        if not match or not name:
            raise ValueError(f"Unexpected guide entry: {label!r} {url!r}")
        channel_id = match[1]
        entry = {"id": channel_id, "name": name, "url": url}
        if channel_id in channels and channels[channel_id] != entry:
            raise ValueError(f"Conflicting guide entries for {channel_id}")
        channels[channel_id] = entry
    if not channels:
        raise ValueError("The guide returned no channels.")
    return channels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=CHOICES, default=configured_choice())
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--accept-large-removal", action="store_true",
                        help="Accept disappearance of more than 10%% of the previous catalog.")
    args = parser.parse_args()
    output = args.output
    existing = json.loads(output.read_text()) if output.exists() else []
    previous = {row["id"]: row for row in existing}
    channels = discover(args.browser)
    removed = previous.keys() - channels.keys()
    added = channels.keys() - previous.keys()
    changed = [key for key in channels.keys() & previous.keys() if channels[key] != previous[key]]
    print(f"{len(channels)} channels | {len(added)} added | {len(removed)} removed | {len(changed)} updated")
    for label, ids in [("Added", added), ("Removed", removed), ("Updated", changed)]:
        if ids:
            print(f"{label}: {', '.join(sorted(ids))}")
    if len(removed) > len(previous) * 0.10 and not args.accept_large_removal:
        parser.exit(1, "Catalog preserved. Check the guide before using --accept-large-removal.\n")
    if existing == list(channels.values()):
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                     delete=False) as temporary:
        try:
            json.dump(list(channels.values()), temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary.close()
            os.replace(temporary.name, output)
        finally:
            Path(temporary.name).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
