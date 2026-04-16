#!/usr/bin/env python3
"""
Market Hours Utilities
======================
Tracks market hours, trading sessions, and holiday schedules.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import Enum
from typing import ClassVar
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# F011: US equity session times are defined in ET; callers (including tests)
# may pass either a naive datetime (treated as ET, for backward compatibility)
# or a timezone-aware datetime (converted to ET before extracting time-of-day).
_ET = ZoneInfo("US/Eastern")


def _as_et_time(dt: datetime) -> time:
    """Return ET time-of-day from `dt`.

    Naive datetimes are treated as ET (preserves test fixtures that pass
    `datetime(2024, 1, 2, 9, 30)`). Aware datetimes are converted to ET
    first so that `datetime.now(tz=UTC)` callers -- which is every
    production path -- compare against the correct session windows.
    """
    if dt.tzinfo is not None:
        return dt.astimezone(_ET).time()
    return dt.time()


class MarketSession(Enum):
    """Trading session types."""

    PRE_MARKET = "pre_market"  # 4:00 - 9:30 AM ET
    MARKET_OPEN = "market_open"  # 9:30 - 9:45 AM ET (avoid)
    REGULAR = "regular"  # 9:45 AM - 3:45 PM ET
    MARKET_CLOSE = "market_close"  # 3:45 - 4:00 PM ET (avoid)
    AFTER_HOURS = "after_hours"  # 4:00 - 8:00 PM ET
    CLOSED = "closed"


class MarketType(Enum):
    """Types of markets."""

    US_EQUITY = "us_equity"
    CRYPTO = "crypto"
    FOREX = "forex"
    FUTURES = "futures"
    EUROPE = "europe"


@dataclass
class TradingSession:
    """Represents a trading session."""

    session_type: MarketSession
    start: time
    end: time
    is_tradeable: bool
    liquidity: str  # "high", "medium", "low"
    spread_multiplier: float  # Expected spread increase vs regular hours


@dataclass
class MarketStatus:
    """Current market status."""

    market_type: MarketType
    is_open: bool
    current_session: MarketSession
    next_open: datetime | None
    next_close: datetime | None
    is_holiday: bool
    holiday_name: str | None
    trading_allowed: bool
    reason: str
    liquidity: str
    spread_multiplier: float


class MarketHours:
    """
    Manages market hours and trading windows.
    """

    # US Market holidays (2024-2026)
    US_HOLIDAYS: ClassVar[dict[datetime, str]] = {
        # 2024
        datetime(2024, 1, 1, tzinfo=UTC): "New Year's Day",
        datetime(2024, 1, 15, tzinfo=UTC): "MLK Day",
        datetime(2024, 2, 19, tzinfo=UTC): "Presidents Day",
        datetime(2024, 3, 29, tzinfo=UTC): "Good Friday",
        datetime(2024, 5, 27, tzinfo=UTC): "Memorial Day",
        datetime(2024, 6, 19, tzinfo=UTC): "Juneteenth",
        datetime(2024, 7, 4, tzinfo=UTC): "Independence Day",
        datetime(2024, 9, 2, tzinfo=UTC): "Labor Day",
        datetime(2024, 11, 28, tzinfo=UTC): "Thanksgiving",
        datetime(2024, 12, 25, tzinfo=UTC): "Christmas",
        # 2025
        datetime(2025, 1, 1, tzinfo=UTC): "New Year's Day",
        datetime(2025, 1, 20, tzinfo=UTC): "MLK Day",
        datetime(2025, 2, 17, tzinfo=UTC): "Presidents Day",
        datetime(2025, 4, 18, tzinfo=UTC): "Good Friday",
        datetime(2025, 5, 26, tzinfo=UTC): "Memorial Day",
        datetime(2025, 6, 19, tzinfo=UTC): "Juneteenth",
        datetime(2025, 7, 4, tzinfo=UTC): "Independence Day",
        datetime(2025, 9, 1, tzinfo=UTC): "Labor Day",
        datetime(2025, 11, 27, tzinfo=UTC): "Thanksgiving",
        datetime(2025, 12, 25, tzinfo=UTC): "Christmas",
        # 2026
        datetime(2026, 1, 1, tzinfo=UTC): "New Year's Day",
        datetime(2026, 1, 19, tzinfo=UTC): "MLK Day",
        datetime(2026, 2, 16, tzinfo=UTC): "Presidents Day",
        datetime(2026, 4, 3, tzinfo=UTC): "Good Friday",
        datetime(2026, 5, 25, tzinfo=UTC): "Memorial Day",
        datetime(2026, 6, 19, tzinfo=UTC): "Juneteenth",
        datetime(2026, 7, 3, tzinfo=UTC): "Independence Day (observed)",  # July 4 is Saturday
        datetime(2026, 9, 7, tzinfo=UTC): "Labor Day",
        datetime(2026, 11, 26, tzinfo=UTC): "Thanksgiving",
        datetime(2026, 12, 25, tzinfo=UTC): "Christmas",
    }

    # Early close days (1:00 PM ET close)
    US_EARLY_CLOSE: ClassVar[dict[datetime, str]] = {
        datetime(2024, 7, 3, tzinfo=UTC): "Day before Independence Day",
        datetime(2024, 11, 29, tzinfo=UTC): "Day after Thanksgiving",
        datetime(2024, 12, 24, tzinfo=UTC): "Christmas Eve",
        datetime(2025, 7, 3, tzinfo=UTC): "Day before Independence Day",
        datetime(2025, 11, 28, tzinfo=UTC): "Day after Thanksgiving",
        datetime(2025, 12, 24, tzinfo=UTC): "Christmas Eve",
        # 2026: July 4 is Saturday, so July 3 is a full holiday (see above)
        datetime(2026, 11, 27, tzinfo=UTC): "Day after Thanksgiving",
        datetime(2026, 12, 24, tzinfo=UTC): "Christmas Eve",
    }

    # US Equity sessions
    US_SESSIONS: ClassVar[list[TradingSession]] = [
        TradingSession(MarketSession.PRE_MARKET, time(4, 0), time(9, 30), True, "low", 2.0),
        TradingSession(MarketSession.MARKET_OPEN, time(9, 30), time(9, 45), False, "high", 1.5),
        TradingSession(MarketSession.REGULAR, time(9, 45), time(15, 45), True, "high", 1.0),
        TradingSession(MarketSession.MARKET_CLOSE, time(15, 45), time(16, 0), False, "high", 1.5),
        TradingSession(MarketSession.AFTER_HOURS, time(16, 0), time(20, 0), True, "low", 2.0),
    ]

    def __init__(self, timezone_offset: int = -5):
        """
        Initialize market hours.

        Args:
            timezone_offset: Hours offset from UTC (default -5 for ET)
        """
        self.timezone_offset = timezone_offset

    def is_us_holiday(self, date: datetime) -> tuple[bool, str | None]:
        """Check if date is a US market holiday."""
        date_only = datetime(date.year, date.month, date.day, tzinfo=UTC)
        if date_only in self.US_HOLIDAYS:
            return True, self.US_HOLIDAYS[date_only]
        return False, None

    def is_early_close(self, date: datetime) -> tuple[bool, str | None]:
        """Check if date is an early close day."""
        date_only = datetime(date.year, date.month, date.day, tzinfo=UTC)
        if date_only in self.US_EARLY_CLOSE:
            return True, self.US_EARLY_CLOSE[date_only]
        return False, None

    def get_current_session(
        self,
        _market_type: MarketType = MarketType.US_EQUITY,
        now: datetime | None = None,
    ) -> TradingSession:
        """
        Get the current trading session.

        Args:
            market_type: Type of market
            now: Current time (defaults to now)

        Returns:
            Current TradingSession
        """
        if now is None:
            now = datetime.now(tz=UTC)

        # F011: US_SESSIONS are ET times; compare against ET time-of-day.
        current_time = _as_et_time(now)

        for session in self.US_SESSIONS:
            if session.start <= current_time < session.end:
                return session

        # Outside all sessions
        return TradingSession(MarketSession.CLOSED, time(0, 0), time(0, 0), False, "none", 0)

    def get_market_status(
        self,
        market_type: MarketType = MarketType.US_EQUITY,
        now: datetime | None = None,
    ) -> MarketStatus:
        """
        Get comprehensive market status.

        Args:
            market_type: Type of market
            now: Current time

        Returns:
            MarketStatus with all relevant info
        """
        if now is None:
            now = datetime.now(tz=UTC)

        # Handle 24/7 markets
        if market_type == MarketType.CRYPTO:
            return MarketStatus(
                market_type=market_type,
                is_open=True,
                current_session=MarketSession.REGULAR,
                next_open=None,
                next_close=None,
                is_holiday=False,
                holiday_name=None,
                trading_allowed=True,
                reason="Crypto markets are 24/7",
                liquidity="high",
                spread_multiplier=1.0,
            )

        # Check for weekend
        if now.weekday() >= 5:
            # Calculate next Monday
            days_until_monday = 7 - now.weekday()
            next_monday = now + timedelta(days=days_until_monday)
            next_open = datetime.combine(next_monday.date(), time(9, 30), tzinfo=UTC)
            return MarketStatus(
                market_type=market_type,
                is_open=False,
                current_session=MarketSession.CLOSED,
                next_open=next_open,
                next_close=None,
                is_holiday=False,
                holiday_name=None,
                trading_allowed=False,
                reason="Weekend - markets closed",
                liquidity="none",
                spread_multiplier=0,
            )

        # Check for holiday
        is_holiday, holiday_name = self.is_us_holiday(now)
        if is_holiday:
            # Find next trading day
            next_day = now + timedelta(days=1)
            while next_day.weekday() >= 5 or self.is_us_holiday(next_day)[0]:
                next_day += timedelta(days=1)
            next_open = datetime.combine(next_day.date(), time(9, 30), tzinfo=UTC)

            return MarketStatus(
                market_type=market_type,
                is_open=False,
                current_session=MarketSession.CLOSED,
                next_open=next_open,
                next_close=None,
                is_holiday=True,
                holiday_name=holiday_name,
                trading_allowed=False,
                reason=f"Holiday: {holiday_name}",
                liquidity="none",
                spread_multiplier=0,
            )

        # Get current session
        session = self.get_current_session(market_type, now)

        # Check early close
        is_early, _early_reason = self.is_early_close(now)
        close_time = time(13, 0) if is_early else time(16, 0)

        # Calculate next open/close
        next_open_val: datetime | None = None
        next_close: datetime | None = None
        # F011: session boundary comparisons use ET time-of-day
        now_et_time = _as_et_time(now)
        if session.session_type == MarketSession.CLOSED:
            if now_et_time < time(4, 0):
                # Before pre-market
                next_open_val = datetime.combine(now.date(), time(4, 0), tzinfo=UTC)
            else:
                # After hours ended
                next_day = now + timedelta(days=1)
                while next_day.weekday() >= 5 or self.is_us_holiday(next_day)[0]:
                    next_day += timedelta(days=1)
                next_open_val = datetime.combine(next_day.date(), time(4, 0), tzinfo=UTC)
        else:
            next_close = datetime.combine(now.date(), close_time, tzinfo=UTC)

        is_open = session.session_type != MarketSession.CLOSED

        # Determine if trading is allowed
        trading_allowed = session.is_tradeable
        reason = f"Session: {session.session_type.value}"
        if not trading_allowed:
            if session.session_type == MarketSession.MARKET_OPEN:
                reason = "First 15 minutes - high volatility, avoid trading"
            elif session.session_type == MarketSession.MARKET_CLOSE:
                reason = "Last 15 minutes - high volatility, avoid trading"
            elif session.session_type == MarketSession.CLOSED:
                reason = "Market is closed"

        return MarketStatus(
            market_type=market_type,
            is_open=is_open,
            current_session=session.session_type,
            next_open=next_open_val,
            next_close=next_close,
            is_holiday=False,
            holiday_name=None,
            trading_allowed=trading_allowed,
            reason=reason,
            liquidity=session.liquidity,
            spread_multiplier=session.spread_multiplier,
        )

    def should_trade(self, symbol: str, now: datetime | None = None) -> tuple[bool, str]:
        """
        Quick check if trading is allowed for a symbol.

        Args:
            symbol: Trading symbol
            now: Current time

        Returns:
            Tuple of (is_allowed, reason)
        """
        # Determine market type from symbol
        if symbol.endswith("-USD") or symbol in ["BTC", "ETH", "SOL"]:
            market_type = MarketType.CRYPTO
        elif symbol.startswith(("EUR", "USD")) or symbol.endswith("JPY"):
            market_type = MarketType.FOREX
        else:
            market_type = MarketType.US_EQUITY

        status = self.get_market_status(market_type, now)
        return status.trading_allowed, status.reason

    def get_next_trading_window(
        self,
        market_type: MarketType = MarketType.US_EQUITY,
        now: datetime | None = None,
    ) -> tuple[datetime, datetime]:
        """
        Get the next regular trading window.

        Args:
            market_type: Type of market
            now: Current time

        Returns:
            Tuple of (window_start, window_end)
        """
        if now is None:
            now = datetime.now(tz=UTC)

        if market_type == MarketType.CRYPTO:
            # Always in a trading window
            return now, now + timedelta(hours=24)

        # Find next regular session
        current_date = now.date()
        for days_ahead in range(8):  # Check next 7 days
            check_date = current_date + timedelta(days=days_ahead)
            check_dt = datetime.combine(check_date, time(9, 45))

            # Skip weekends
            if check_dt.weekday() >= 5:
                continue

            # Skip holidays
            if self.is_us_holiday(check_dt)[0]:
                continue

            # Found a trading day
            start = datetime.combine(check_date, time(9, 45))
            is_early, _ = self.is_early_close(check_dt)
            end_time = time(13, 0) if is_early else time(15, 45)
            end = datetime.combine(check_date, end_time)

            if days_ahead == 0 and now.time() < end_time:
                # Today and still before end
                if now.time() >= time(9, 45):
                    start = now
                return start, end

            if days_ahead == 0 and now.time() >= end_time:
                # Today but past end, continue to next day
                continue

            return start, end

        # Fallback (shouldn't happen)
        return now + timedelta(days=1), now + timedelta(days=1, hours=6)

    def time_until_open(
        self,
        market_type: MarketType = MarketType.US_EQUITY,
        now: datetime | None = None,
    ) -> timedelta | None:
        """
        Get time until market opens.

        Returns None if already open.
        """
        status = self.get_market_status(market_type, now)
        if status.is_open:
            return None
        if status.next_open:
            if now is None:
                now = datetime.now(tz=UTC)
            elif now.tzinfo is None:
                now = now.replace(tzinfo=UTC)
            return status.next_open - now
        return None


def get_market_status(symbol: str = "SPY") -> MarketStatus:
    """Quick function to get market status."""
    hours = MarketHours()

    if symbol.endswith("-USD") or symbol in ["BTC", "ETH", "SOL", "DOGE"]:
        market_type = MarketType.CRYPTO
    else:
        market_type = MarketType.US_EQUITY

    return hours.get_market_status(market_type)


def is_market_open(symbol: str = "SPY") -> bool:
    """Quick check if market is open."""
    return get_market_status(symbol).is_open


def can_trade_now(symbol: str = "SPY") -> tuple[bool, str]:
    """Quick check if trading is allowed."""
    hours = MarketHours()
    return hours.should_trade(symbol)


if __name__ == "__main__":
    print("Market Hours Test")
    print("=" * 50)

    hours = MarketHours()

    # Test US Equity
    print("\nUS Equity Status:")
    status = hours.get_market_status(MarketType.US_EQUITY)
    print(f"  Is Open: {status.is_open}")
    print(f"  Session: {status.current_session.value}")
    print(f"  Trading Allowed: {status.trading_allowed}")
    print(f"  Reason: {status.reason}")
    print(f"  Liquidity: {status.liquidity}")
    if status.next_open:
        print(f"  Next Open: {status.next_open}")
    if status.next_close:
        print(f"  Next Close: {status.next_close}")

    # Test Crypto
    print("\nCrypto Status:")
    status = hours.get_market_status(MarketType.CRYPTO)
    print(f"  Is Open: {status.is_open}")
    print(f"  Trading Allowed: {status.trading_allowed}")

    # Test specific times
    print("\nNext Trading Window:")
    start, end = hours.get_next_trading_window()
    print(f"  Start: {start}")
    print(f"  End: {end}")

    # Test should_trade
    print("\nShould Trade Tests:")
    for symbol in ["SPY", "BTC-USD", "AAPL"]:
        can_trade, reason = hours.should_trade(symbol)
        print(f"  {symbol}: {can_trade} - {reason}")
