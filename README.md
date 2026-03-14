# Car Auction Price Monitor

Monitors car auctions on [Grays.com](https://www.grays.com) and sends email alerts when an auction price is below the recommended market value from [drive.com.au](https://www.drive.com.au/cars-for-sale/whats-my-car-worth/) during the last 10 minutes of bidding.

## How It Works

1. **Scrapes** active car auction listings from Grays.com
2. **Tracks** auction end times and identifies listings in their final 10 minutes
3. **Looks up** the recommended market value on drive.com.au for cars approaching auction end
4. **Compares** the current auction price against the recommended value
5. **Alerts** you via email if the auction price is below market value, with links to both the auction and valuation

## Setup

### Prerequisites

- Python 3.11+
- Google Chrome browser installed
- Gmail account (for sending alerts)

### Installation

```bash
pip install -r requirements.txt
```

### Configuration

1. Copy the example environment file:
   ```bash
   cp .env.example .env
   ```

2. Edit `.env` with your settings:
   ```
   SMTP_USERNAME=your-gmail@gmail.com
   SMTP_PASSWORD=your-app-password
   ALERT_RECIPIENT=davecannalonga@gmail.com
   ```

3. **Gmail App Password**: You need to create an App Password for Gmail:
   - Go to https://myaccount.google.com/apppasswords
   - Generate a new app password for "Mail"
   - Use this password as `SMTP_PASSWORD`

## Usage

### Continuous Monitoring (default)
```bash
python monitor.py
```
Checks every 60 seconds (configurable via `CHECK_INTERVAL_SECONDS`).

### Single Check
```bash
python monitor.py --once
```

### Test Email
```bash
python monitor.py --test-email
```

## Configuration Options

| Variable | Default | Description |
|---|---|---|
| `SMTP_SERVER` | smtp.gmail.com | SMTP server |
| `SMTP_PORT` | 587 | SMTP port |
| `SMTP_USERNAME` | | Your email address |
| `SMTP_PASSWORD` | | Your email app password |
| `ALERT_RECIPIENT` | davecannalonga@gmail.com | Where to send alerts |
| `CHECK_INTERVAL_SECONDS` | 60 | How often to check (seconds) |
| `ALERT_WINDOW_MINUTES` | 10 | Alert within last N minutes |
| `HEADLESS` | true | Run browser in headless mode |
| `PAGE_LOAD_TIMEOUT` | 30 | Page load timeout (seconds) |

## Project Structure

```
Car-listings/
├── monitor.py          # Main orchestrator - run this
├── grays_scraper.py    # Scrapes Grays.com auction listings
├── value_lookup.py     # Looks up car values on drive.com.au
├── emailer.py          # Sends email alerts
├── config.py           # Configuration from environment
├── requirements.txt    # Python dependencies
├── .env.example        # Example environment configuration
└── .gitignore
```
