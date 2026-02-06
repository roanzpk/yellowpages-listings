!pip install playwright pandas beautifulsoup4
!playwright install chromium

!apt-get update
!apt-get install -y \
  libatk1.0-0 \
  libatk-bridge2.0-0 \
  libcups2 \
  libxcomposite1 \
  libxrandr2 \
  libgbm1 \
  libxdamage1 \
  libasound2 \
  libpangocairo-1.0-0 \
  libpango-1.0-0 \
  libcairo2 \
  libnss3 \
  libx11-xcb1 \
  libxshmfence1

import asyncio
import pandas as pd
import math
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from playwright.async_api import async_playwright
from tqdm import tqdm

BASE = "https://www.yellowpages.com"

# =========================
# Total results extractor
# =========================
def get_total_results(text):
    match = re.search(r"Showing\s+\d+\s*-\s*\d+\s+of\s+([\d,]+)", text)
    if match:
        return int(match.group(1).replace(",", ""))
    return 0

# =========================
# Scrape ONE listing URL
# =========================
async def scrape_listing(page, listing_url):
    rows = []

    await page.goto(listing_url, timeout=60000)
    html = await page.content()
    soup = BeautifulSoup(html, "html.parser")

    total = get_total_results(soup.get_text(" ", strip=True))
    total_pages = max(1, math.ceil(total / 30))

    for p in range(1, total_pages + 1):
        page_url = listing_url if p == 1 else f"{listing_url}?page={p}"
        await page.goto(page_url, timeout=60000)

        soup = BeautifulSoup(await page.content(), "html.parser")
        cards = soup.select("div.srp-listing")

        for card in cards:
            def safe(sel):
                el = card.select_one(sel)
                return el.get_text(strip=True) if el else ""

            name = safe("a.business-name span")
            if not name:
                continue

            phone = safe(".phones.phone.primary")
            street = safe(".street-address")
            locality = safe(".locality")
            address = f"{street}, {locality}".strip(", ")

            website_el = card.select_one("a.track-visit-website")
            website = website_el["href"] if website_el else ""

            profile_el = card.select_one("a.business-name")
            profile_url = urljoin(BASE, profile_el["href"]) if profile_el else ""

            categories = ", ".join(
                [c.get_text(strip=True) for c in card.select(".categories a")]
            )

            rating_el = card.select_one(".result-rating")
            rating = rating_el["class"][-1] if rating_el else ""

            reviews = safe(".ratings .count").strip("()")

            rows.append({
                "listing_source": listing_url,
                "name": name,
                "phone": phone,
                "website": website,
                "address": address,
                "categories": categories,
                "rating": rating,
                "reviews": reviews,
                "profile_url": profile_url
            })

    return rows

# =========================
# MAIN (FAST + COLAB SAFE)
# =========================
async def main():
    csv_path = input("📄 CSV ka FULL path likho:\n").strip()
    df = pd.read_csv(csv_path, header=None, names=["url"])
    total_urls = len(df)

    print(f"🔢 Total URLs: {total_urls}")

    start = int(input("▶️ START row (0 se): "))
    end = int(input("⏹️ END row (exclusive): "))

    urls = df.iloc[start:end]["url"].dropna().tolist()
    print(f"🚀 Processing {len(urls)} listing URLs")

    all_results = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--no-sandbox"
            ]
        )

        context = await browser.new_context()

        # 🚀 Heavy cheezen block (SPEED)
        await context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ["image", "stylesheet", "font"]
            else route.continue_()
        )

        pages = [await context.new_page() for _ in range(3)]  # 3 parallel pages

        async def worker(page, url):
            try:
                data = await scrape_listing(page, url)
                return data
            except Exception as e:
                print(f"❌ Failed: {url} | {e}")
                return []

        for i in tqdm(range(0, len(urls), 3)):
            batch = urls[i:i+3]
            tasks = [
                worker(pages[j], batch[j])
                for j in range(len(batch))
            ]
            results = await asyncio.gather(*tasks)

            for r in results:
                all_results.extend(r)

            # ---- sample log
            if len(all_results) and len(all_results) < 6:
                print("✅ SAMPLE:", all_results[-1])

        await browser.close()

    out_file = f"yellowpages_combined_{start}_{end}.csv"
    pd.DataFrame(all_results).drop_duplicates().to_csv(out_file, index=False)

    print("\n✅ DONE")
    print(f"📁 Combined CSV saved → {out_file}")
    print(f"📊 Total businesses scraped: {len(all_results)}")

# Colab-friendly run
await main()
