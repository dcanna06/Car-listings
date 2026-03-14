"""Look up recommended car values from drive.com.au."""

import logging
import time
import re

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

import config

logger = logging.getLogger(__name__)


def lookup_car_value(
    driver: webdriver.Chrome,
    year: int,
    make: str,
    model: str,
) -> dict | None:
    """Look up the recommended value of a car on drive.com.au.

    Returns a dict with:
        - value: estimated car value (float)
        - value_url: the URL of the valuation result page
        - value_range_low: low end of value range (if available)
        - value_range_high: high end of value range (if available)

    Returns None if the lookup fails.
    """
    if not year or not make or not model:
        logger.warning(
            f"Insufficient car details for value lookup: "
            f"year={year}, make={make}, model={model}"
        )
        return None

    logger.info(f"Looking up value for {year} {make} {model} on drive.com.au...")

    try:
        driver.get(config.DRIVE_VALUE_URL)
        WebDriverWait(driver, config.PAGE_LOAD_TIMEOUT).until(
            EC.presence_of_element_located((By.TAG_NAME, "body"))
        )
        time.sleep(3)

        # Strategy 1: Try to use dropdown/form selectors
        value_result = _try_form_based_lookup(driver, year, make, model)
        if value_result:
            return value_result

        # Strategy 2: Try constructing a direct URL
        value_result = _try_direct_url_lookup(driver, year, make, model)
        if value_result:
            return value_result

        logger.warning(f"Could not find value for {year} {make} {model}")
        return None

    except Exception as e:
        logger.error(f"Error during car value lookup: {e}")
        return None


def _try_form_based_lookup(
    driver: webdriver.Chrome,
    year: int,
    make: str,
    model: str,
) -> dict | None:
    """Attempt to use the drive.com.au form to look up a car value."""
    try:
        # Look for make/brand selector
        make_selectors = [
            "select[name*='make']",
            "select[name*='brand']",
            "select[id*='make']",
            "select[id*='brand']",
            "[data-testid*='make']",
            "[placeholder*='Make']",
            "[placeholder*='Brand']",
        ]

        make_selected = False
        for selector in make_selectors:
            try:
                make_el = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
                )
                if make_el.tag_name == "select":
                    select = Select(make_el)
                    _select_best_match(select, make)
                else:
                    make_el.click()
                    time.sleep(1)
                    _click_dropdown_option(driver, make)
                make_selected = True
                time.sleep(2)
                break
            except (TimeoutException, NoSuchElementException):
                continue

        if not make_selected:
            return None

        # Look for model selector
        model_selectors = [
            "select[name*='model']",
            "select[id*='model']",
            "[data-testid*='model']",
            "[placeholder*='Model']",
        ]

        model_selected = False
        for selector in model_selectors:
            try:
                model_el = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
                )
                if model_el.tag_name == "select":
                    select = Select(model_el)
                    _select_best_match(select, model)
                else:
                    model_el.click()
                    time.sleep(1)
                    _click_dropdown_option(driver, model)
                model_selected = True
                time.sleep(2)
                break
            except (TimeoutException, NoSuchElementException):
                continue

        if not model_selected:
            return None

        # Look for year selector
        year_selectors = [
            "select[name*='year']",
            "select[id*='year']",
            "[data-testid*='year']",
            "[placeholder*='Year']",
        ]

        for selector in year_selectors:
            try:
                year_el = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
                )
                if year_el.tag_name == "select":
                    select = Select(year_el)
                    _select_best_match(select, str(year))
                else:
                    year_el.click()
                    time.sleep(1)
                    _click_dropdown_option(driver, str(year))
                time.sleep(2)
                break
            except (TimeoutException, NoSuchElementException):
                continue

        # Click submit/search button
        submit_selectors = [
            "button[type='submit']",
            "input[type='submit']",
            "button[class*='submit']",
            "button[class*='search']",
            "button[class*='value']",
            "a[class*='submit']",
        ]

        for selector in submit_selectors:
            try:
                submit_btn = driver.find_element(By.CSS_SELECTOR, selector)
                submit_btn.click()
                time.sleep(5)
                break
            except NoSuchElementException:
                continue

        return _extract_value_from_page(driver)

    except Exception as e:
        logger.debug(f"Form-based lookup failed: {e}")
        return None


def _try_direct_url_lookup(
    driver: webdriver.Chrome,
    year: int,
    make: str,
    model: str,
) -> dict | None:
    """Try to construct a direct URL to the car valuation page."""
    url_patterns = [
        f"https://www.drive.com.au/cars-for-sale/whats-my-car-worth/{make.lower()}/{model.lower()}/{year}/",
        f"https://www.drive.com.au/cars-for-sale/whats-my-car-worth/?make={make}&model={model}&year={year}",
        f"https://www.drive.com.au/cars-for-sale/{make.lower()}/{model.lower()}/{year}/",
    ]

    for url in url_patterns:
        try:
            driver.get(url)
            time.sleep(3)

            # Check if we got a valid page (not a 404)
            if "not found" in driver.title.lower() or "404" in driver.title:
                continue

            result = _extract_value_from_page(driver)
            if result:
                return result
        except Exception:
            continue

    return None


def _extract_value_from_page(driver: webdriver.Chrome) -> dict | None:
    """Extract car valuation data from the current page."""
    try:
        page_text = driver.find_element(By.TAG_NAME, "body").text
        current_url = driver.current_url

        # Look for price patterns in the page
        # Common formats: "$25,000", "$25,000 - $30,000", "From $25,000"
        price_pattern = re.findall(
            r"\$[\d,]+(?:\.\d{2})?", page_text
        )

        if not price_pattern:
            return None

        # Parse all found prices
        prices = []
        for p in price_pattern:
            val = float(re.sub(r"[^\d.]", "", p))
            if 1000 < val < 500000:  # Reasonable car price range
                prices.append(val)

        if not prices:
            return None

        # Look for a range pattern
        range_match = re.search(
            r"\$([\d,]+)\s*(?:-|to)\s*\$([\d,]+)", page_text
        )

        if range_match:
            low = float(re.sub(r"[^\d.]", "", range_match.group(1)))
            high = float(re.sub(r"[^\d.]", "", range_match.group(2)))
            avg_value = (low + high) / 2
            return {
                "value": avg_value,
                "value_url": current_url,
                "value_range_low": low,
                "value_range_high": high,
            }

        # Use the median price found
        prices.sort()
        median_price = prices[len(prices) // 2]
        return {
            "value": median_price,
            "value_url": current_url,
            "value_range_low": prices[0] if len(prices) > 1 else median_price,
            "value_range_high": prices[-1] if len(prices) > 1 else median_price,
        }

    except Exception as e:
        logger.debug(f"Error extracting value from page: {e}")
        return None


def _select_best_match(select: Select, target: str):
    """Select the best matching option from a Select element."""
    target_lower = target.lower()
    options = select.options

    # Try exact match first
    for opt in options:
        if opt.text.strip().lower() == target_lower:
            select.select_by_visible_text(opt.text.strip())
            return

    # Try contains match
    for opt in options:
        if target_lower in opt.text.strip().lower():
            select.select_by_visible_text(opt.text.strip())
            return

    # Try partial match (first word)
    for opt in options:
        if opt.text.strip().lower().startswith(target_lower[:3]):
            select.select_by_visible_text(opt.text.strip())
            return


def _click_dropdown_option(driver: webdriver.Chrome, target: str):
    """Click a dropdown option matching the target text."""
    target_lower = target.lower()
    try:
        options = driver.find_elements(
            By.XPATH,
            f"//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            f"'abcdefghijklmnopqrstuvwxyz'), '{target_lower}')]",
        )
        for opt in options:
            if opt.is_displayed():
                opt.click()
                return
    except Exception:
        pass
