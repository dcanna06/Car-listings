#!/usr/bin/env python3
"""Car Auction Price Monitor - Main orchestrator.

Monitors Grays.com car auctions and alerts via email when an auction price
is below the recommended market value in the last 10 minutes of bidding.

Usage:
    python monitor.py              # Run continuous monitoring
    python monitor.py --once       # Run a single check and exit
    python monitor.py --test-email # Send a test email and exit
"""

import argparse
import logging
import signal
import sys
import time
from datetime import datetime

import schedule

import config
from grays_scraper import AuctionListing, create_driver, scrape_listings
from value_lookup import lookup_car_value
from emailer import send_alert

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("monitor")

# Track which listings we've already alerted on to avoid duplicates
alerted_lots: set[str] = set()


def check_auctions():
    """Main monitoring cycle: scrape listings, check values, send alerts."""
    logger.info("=" * 60)
    logger.info("Starting auction check cycle...")
    logger.info(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    driver = None
    try:
        driver = create_driver()
        listings = scrape_listings(driver)

        if not listings:
            logger.info("No active car auction listings found.")
            return

        # Filter to listings in the alert window (last N minutes)
        alert_candidates = [
            listing
            for listing in listings
            if listing.is_in_alert_window and listing.lot_url not in alerted_lots
        ]

        if not alert_candidates:
            # Log how many listings exist and their time status
            active = [l for l in listings if l.minutes_remaining > 0]
            near = [
                l
                for l in active
                if l.minutes_remaining <= config.ALERT_WINDOW_MINUTES * 2
            ]
            logger.info(
                f"{len(active)} active listings, {len(near)} approaching "
                f"alert window ({config.ALERT_WINDOW_MINUTES} min), "
                f"0 in alert window"
            )
            return

        logger.info(
            f"{len(alert_candidates)} listing(s) in alert window "
            f"(last {config.ALERT_WINDOW_MINUTES} minutes)"
        )

        for listing in alert_candidates:
            process_listing(driver, listing)

    except Exception as e:
        logger.error(f"Error during auction check: {e}", exc_info=True)
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass

    logger.info("Auction check cycle complete.")
    logger.info("=" * 60)


def process_listing(driver, listing: AuctionListing):
    """Process a single listing: look up value and send alert if warranted."""
    logger.info(
        f"Processing: {listing.title} | "
        f"Price: ${listing.current_price:,.0f} | "
        f"Minutes left: {listing.minutes_remaining:.0f}"
    )

    if listing.current_price <= 0:
        logger.warning(f"  Skipping - could not determine auction price")
        return

    if not listing.make or not listing.model or not listing.year:
        logger.warning(
            f"  Skipping - could not parse car details from title: "
            f"year={listing.year}, make={listing.make}, model={listing.model}"
        )
        return

    # Look up the recommended value
    value_result = lookup_car_value(
        driver,
        year=listing.year,
        make=listing.make,
        model=listing.model,
    )

    if not value_result:
        logger.warning(
            f"  Could not find recommended value for "
            f"{listing.year} {listing.make} {listing.model}"
        )
        return

    recommended_value = value_result["value"]
    logger.info(
        f"  Recommended value: ${recommended_value:,.0f} | "
        f"Auction price: ${listing.current_price:,.0f}"
    )

    # Compare: alert if auction price is below recommended value
    if listing.current_price < recommended_value:
        savings = recommended_value - listing.current_price
        logger.info(
            f"  DEAL FOUND! ${savings:,.0f} below recommended value!"
        )

        sent = send_alert(
            car_title=listing.title,
            auction_price=listing.current_price,
            recommended_value=recommended_value,
            auction_url=listing.lot_url,
            value_url=value_result["value_url"],
            value_range_low=value_result.get("value_range_low"),
            value_range_high=value_result.get("value_range_high"),
            minutes_remaining=listing.minutes_remaining,
        )

        if sent:
            alerted_lots.add(listing.lot_url)
            logger.info(f"  Alert sent for: {listing.title}")
        else:
            logger.warning(f"  Alert could not be sent for: {listing.title}")
    else:
        over = listing.current_price - recommended_value
        logger.info(
            f"  No deal - auction price is ${over:,.0f} above recommended value"
        )


def send_test_email():
    """Send a test email to verify email configuration works."""
    logger.info("Sending test email...")
    sent = send_alert(
        car_title="TEST - 2023 Toyota Camry SL Sedan",
        auction_price=25000,
        recommended_value=32000,
        auction_url="https://www.grays.com/lot/test-listing",
        value_url="https://www.drive.com.au/cars-for-sale/whats-my-car-worth/",
        value_range_low=30000,
        value_range_high=34000,
        minutes_remaining=8,
    )
    if sent:
        logger.info(f"Test email sent successfully to {config.ALERT_RECIPIENT}")
    else:
        logger.error("Test email failed. Check your SMTP configuration.")
    return sent


def run_continuous():
    """Run the monitor continuously on a schedule."""
    logger.info("Car Auction Price Monitor started")
    logger.info(f"  Check interval: {config.CHECK_INTERVAL_SECONDS}s")
    logger.info(f"  Alert window: last {config.ALERT_WINDOW_MINUTES} minutes")
    logger.info(f"  Alert recipient: {config.ALERT_RECIPIENT}")
    logger.info(f"  Headless browser: {config.HEADLESS}")
    logger.info("")

    # Run immediately on start
    check_auctions()

    # Schedule recurring checks
    schedule.every(config.CHECK_INTERVAL_SECONDS).seconds.do(check_auctions)

    # Graceful shutdown
    def signal_handler(sig, frame):
        logger.info("\nShutting down monitor...")
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    while True:
        schedule.run_pending()
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(
        description="Monitor Grays car auctions and alert on deals"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single check and exit",
    )
    parser.add_argument(
        "--test-email",
        action="store_true",
        help="Send a test email to verify configuration",
    )
    args = parser.parse_args()

    if args.test_email:
        send_test_email()
    elif args.once:
        check_auctions()
    else:
        run_continuous()


if __name__ == "__main__":
    main()
