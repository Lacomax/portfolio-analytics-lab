#!/usr/bin/env python3
"""
Trading Calendar v2.0
=====================
Simplified calendar checks for the Tradebot v2.0.
Wraps the main EventCalendar with easy-to-use functions.

Key checks:
- FOMC days (no trading)
- CPI/NFP days (wait until after release)
- Earnings (avoid 3 days before)
- Dangerous hours (opening, closing, lunch)
"""

from datetime import datetime, timedelta, time
from typing import Tuple, Optional, List
from dataclasses import dataclass
import logging

try:
    import pytz
    ET = pytz.timezone('US/Eastern')
except ImportError:
    ET = None

logger = logging.getLogger(__name__)


@dataclass
class TradingWindow:
    """Result of trading window check"""
    can_trade: bool
    reason: str
    next_safe_time: Optional[datetime]
    warnings: List[str]


# FOMC Dates 2025-2026
FOMC_DATES = [
    # 2025
    datetime(2025, 1, 29), datetime(2025, 3, 19), datetime(2025, 5, 7),
    datetime(2025, 6, 18), datetime(2025, 7, 30), datetime(2025, 9, 17),
    datetime(2025, 11, 5), datetime(2025, 12, 17),
    # 2026
    datetime(2026, 1, 28), datetime(2026, 3, 18), datetime(2026, 5, 6),
    datetime(2026, 6, 17), datetime(2026, 7, 29), datetime(2026, 9, 16),
    datetime(2026, 11, 4), datetime(2026, 12, 16),
]


class TradingCalendar:
    """
    Simplified trading calendar for v2.0.

    Provides quick checks for safe trading windows.
    """

    def __init__(self):
        self.earnings_cache = {}
        self.cache_duration = timedelta(hours=24)

    def is_fomc_day(self, date: datetime = None) -> bool:
        """Check if today is FOMC day."""
        date = date or datetime.now()
        return any(f.date() == date.date() for f in FOMC_DATES)

    def is_cpi_day(self, date: datetime = None) -> bool:
        """Check if today is CPI release day (2nd Tuesday of month)."""
        date = date or datetime.now()
        # Find 2nd Tuesday of the month
        first_day = date.replace(day=1)
        days_until_tue = (1 - first_day.weekday()) % 7
        first_tue = first_day + timedelta(days=days_until_tue)
        second_tue = first_tue + timedelta(days=7)
        return date.date() == second_tue.date()

    def is_nfp_day(self, date: datetime = None) -> bool:
        """Check if today is NFP day (first Friday of month)."""
        date = date or datetime.now()
        first_day = date.replace(day=1)
        days_until_fri = (4 - first_day.weekday()) % 7
        first_fri = first_day + timedelta(days=days_until_fri)
        return date.date() == first_fri.date()

    def get_earnings_date(self, symbol: str) -> Optional[datetime]:
        """Get next earnings date for symbol."""
        # Check cache
        if symbol in self.earnings_cache:
            cache_time, earnings = self.earnings_cache[symbol]
            if datetime.now() - cache_time < self.cache_duration:
                return earnings

        try:
            import yfinance as yf
            ticker = yf.Ticker(symbol)
            cal = ticker.calendar
            if cal is not None and not cal.empty:
                if 'Earnings Date' in cal.columns:
                    ed = cal['Earnings Date'].iloc[0]
                    if isinstance(ed, str):
                        ed = datetime.fromisoformat(ed)
                    self.earnings_cache[symbol] = (datetime.now(), ed)
                    return ed
        except Exception as e:
            logger.debug(f"Could not get earnings for {symbol}: {e}")

        self.earnings_cache[symbol] = (datetime.now(), None)
        return None

    def is_near_earnings(self, symbol: str, days_buffer: int = 3) -> Tuple[bool, Optional[datetime]]:
        """Check if symbol is within days_buffer of earnings."""
        if symbol.endswith('-USD'):  # Crypto has no earnings
            return False, None

        earnings = self.get_earnings_date(symbol)
        if not earnings:
            return False, None

        days_until = (earnings - datetime.now()).days
        return -1 <= days_until <= days_buffer, earnings

    def is_market_open(self, dt: datetime = None) -> bool:
        """Check if US stock market is open (uses ET timezone)."""
        if ET:
            # Convert to US/Eastern time
            now_et = datetime.now(ET)
            if dt:
                if dt.tzinfo is None:
                    dt = ET.localize(dt)
                now_et = dt.astimezone(ET)
        else:
            now_et = dt or datetime.now()

        if now_et.weekday() >= 5:  # Weekend
            return False
        t = now_et.time()
        return time(9, 30) <= t < time(16, 0)

    def is_dangerous_hour(self, dt: datetime = None) -> Tuple[bool, str]:
        """
        Check for dangerous trading hours.

        Returns: (is_dangerous, reason)
        """
        dt = dt or datetime.now()
        t = dt.time()
        weekday = dt.weekday()

        # Opening 30 min
        if time(9, 30) <= t < time(10, 0):
            return True, "Opening volatility (9:30-10:00)"

        # Lunch hour
        if time(12, 0) <= t < time(13, 0):
            return True, "Lunch hour - low liquidity"

        # Last 15 min
        if time(15, 45) <= t < time(16, 0):
            return True, "Closing volatility (15:45-16:00)"

        # Friday afternoon
        if weekday == 4 and t >= time(14, 0):
            return True, "Friday afternoon - weekend risk"

        return False, "OK"

    def is_safe_to_trade(
        self,
        symbol: str,
        asset_type: str = "stocks"
    ) -> TradingWindow:
        """
        Comprehensive check: is it safe to trade now?

        Args:
            symbol: Symbol to check
            asset_type: 'stocks' or 'crypto'

        Returns:
            TradingWindow with all info
        """
        now = datetime.now()
        warnings = []
        can_trade = True
        reason = "OK"
        next_safe = None

        # Stocks-specific checks
        if asset_type == "stocks":
            # Market hours
            if not self.is_market_open():
                can_trade = False
                reason = "Market closed"
                next_day = now + timedelta(days=1)
                while next_day.weekday() >= 5:
                    next_day += timedelta(days=1)
                next_safe = next_day.replace(hour=10, minute=0, second=0)

            # Dangerous hours - BLOCK trading during volatile periods
            dangerous, danger_reason = self.is_dangerous_hour()
            if dangerous:
                can_trade = False
                reason = danger_reason
                # Calculate next safe time
                now_et = datetime.now(ET) if ET else datetime.now()
                t = now_et.time()
                if time(9, 30) <= t < time(10, 0):
                    next_safe = now_et.replace(hour=10, minute=0, second=0)
                elif time(12, 0) <= t < time(13, 0):
                    next_safe = now_et.replace(hour=13, minute=0, second=0)
                elif time(15, 45) <= t < time(16, 0):
                    # Next safe is tomorrow 10:00
                    next_day = now_et + timedelta(days=1)
                    while next_day.weekday() >= 5:
                        next_day += timedelta(days=1)
                    next_safe = next_day.replace(hour=10, minute=0, second=0)
                elif now_et.weekday() == 4 and t >= time(14, 0):
                    # Friday afternoon - next safe is Monday 10:00
                    next_safe = now_et + timedelta(days=3 - now_et.weekday() % 7)
                    next_safe = next_safe.replace(hour=10, minute=0, second=0)

        # FOMC (blocks all trading)
        if self.is_fomc_day():
            can_trade = False
            reason = "FOMC day - extreme volatility"
            next_safe = (now + timedelta(days=1)).replace(hour=10, minute=0)

        # CPI (wait until after 10:00)
        if self.is_cpi_day() and now.hour < 10:
            warnings.append("CPI release at 8:30 AM")
            if now.hour < 9:
                can_trade = False
                reason = "Awaiting CPI release"
                next_safe = now.replace(hour=10, minute=0, second=0)

        # NFP (wait until after 10:00)
        if self.is_nfp_day() and now.hour < 10:
            warnings.append("NFP release at 8:30 AM")
            if now.hour < 9:
                can_trade = False
                reason = "Awaiting NFP release"
                next_safe = now.replace(hour=10, minute=0, second=0)

        # Earnings check (stocks only)
        if asset_type == "stocks" and not symbol.endswith('-USD'):
            near_earnings, earnings_date = self.is_near_earnings(symbol)
            if near_earnings and earnings_date:
                days_to = (earnings_date - now).days
                if days_to >= 0:
                    can_trade = False
                    reason = f"Earnings in {days_to} days"
                    next_safe = earnings_date + timedelta(days=2)
                elif days_to >= -1:
                    can_trade = False
                    reason = "Just had earnings - wait for dust to settle"
                    next_safe = now + timedelta(days=2)

        return TradingWindow(
            can_trade=can_trade,
            reason=reason,
            next_safe_time=next_safe,
            warnings=warnings
        )

    def get_upcoming_events(self, days: int = 7) -> List[dict]:
        """Get list of upcoming macro events."""
        events = []
        now = datetime.now()
        end = now + timedelta(days=days)

        # FOMC
        for fomc in FOMC_DATES:
            if now <= fomc <= end:
                events.append({
                    "name": "FOMC Meeting",
                    "date": fomc,
                    "impact": "CRITICAL"
                })

        # CPI (2nd Tuesday)
        for month_offset in range(2):
            check_date = now + timedelta(days=month_offset * 30)
            first_day = check_date.replace(day=1)
            days_until_tue = (1 - first_day.weekday()) % 7
            second_tue = first_day + timedelta(days=days_until_tue + 7)
            if now <= second_tue <= end:
                events.append({
                    "name": "CPI Release",
                    "date": second_tue,
                    "impact": "HIGH"
                })

        # NFP (1st Friday)
        for month_offset in range(2):
            check_date = now + timedelta(days=month_offset * 30)
            first_day = check_date.replace(day=1)
            days_until_fri = (4 - first_day.weekday()) % 7
            first_fri = first_day + timedelta(days=days_until_fri)
            if now <= first_fri <= end:
                events.append({
                    "name": "NFP Release",
                    "date": first_fri,
                    "impact": "HIGH"
                })

        events.sort(key=lambda x: x['date'])
        return events


def print_calendar_status():
    """Print current calendar status."""
    cal = TradingCalendar()
    now = datetime.now()

    print("\n" + "=" * 60)
    print("TRADING CALENDAR STATUS")
    print("=" * 60)

    print(f"\nTime: {now.strftime('%Y-%m-%d %H:%M')}")
    print(f"Market Open: {cal.is_market_open()}")

    dangerous, reason = cal.is_dangerous_hour()
    print(f"Dangerous Hour: {dangerous} ({reason})")

    print(f"\nToday:")
    print(f"  FOMC: {cal.is_fomc_day()}")
    print(f"  CPI:  {cal.is_cpi_day()}")
    print(f"  NFP:  {cal.is_nfp_day()}")

    print(f"\nUpcoming Events (7 days):")
    events = cal.get_upcoming_events(7)
    for e in events:
        print(f"  {e['date'].strftime('%Y-%m-%d')}: {e['name']} ({e['impact']})")

    print(f"\nTrading Window Check:")
    for symbol in ['AAPL', 'IONQ', 'BTC-USD']:
        asset_type = 'crypto' if symbol.endswith('-USD') else 'stocks'
        window = cal.is_safe_to_trade(symbol, asset_type)
        status = "OK" if window.can_trade else "BLOCKED"
        print(f"  {symbol}: {status} - {window.reason}")

    print("=" * 60)


if __name__ == "__main__":
    print_calendar_status()
