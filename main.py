import logging
from typing import List, Optional
from playwright.sync_api import sync_playwright, Page
from dataclasses import dataclass, asdict, fields
import pandas as pd
import argparse
import platform
import time
import os

# The place detail panel contains several <h1> elements (e.g. "Resultados",
# an empty one, and the actual place title). Target the place title by class.
NAME_XPATH = '//div[@role="main"]//h1[contains(@class, "DUwDvf")]'

@dataclass
class Place:
    name: str = ""
    address: str = ""
    website: str = ""
    phone_number: str = ""
    reviews_count: Optional[int] = None
    reviews_average: Optional[float] = None
    store_shopping: str = "No"
    in_store_pickup: str = "No"
    store_delivery: str = "No"
    place_type: str = ""
    opens_at: str = ""
    introduction: str = ""

def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
    )

def extract_text(page: Page, xpath: str) -> str:
    try:
        if page.locator(xpath).count() > 0:
            return page.locator(xpath).inner_text()
    except Exception as e:
        logging.warning(f"Failed to extract text for xpath {xpath}: {e}")
    return ""

def parse_reviews_count(raw: str) -> Optional[int]:
    """Parse review counts such as '1,085', '1.085', '(1 085)' or '1.1K'."""
    text = raw.replace('\xa0', '').replace(' ', '').replace('(', '').replace(')', '').strip()
    if not text:
        return None
    multiplier = 1
    last = text[-1].lower()
    if last == 'k':
        multiplier = 1_000
        text = text[:-1]
    elif last == 'm':
        multiplier = 1_000_000
        text = text[:-1]
    try:
        if multiplier > 1:
            # Abbreviated values may use a dot or comma as decimal separator.
            return int(float(text.replace(',', '.')) * multiplier)
        # Otherwise separators are thousands separators: strip all non-digits.
        digits = ''.join(ch for ch in text if ch.isdigit())
        return int(digits) if digits else None
    except (ValueError, TypeError):
        return None


def extract_place(page: Page) -> Place:
    # XPaths
    name_xpath = NAME_XPATH
    address_xpath = '//button[@data-item-id="address"]//div[contains(@class, "fontBodyMedium")]'
    website_xpath = '//a[@data-item-id="authority"]//div[contains(@class, "fontBodyMedium")]'
    phone_number_xpath = '//button[contains(@data-item-id, "phone:tel:")]//div[contains(@class, "fontBodyMedium")]'
    reviews_count_xpath = '//div[@class="TIHn2 "]//div[@class="fontBodyMedium dmRWX"]//div//span//span//span[@aria-label]'
    reviews_average_xpath = '//div[@class="TIHn2 "]//div[@class="fontBodyMedium dmRWX"]//div//span[@aria-hidden]'
    info1 = '//div[@class="LTs0Rc"][1]'
    info2 = '//div[@class="LTs0Rc"][2]'
    info3 = '//div[@class="LTs0Rc"][3]'
    opens_at_xpath = '//button[contains(@data-item-id, "oh")]//div[contains(@class, "fontBodyMedium")]'
    opens_at_xpath2 = '//div[@class="MkV9"]//span[@class="ZDu9vd"]//span[2]'
    place_type_xpath = '//div[@class="LBgpqf"]//button[@class="DkEaL "]'
    intro_xpath = '//div[@class="WeS02d fontBodyMedium"]//div[@class="PYvSYb "]'

    place = Place()
    place.name = extract_text(page, name_xpath)
    place.address = extract_text(page, address_xpath)
    place.website = extract_text(page, website_xpath)
    place.phone_number = extract_text(page, phone_number_xpath)
    place.place_type = extract_text(page, place_type_xpath)
    place.introduction = extract_text(page, intro_xpath) or "None Found"

    # Reviews Count
    reviews_count_raw = extract_text(page, reviews_count_xpath)
    if reviews_count_raw:
        place.reviews_count = parse_reviews_count(reviews_count_raw)
        if place.reviews_count is None:
            logging.warning(f"Failed to parse reviews count: {reviews_count_raw!r}")
    # Reviews Average
    reviews_avg_raw = extract_text(page, reviews_average_xpath)
    if reviews_avg_raw:
        try:
            temp = reviews_avg_raw.replace(' ','').replace(',','.')
            place.reviews_average = float(temp)
        except Exception as e:
            logging.warning(f"Failed to parse reviews average: {e}")
    # Store Info
    for idx, info_xpath in enumerate([info1, info2, info3]):
        info_raw = extract_text(page, info_xpath)
        if info_raw:
            temp = info_raw.split('·')
            if len(temp) > 1:
                check = temp[1].replace("\n", "").lower()
                if 'shop' in check:
                    place.store_shopping = "Yes"
                if 'pickup' in check:
                    place.in_store_pickup = "Yes"
                if 'delivery' in check:
                    place.store_delivery = "Yes"
    # Opens At
    opens_at_raw = extract_text(page, opens_at_xpath)
    if opens_at_raw:
        opens = opens_at_raw.split('⋅')
        if len(opens) > 1:
            place.opens_at = opens[1].replace("\u202f","")
        else:
            place.opens_at = opens_at_raw.replace("\u202f","")
    else:
        opens_at2_raw = extract_text(page, opens_at_xpath2)
        if opens_at2_raw:
            opens = opens_at2_raw.split('⋅')
            if len(opens) > 1:
                place.opens_at = opens[1].replace("\u202f","")
            else:
                place.opens_at = opens_at2_raw.replace("\u202f","")
    return place

def scrape_places(search_for: str, total: int) -> List[Place]:
    setup_logging()
    places: List[Place] = []
    with sync_playwright() as p:
        if platform.system() == "Windows":
            browser_path = r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
            browser = p.chromium.launch(executable_path=browser_path, headless=False)
        else:
            browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        try:
            page.goto("https://www.google.com/maps/@32.9817464,70.1930781,3.67z?", timeout=60000)
            page.wait_for_timeout(1000)
            page.locator("//form[contains(@jsaction,'searchboxFormSubmit')]//input[@name='q']").fill(search_for)
            page.keyboard.press("Enter")
            place_links = '//a[contains(@href, "https://www.google.com/maps/place")]'
            page.wait_for_selector(place_links)
            page.hover(place_links)
            feed = page.locator('div[role="feed"]')

            def count_links() -> int:
                return page.locator(place_links).count()

            def scroll_feed():
                if feed.count() > 0:
                    feed.evaluate("el => el.scrollTo(0, el.scrollHeight)")
                else:
                    page.mouse.wheel(0, 10000)

            stable_rounds = 0
            found = count_links()
            logging.info(f"Currently Found: {found}")
            while found < total:
                scroll_feed()
                # Wait for lazy-loaded results to appear instead of counting immediately.
                deadline = time.time() + 4.0
                new_found = found
                while time.time() < deadline:
                    page.wait_for_timeout(300)
                    new_found = count_links()
                    if new_found > found:
                        break
                if new_found > found:
                    stable_rounds = 0
                    found = new_found
                    logging.info(f"Currently Found: {found}")
                else:
                    stable_rounds += 1
                    if stable_rounds >= 3:
                        logging.info("Arrived at all available")
                        break
                    page.wait_for_timeout(1000)

            listings = page.locator(place_links).all()[:total]
            listings = [listing.locator("xpath=..") for listing in listings]
            logging.info(f"Total Found: {len(listings)}")
            for idx, listing in enumerate(listings):
                for attempt in range(2):
                    try:
                        listing.click()
                        page.wait_for_selector(NAME_XPATH, timeout=10000)
                        page.wait_for_timeout(1500)  # Give time for details to load
                        place = extract_place(page)
                        if place.name:
                            places.append(place)
                        else:
                            logging.warning(f"No name found for listing {idx+1}, skipping.")
                        break
                    except Exception as e:
                        if attempt == 0:
                            logging.warning(f"Retrying listing {idx+1} after error: {e}")
                            page.wait_for_timeout(1000)
                        else:
                            logging.warning(f"Failed to extract listing {idx+1}: {e}")
        finally:
            browser.close()
    return places

def save_places_to_csv(places: List[Place], output_path: str = "result.csv", append: bool = False):
    columns = [f.name for f in fields(Place)]
    df = pd.DataFrame([asdict(place) for place in places], columns=columns)
    if not df.empty:
        file_exists = os.path.isfile(output_path)
        mode = "a" if append else "w"
        header = not (append and file_exists)
        df.to_csv(output_path, index=False, mode=mode, header=header)
        logging.info(f"Saved {len(df)} places to {output_path} (append={append})")
    else:
        logging.warning("No data to save. DataFrame is empty.")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-s", "--search", type=str, help="Search query for Google Maps")
    parser.add_argument("-t", "--total", type=int, help="Total number of results to scrape")
    parser.add_argument("-o", "--output", type=str, default="result.csv", help="Output CSV file path")
    parser.add_argument("--append", action="store_true", help="Append results to the output file instead of overwriting")
    args = parser.parse_args()
    search_for = args.search or "turkish stores in toronto Canada"
    total = args.total or 1
    output_path = args.output
    append = args.append
    places = scrape_places(search_for, total)
    save_places_to_csv(places, output_path, append=append)

if __name__ == "__main__":
    main()
