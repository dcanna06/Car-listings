"""Scraper for Grays.com auction listings - motor vehicles category."""

import re
import time
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    StaleElementReferenceException,
)
from webdriver_manager.chrome import ChromeDriverManager

import config

logger = logging.getLogger(__name__)


@dataclass
class AuctionListing:
    """Represents a single car auction listing on Grays."""

    title: str
    lot_url: str
    current_price: float
    time_remaining: timedelta
    end_time: datetime
    year: int = 0
    make: str = ""
    model: str = ""
    variant: str = ""
    alerted: bool = False

    @property
    def minutes_remaining(self) -> float:
        remaining = (self.end_time - datetime.now()).total_seconds() / 60
        return max(remaining, 0)

    @property
    def is_in_alert_window(self) -> bool:
        mins = self.minutes_remaining
        return 0 < mins <= config.ALERT_WINDOW_MINUTES

    def __hash__(self):
        return hash(self.lot_url)


def create_driver() -> webdriver.Chrome:
    """Create a configured Chrome WebDriver instance."""
    options = Options()
    if config.HEADLESS:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.set_page_load_timeout(config.PAGE_LOAD_TIMEOUT)
    return driver


def parse_price(price_text: str) -> float:
    """Extract numeric price from text like '$21,002'."""
    cleaned = re.sub(r"[^\d.]", "", price_text)
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def parse_time_remaining(time_text: str) -> timedelta:
    """Parse time remaining text into a timedelta.

    Handles formats like:
    - '2d 5h' (days and hours)
    - '3h 25m' (hours and minutes)
    - '10m 30s' (minutes and seconds)
    - '45s' (seconds only)
    - 'Closing' or 'Closed' (zero time)
    """
    time_text = time_text.strip().lower()

    if "clos" in time_text or "ended" in time_text:
        return timedelta(seconds=0)

    total_seconds = 0

    days = re.search(r"(\d+)\s*d", time_text)
    hours = re.search(r"(\d+)\s*h", time_text)
    minutes = re.search(r"(\d+)\s*m(?!s)", time_text)
    seconds = re.search(r"(\d+)\s*s", time_text)

    if days:
        total_seconds += int(days.group(1)) * 86400
    if hours:
        total_seconds += int(hours.group(1)) * 3600
    if minutes:
        total_seconds += int(minutes.group(1)) * 60
    if seconds:
        total_seconds += int(seconds.group(1))

    return timedelta(seconds=total_seconds)


def parse_car_title(title: str) -> dict:
    """Extract year, make, model, and variant from a listing title.

    Typical format: '2022 Subaru Forester Hybrid L S5 CVT Wagon (EX-GOV)'
    """
    info = {"year": 0, "make": "", "model": "", "variant": ""}

    # Try to extract the year (4 digits starting with 19 or 20)
    year_match = re.search(r"\b((?:19|20)\d{2})\b", title)
    if year_match:
        info["year"] = int(year_match.group(1))

    # Remove year and parenthetical suffixes for parsing make/model
    rest = title
    if year_match:
        rest = title[year_match.end() :].strip()

    # Remove content in parentheses
    rest = re.sub(r"\(.*?\)", "", rest).strip()

    parts = rest.split()
    if len(parts) >= 1:
        info["make"] = parts[0]
    if len(parts) >= 2:
        info["model"] = parts[1]
    if len(parts) >= 3:
        info["variant"] = " ".join(parts[2:])

    return info


def scrape_listings(driver: webdriver.Chrome) -> list[AuctionListing]:
    """Scrape current car auction listings from Grays."""
    listings = []

    logger.info("Loading Grays car auctions page...")
    driver.get(config.GRAYS_CARS_SEARCH_URL)

    try:
        WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/lot/']"))
        )
    except TimeoutException:
        logger.warning("Timed out waiting for listings to load")
        return listings

    # Allow dynamic content to fully render
    time.sleep(3)

    # Find all lot card links
    lot_links = driver.find_elements(By.CSS_SELECTOR, "a[href*='/lot/']")
    seen_urls = set()

    for link in lot_links:
        try:
            href = link.get_attribute("href")
            if not href or href in seen_urls:
                continue
            if "/lot/" not in href:
                continue

            seen_urls.add(href)
            listing = scrape_single_listing(driver, href)
            if listing:
                listings.append(listing)

        except StaleElementReferenceException:
            continue
        except Exception as e:
            logger.debug(f"Error processing listing link: {e}")
            continue

    logger.info(f"Found {len(listings)} active car auction listings")
    return listings


def scrape_single_listing(
    driver: webdriver.Chrome, lot_url: str
) -> AuctionListing | None:
    """Scrape details from a single Grays lot page."""
    try:
        driver.get(lot_url)
        WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
            EC.presence_of_element_located((By.TAG_NAME, "h1"))
        )
        time.sleep(2)

        # Get title
        title = ""
        try:
            title_el = driver.find_element(By.TAG_NAME, "h1")
            title = title_el.text.strip()
        except NoSuchElementException:
            logger.debug(f"No title found for {lot_url}")
            return None

        if not title:
            return None

        # Get current price - look for elements containing dollar amounts
        current_price = 0.0
        price_selectors = [
            "[data-testid='current-bid']",
            "[class*='price']",
            "[class*='Price']",
            "[class*='bid']",
            "[class*='Bid']",
        ]
        for selector in price_selectors:
            try:
                price_els = driver.find_elements(By.CSS_SELECTOR, selector)
                for el in price_els:
                    text = el.text.strip()
                    if "$" in text:
                        current_price = parse_price(text)
                        if current_price > 0:
                            break
                if current_price > 0:
                    break
            except NoSuchElementException:
                continue

        # Fallback: find any element with $ on the page
        if current_price == 0:
            try:
                all_elements = driver.find_elements(
                    By.XPATH, "//*[contains(text(), '$')]"
                )
                for el in all_elements:
                    text = el.text.strip()
                    price_match = re.search(r"\$[\d,]+(?:\.\d{2})?", text)
                    if price_match:
                        candidate = parse_price(price_match.group())
                        if candidate > 1000:  # Cars should be > $1000
                            current_price = candidate
                            break
            except Exception:
                pass

        # Get time remaining
        time_remaining = timedelta(days=999)  # Default large if not found
        time_selectors = [
            "[data-testid='time-remaining']",
            "[class*='time']",
            "[class*='Time']",
            "[class*='countdown']",
            "[class*='Countdown']",
            "[class*='closing']",
            "[class*='Closing']",
        ]
        for selector in time_selectors:
            try:
                time_els = driver.find_elements(By.CSS_SELECTOR, selector)
                for el in time_els:
                    text = el.text.strip()
                    if re.search(r"\d+\s*[dhms]", text, re.IGNORECASE):
                        time_remaining = parse_time_remaining(text)
                        break
                    if "clos" in text.lower():
                        time_remaining = timedelta(seconds=0)
                        break
                if time_remaining != timedelta(days=999):
                    break
            except NoSuchElementException:
                continue

        # Fallback: search for time patterns in page text
        if time_remaining == timedelta(days=999):
            try:
                body_text = driver.find_element(By.TAG_NAME, "body").text
                time_pattern = re.search(
                    r"(\d+\s*d(?:ays?)?\s*)?(\d+\s*h(?:ours?)?\s*)?(\d+\s*m(?:ins?)?\s*)?(\d+\s*s(?:ecs?)?)?(?:\s*remaining|\s*left)",
                    body_text,
                    re.IGNORECASE,
                )
                if time_pattern:
                    time_remaining = parse_time_remaining(time_pattern.group())
            except Exception:
                pass

        car_info = parse_car_title(title)
        end_time = datetime.now() + time_remaining

        listing = AuctionListing(
            title=title,
            lot_url=lot_url,
            current_price=current_price,
            time_remaining=time_remaining,
            end_time=end_time,
            year=car_info["year"],
            make=car_info["make"],
            model=car_info["model"],
            variant=car_info["variant"],
        )

        logger.info(
            f"Scraped: {title} | Price: ${current_price:,.0f} | "
            f"Time remaining: {time_remaining}"
        )
        return listing

    except TimeoutException:
        logger.debug(f"Timeout loading lot page: {lot_url}")
        return None
    except Exception as e:
        logger.debug(f"Error scraping lot {lot_url}: {e}")
        return None
