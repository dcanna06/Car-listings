"""Email alert module for car auction price notifications."""

import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import config

logger = logging.getLogger(__name__)


def send_alert(
    car_title: str,
    auction_price: float,
    recommended_value: float,
    auction_url: str,
    value_url: str,
    value_range_low: float | None = None,
    value_range_high: float | None = None,
    minutes_remaining: float = 0,
) -> bool:
    """Send an email alert when an auction price is below recommended value.

    Returns True if the email was sent successfully.
    """
    savings = recommended_value - auction_price
    savings_pct = (savings / recommended_value) * 100 if recommended_value > 0 else 0

    subject = f"Car Deal Alert: {car_title} - ${savings:,.0f} below value!"

    value_range_text = ""
    if value_range_low and value_range_high and value_range_low != value_range_high:
        value_range_text = (
            f"Recommended Value Range: ${value_range_low:,.0f} - "
            f"${value_range_high:,.0f}\n"
        )

    body_text = f"""Car Auction Price Alert

A car on Grays auction is currently priced below its recommended market value.

Car: {car_title}
Current Auction Price: ${auction_price:,.0f}
Recommended Value: ${recommended_value:,.0f}
{value_range_text}Potential Savings: ${savings:,.0f} ({savings_pct:.1f}% below market)
Time Remaining: {minutes_remaining:.0f} minutes

Auction Listing: {auction_url}
Value Reference: {value_url}

Act fast - this auction ends in approximately {minutes_remaining:.0f} minutes!

---
This alert was sent by the Car Auction Price Monitor.
"""

    body_html = f"""
<html>
<body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
    <div style="background-color: #2e7d32; color: white; padding: 20px; text-align: center;">
        <h1 style="margin: 0;">Car Deal Alert!</h1>
        <p style="margin: 5px 0 0 0; font-size: 18px;">{car_title}</p>
    </div>

    <div style="padding: 20px; background-color: #f5f5f5;">
        <div style="background-color: white; border-radius: 8px; padding: 20px; margin-bottom: 15px;">
            <h2 style="color: #333; margin-top: 0;">Price Comparison</h2>
            <table style="width: 100%; border-collapse: collapse;">
                <tr>
                    <td style="padding: 8px 0; color: #666;">Current Auction Price:</td>
                    <td style="padding: 8px 0; font-weight: bold; color: #d32f2f; font-size: 20px;">${auction_price:,.0f}</td>
                </tr>
                <tr>
                    <td style="padding: 8px 0; color: #666;">Recommended Value:</td>
                    <td style="padding: 8px 0; font-weight: bold; color: #333; font-size: 20px;">${recommended_value:,.0f}</td>
                </tr>
                {"<tr><td style='padding: 8px 0; color: #666;'>Value Range:</td><td style='padding: 8px 0; color: #333;'>${:,.0f} - ${:,.0f}</td></tr>".format(value_range_low, value_range_high) if value_range_low and value_range_high and value_range_low != value_range_high else ""}
                <tr style="border-top: 2px solid #2e7d32;">
                    <td style="padding: 12px 0 8px; color: #2e7d32; font-weight: bold;">Potential Savings:</td>
                    <td style="padding: 12px 0 8px; font-weight: bold; color: #2e7d32; font-size: 24px;">${savings:,.0f} ({savings_pct:.1f}%)</td>
                </tr>
            </table>
        </div>

        <div style="background-color: #fff3e0; border-radius: 8px; padding: 15px; margin-bottom: 15px; text-align: center;">
            <p style="margin: 0; color: #e65100; font-weight: bold; font-size: 18px;">
                &#9200; {minutes_remaining:.0f} minutes remaining!
            </p>
        </div>

        <div style="text-align: center; margin: 20px 0;">
            <a href="{auction_url}"
               style="display: inline-block; background-color: #2e7d32; color: white;
                      padding: 12px 30px; text-decoration: none; border-radius: 5px;
                      font-size: 16px; font-weight: bold;">
                View Auction Listing
            </a>
        </div>

        <div style="text-align: center; margin: 10px 0;">
            <a href="{value_url}"
               style="display: inline-block; background-color: #1565c0; color: white;
                      padding: 10px 25px; text-decoration: none; border-radius: 5px;
                      font-size: 14px;">
                View Value Reference
            </a>
        </div>
    </div>

    <div style="padding: 15px; text-align: center; color: #999; font-size: 12px;">
        <p>Sent by Car Auction Price Monitor</p>
    </div>
</body>
</html>
"""

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = config.SMTP_USERNAME
    msg["To"] = config.ALERT_RECIPIENT

    msg.attach(MIMEText(body_text, "plain"))
    msg.attach(MIMEText(body_html, "html"))

    try:
        if not config.SMTP_USERNAME or not config.SMTP_PASSWORD:
            logger.error(
                "SMTP credentials not configured. Set SMTP_USERNAME and "
                "SMTP_PASSWORD in your .env file."
            )
            # Still log the alert details even if email can't be sent
            logger.info(f"ALERT (email not sent): {subject}")
            logger.info(f"  Auction: {auction_url}")
            logger.info(f"  Value: {value_url}")
            return False

        with smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            server.sendmail(
                config.SMTP_USERNAME,
                config.ALERT_RECIPIENT,
                msg.as_string(),
            )

        logger.info(f"Alert email sent to {config.ALERT_RECIPIENT}: {subject}")
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "SMTP authentication failed. If using Gmail, create an App Password "
            "at https://myaccount.google.com/apppasswords"
        )
        return False
    except Exception as e:
        logger.error(f"Failed to send alert email: {e}")
        return False
