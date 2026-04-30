#!/usr/bin/env python3
"""
Trading Calendar v3.0
=====================
Multi-market calendar checks for global trading.

Supported Markets:
- US: NYSE/NASDAQ (9:30-16:00 ET)
- Europe: London, Paris, Frankfurt, Milan, Madrid (local hours)
- Asia: Tokyo, Singapore, Hong Kong (local hours)
- Emerging: India (NSE/BSE)
- Crypto: 24/7

Key checks:
- Market hours by region
- FOMC days (no trading)
- CPI/NFP days (wait until after release)
- Earnings (avoid 3 days before)
- Dangerous hours (opening, closing, lunch)
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# Load config for volatility windows
try:
    from src.config import get_config

    _cfg = get_config()
    OPENING_VOLATILITY_MINUTES = _cfg.market_hours.avoid_opening_minutes
    CLOSING_VOLATILITY_MINUTES = _cfg.market_hours.avoid_closing_minutes
except Exception as e:
    logger.warning("Config load failed for trading_calendar, using defaults: %s", e)
    OPENING_VOLATILITY_MINUTES = 30
    CLOSING_VOLATILITY_MINUTES = 30

ET = ZoneInfo("US/Eastern")
CET = ZoneInfo("Europe/Paris")  # Also covers Frankfurt, Milan, Madrid
GMT = ZoneInfo("Europe/London")
JST = ZoneInfo("Asia/Tokyo")
SGT = ZoneInfo("Asia/Singapore")
HKT = ZoneInfo("Asia/Hong_Kong")
IST = ZoneInfo("Asia/Kolkata")
KST = ZoneInfo("Asia/Seoul")
AEST = ZoneInfo("Australia/Sydney")
SAST = ZoneInfo("Africa/Johannesburg")
ART = ZoneInfo("America/Argentina/Buenos_Aires")
CLT = ZoneInfo("America/Santiago")  # Chile Standard Time
# Southeast Asia / China
ICT = ZoneInfo("Asia/Bangkok")  # Thailand (UTC+7)
WIB = ZoneInfo("Asia/Jakarta")  # Indonesia (UTC+7)
CST_CN = ZoneInfo("Asia/Shanghai")  # China Standard Time (UTC+8)
TWN = ZoneInfo("Asia/Taipei")  # Taiwan (UTC+8)
# User's local timezone (Munich, Germany)
USER_TZ = ZoneInfo("Europe/Berlin")


# Exchange holiday sets — keyed by market code from MARKET_HOURS.
# Each value is a frozenset of ``datetime.date`` representing days the
# exchange is fully closed. Built from public 2026 calendars; revisit
# annually. Used by ``TradingCalendar.is_market_open`` and
# ``should_close_for_eod`` to defer paper exits when the underlying
# exchange is shut. Without this lookup the bot evaluates the trail-stop
# against a stale tick and creates IB orphans (incident 2026-04-29).
#
# Limited to 2026 holidays from May onwards; earlier dates already past
# at the time of authoring (2026-04-30) and aren't worth populating.
# When 2027 rolls around add a new dict — do not reuse 2026 keys.
from datetime import date as _date  # noqa: E402

MARKET_HOLIDAYS_2026: dict[str, frozenset[_date]] = {
    "US": frozenset(
        {
            _date(2026, 5, 25),  # Memorial Day
            _date(2026, 6, 19),  # Juneteenth
            _date(2026, 7, 3),  # Independence Day (observed; 4th is Saturday)
            _date(2026, 9, 7),  # Labor Day
            _date(2026, 11, 26),  # Thanksgiving
            _date(2026, 12, 25),  # Christmas
        }
    ),
    "UK": frozenset(
        {
            _date(2026, 5, 4),  # Early May Bank Holiday
            _date(2026, 5, 25),  # Spring Bank Holiday
            _date(2026, 8, 31),  # Summer Bank Holiday
            _date(2026, 12, 25),  # Christmas
            _date(2026, 12, 28),  # Boxing Day (observed; 26 is Saturday)
        }
    ),
    "EU": frozenset(  # Euronext Paris/Amsterdam/Milan/Madrid + Frankfurt + Lisbon
        {
            _date(2026, 5, 1),  # Labour Day — TOMORROW for the bot
            _date(2026, 12, 24),  # Christmas Eve
            _date(2026, 12, 25),  # Christmas Day
            _date(2026, 12, 31),  # NYE
        }
    ),
    "CH": frozenset(  # Switzerland (SIX)
        {
            _date(2026, 5, 1),  # Labour Day
            _date(2026, 5, 14),  # Ascension
            _date(2026, 5, 25),  # Whit Monday
            _date(2026, 12, 24),
            _date(2026, 12, 25),
            _date(2026, 12, 31),
        }
    ),
    "NORDIC": frozenset(  # Helsinki / Oslo / Stockholm / Copenhagen
        {
            _date(2026, 5, 1),  # Labour Day
            _date(2026, 5, 14),  # Ascension Day
            _date(2026, 6, 19),  # Midsummer Eve
            _date(2026, 12, 24),
            _date(2026, 12, 25),
            _date(2026, 12, 31),
        }
    ),
    "JP": frozenset(
        {
            _date(2026, 5, 4),  # Greenery Day
            _date(2026, 5, 5),  # Children's Day
            _date(2026, 7, 20),  # Marine Day
            _date(2026, 8, 11),  # Mountain Day
            _date(2026, 9, 21),  # Respect for the Aged
            _date(2026, 9, 22),  # Autumn Equinox
            _date(2026, 11, 3),  # Culture Day
            _date(2026, 11, 23),  # Labour Thanksgiving
            _date(2026, 12, 31),
        }
    ),
    "SG": frozenset(
        {
            _date(2026, 5, 1),  # Labour Day
            _date(2026, 5, 28),  # Vesak Day
            _date(2026, 8, 9),  # National Day (Sunday in 2026)
            _date(2026, 11, 8),  # Deepavali
            _date(2026, 12, 25),
        }
    ),
    "HK": frozenset(
        {
            _date(2026, 5, 1),  # Labour Day
            _date(2026, 5, 25),  # Buddha's Birthday
            _date(2026, 7, 1),  # SAR Establishment Day
            _date(2026, 10, 1),  # National Day
            _date(2026, 12, 24),
            _date(2026, 12, 25),
        }
    ),
    "IN": frozenset(
        {
            _date(2026, 5, 1),  # Maharashtra Day
            _date(2026, 8, 15),  # Independence Day (Saturday)
            _date(2026, 10, 2),  # Gandhi Jayanti
            _date(2026, 11, 8),  # Diwali
            _date(2026, 12, 25),
        }
    ),
    "AU": frozenset(
        {
            _date(2026, 6, 8),  # King's Birthday
            _date(2026, 12, 25),
            _date(2026, 12, 28),  # Boxing Day (observed)
        }
    ),
    "ZA": frozenset(
        {
            _date(2026, 5, 1),  # Workers' Day
            _date(2026, 6, 16),  # Youth Day
            _date(2026, 8, 10),  # National Women's Day (observed)
            _date(2026, 9, 24),  # Heritage Day
            _date(2026, 12, 16),
            _date(2026, 12, 25),
        }
    ),
    "AR": frozenset(
        {
            _date(2026, 5, 1),  # Día del Trabajador
            _date(2026, 5, 25),  # Revolution Day
            _date(2026, 6, 20),  # Flag Day
            _date(2026, 7, 9),  # Independence Day
            _date(2026, 12, 25),
        }
    ),
    # Markets sharing CET / Euronext closing days
    "FI": frozenset(
        {_date(2026, 5, 1), _date(2026, 12, 24), _date(2026, 12, 25), _date(2026, 12, 31)}
    ),
    "NO": frozenset(
        {_date(2026, 5, 1), _date(2026, 12, 24), _date(2026, 12, 25), _date(2026, 12, 31)}
    ),
    "SE": frozenset(
        {_date(2026, 5, 1), _date(2026, 12, 24), _date(2026, 12, 25), _date(2026, 12, 31)}
    ),
    "DK": frozenset(
        {_date(2026, 5, 1), _date(2026, 12, 24), _date(2026, 12, 25), _date(2026, 12, 31)}
    ),
}


def _is_exchange_holiday(market: str, dt: datetime) -> bool:
    """True if the given market is on a public holiday for the given date.

    Falls back to ``False`` (assume open) for any market not listed —
    behaviour identical to pre-holiday-aware code so unknown markets do
    not regress. Crypto is filtered upstream.
    """
    holiday_set = MARKET_HOLIDAYS_2026.get(market)
    if not holiday_set:
        return False
    return dt.date() in holiday_set


@dataclass
class TradingWindow:
    """Result of trading window check"""

    can_trade: bool
    reason: str
    next_safe_time: datetime | None
    warnings: list[str]


@dataclass
class MarketHours:
    """Market trading hours"""

    open_time: time
    close_time: time
    timezone: ZoneInfo
    lunch_start: time | None = None
    lunch_end: time | None = None
    name: str = ""
    overnight: bool = False  # True if session spans midnight (open > close)


# Market hours definitions
MARKET_HOURS: dict[str, MarketHours] = {
    # US Markets
    "US": MarketHours(
        open_time=time(9, 30),
        close_time=time(16, 0),
        timezone=ET,
        lunch_start=time(12, 0),
        lunch_end=time(12, 45),
        name="NYSE/NASDAQ",
    ),
    # European Markets
    "UK": MarketHours(
        open_time=time(8, 0),
        close_time=time(16, 30),
        timezone=GMT,
        lunch_start=None,  # No lunch break
        lunch_end=None,
        name="London Stock Exchange",
    ),
    "EU": MarketHours(
        open_time=time(9, 0),
        close_time=time(17, 30),
        timezone=CET,
        lunch_start=None,  # No lunch break for major EU exchanges
        lunch_end=None,
        name="Euronext (Paris/Amsterdam/Milan/Madrid/Frankfurt)",
    ),
    # Asian Markets
    "JP": MarketHours(
        open_time=time(9, 0),
        close_time=time(15, 0),
        timezone=JST,
        lunch_start=time(11, 30),
        lunch_end=time(12, 30),
        name="Tokyo Stock Exchange",
    ),
    "SG": MarketHours(
        open_time=time(9, 0),
        close_time=time(17, 0),
        timezone=SGT,
        lunch_start=time(12, 0),
        lunch_end=time(13, 0),
        name="Singapore Exchange",
    ),
    "HK": MarketHours(
        open_time=time(9, 30),
        close_time=time(16, 0),
        timezone=HKT,
        lunch_start=time(12, 0),
        lunch_end=time(13, 0),
        name="Hong Kong Stock Exchange",
    ),
    # Emerging Markets
    "IN": MarketHours(
        open_time=time(9, 15),
        close_time=time(15, 30),
        timezone=IST,
        lunch_start=None,  # No lunch break
        lunch_end=None,
        name="NSE/BSE India",
    ),
    # South Korea
    "KR": MarketHours(
        open_time=time(9, 0),
        close_time=time(15, 30),
        timezone=KST,
        lunch_start=None,
        lunch_end=None,
        name="Korea Stock Exchange",
    ),
    # Australia
    "AU": MarketHours(
        open_time=time(10, 0),
        close_time=time(16, 0),
        timezone=AEST,
        lunch_start=None,
        lunch_end=None,
        name="ASX Australia",
    ),
    # South Africa
    "ZA": MarketHours(
        open_time=time(9, 0),
        close_time=time(17, 0),
        timezone=SAST,
        lunch_start=None,
        lunch_end=None,
        name="JSE South Africa",
    ),
    # Argentina
    "AR": MarketHours(
        open_time=time(11, 0),
        close_time=time(17, 0),
        timezone=ART,
        lunch_start=None,
        lunch_end=None,
        name="BYMA Argentina",
    ),
    # Chile
    "CL": MarketHours(
        open_time=time(9, 30),
        close_time=time(16, 0),
        timezone=CLT,
        lunch_start=None,
        lunch_end=None,
        name="Bolsa de Santiago",
    ),
    # Norway (Oslo Børs) — closes 16:20, NOT 17:30 like EU generic
    "NO": MarketHours(
        open_time=time(9, 0),
        close_time=time(16, 20),
        timezone=CET,
        lunch_start=None,
        lunch_end=None,
        name="Oslo Børs",
    ),
    # Denmark (Copenhagen - CSE)
    "DK": MarketHours(
        open_time=time(9, 0),
        close_time=time(17, 0),
        timezone=CET,
        lunch_start=None,
        lunch_end=None,
        name="Copenhagen Stock Exchange",
    ),
    # Sweden (Stockholm - Nasdaq Nordic)
    "SE": MarketHours(
        open_time=time(9, 0),
        close_time=time(17, 30),
        timezone=CET,
        lunch_start=None,
        lunch_end=None,
        name="Nasdaq Stockholm",
    ),
    # Taiwan
    "TW": MarketHours(
        open_time=time(9, 0),
        close_time=time(13, 30),
        timezone=TWN,
        lunch_start=None,
        lunch_end=None,
        name="TWSE Taiwan",
    ),
    # Thailand
    "TH": MarketHours(
        open_time=time(10, 0),
        close_time=time(16, 30),
        timezone=ICT,
        lunch_start=time(12, 30),
        lunch_end=time(14, 30),
        name="SET Thailand",
    ),
    # Indonesia
    "ID": MarketHours(
        open_time=time(9, 0),
        close_time=time(15, 0),
        timezone=WIB,
        lunch_start=None,
        lunch_end=None,
        name="IDX Indonesia",
    ),
    # China (Shanghai + Shenzhen)
    "CN": MarketHours(
        open_time=time(9, 30),
        close_time=time(15, 0),
        timezone=CST_CN,
        lunch_start=time(11, 30),
        lunch_end=time(13, 0),
        name="SSE/SZSE China",
    ),
    # CME Globex (Sun 5PM - Fri 4PM CT, daily break 4-5PM CT)
    # Nearly 24/6: open Sun 6PM ET, close Fri 5PM ET, daily break 5-6PM ET
    "CME": MarketHours(
        open_time=time(18, 0),  # 6:00 PM ET (reopens after daily break)
        close_time=time(17, 0),  # 5:00 PM ET (daily maintenance break)
        timezone=ET,
        name="CME Globex",
        overnight=True,
    ),
    # COMEX / NYMEX / CBOT share same hours as CME Globex
    "COMEX": MarketHours(
        open_time=time(18, 0),
        close_time=time(17, 0),
        timezone=ET,
        name="COMEX",
        overnight=True,
    ),
    "NYMEX": MarketHours(
        open_time=time(18, 0),
        close_time=time(17, 0),
        timezone=ET,
        name="NYMEX",
        overnight=True,
    ),
    "CBOT": MarketHours(
        open_time=time(18, 0),
        close_time=time(17, 0),
        timezone=ET,
        name="CBOT",
        overnight=True,
    ),
    # CBOT Grain futures (ZC/ZW/ZS: Corn, Wheat, Soybeans)
    # Two sessions: evening 7PM-7:45AM CT + day 8:30AM-1:20PM CT
    # = 8PM-8:45AM ET + 9:30AM-2:20PM ET
    # Modeled as overnight session with lunch_start/lunch_end for morning gap;
    # the 5h40m afternoon gap (2:20PM-8PM ET) is the close→open boundary.
    "CBOT_GRAIN": MarketHours(
        open_time=time(20, 0),  # 8:00 PM ET = 7:00 PM CT (evening session)
        close_time=time(14, 20),  # 2:20 PM ET = 1:20 PM CT (day session end)
        timezone=ET,
        lunch_start=time(8, 45),  # 8:45 AM ET = 7:45 AM CT (evening ends)
        lunch_end=time(9, 30),  # 9:30 AM ET = 8:30 AM CT (day session starts)
        name="CBOT Grains (ZC/ZW/ZS)",
        overnight=True,
    ),
    # CBOE Futures Exchange (VIX futures: Sun 5PM - Fri 4PM CT)
    "CFE": MarketHours(
        open_time=time(17, 0),  # 5:00 PM ET
        close_time=time(16, 0),  # 4:00 PM ET
        timezone=ET,
        name="CBOE Futures",
        overnight=True,
    ),
    # EUREX (European derivatives: 02:00 - 22:00 CET, daytime session)
    "EUREX": MarketHours(
        open_time=time(2, 0),
        close_time=time(22, 0),
        timezone=CET,
        name="EUREX",
        overnight=False,
    ),
    # Forex (Sun 5PM ET - Fri 5PM ET, nearly 24/5)
    "FOREX": MarketHours(
        open_time=time(17, 0),  # 5:00 PM ET Sunday
        close_time=time(17, 0),  # 5:00 PM ET Friday
        timezone=ET,
        name="Forex",
        overnight=True,
    ),
    # ICE Europe (Brent crude, etc.) — same hours as CME Globex
    "ICEEU": MarketHours(
        open_time=time(18, 0),
        close_time=time(17, 0),
        timezone=ET,
        name="ICE Europe",
        overnight=True,
    ),
    # NYBOT / ICE US (softs: coffee, sugar, cotton, cocoa)
    "NYBOT": MarketHours(
        open_time=time(18, 0),
        close_time=time(17, 0),
        timezone=ET,
        name="NYBOT/ICE US",
        overnight=True,
    ),
    # Legacy alias for backward compat
    "CME_FUT": MarketHours(
        open_time=time(18, 0),
        close_time=time(17, 0),
        timezone=ET,
        name="CME Globex",
        overnight=True,
    ),
}

# Symbol suffix to market mapping
SYMBOL_MARKET_MAP = {
    # UK
    ".L": "UK",
    # Europe (Euronext and others)
    ".PA": "EU",  # Paris
    ".AS": "EU",  # Amsterdam
    ".MI": "EU",  # Milan
    ".MC": "EU",  # Madrid
    ".DE": "EU",  # Frankfurt (Xetra)
    ".SW": "EU",  # Swiss (SIX)
    ".OL": "NO",  # Oslo (Norway) — closes 16:20 CET, not 17:30
    ".HE": "EU",  # Helsinki (Finland)
    ".LS": "EU",  # Lisbon (Portugal)
    ".AT": "EU",  # Athens (Greece)
    ".CO": "DK",  # Copenhagen (Denmark)
    ".ST": "SE",  # Stockholm (Sweden/Nasdaq Nordic)
    # North America
    ".CA": "US",  # Canada/Toronto (same hours as US, ET timezone)
    # Asia
    ".T": "JP",  # Tokyo
    ".SI": "SG",  # Singapore
    ".HK": "HK",  # Hong Kong
    ".KS": "KR",  # South Korea (KOSPI)
    # Oceania
    ".AX": "AU",  # Australia (ASX)
    # Africa
    ".JO": "ZA",  # South Africa (JSE)
    # Latin America
    ".BA": "AR",  # Argentina (BYMA)
    ".SN": "CL",  # Chile (Bolsa de Santiago)
    # Emerging Asia
    ".NS": "IN",  # NSE India
    ".BO": "IN",  # BSE India
    ".TW": "TW",  # Taiwan (TWSE)
    ".BK": "TH",  # Thailand (SET)
    ".JK": "ID",  # Indonesia (IDX)
    ".SS": "CN",  # Shanghai (SSE)
    ".SZ": "CN",  # Shenzhen (SZSE)
}


# FOMC Dates 2025-2026
FOMC_DATES = [
    # 2025
    datetime(2025, 1, 29, tzinfo=UTC),
    datetime(2025, 3, 19, tzinfo=UTC),
    datetime(2025, 5, 7, tzinfo=UTC),
    datetime(2025, 6, 18, tzinfo=UTC),
    datetime(2025, 7, 30, tzinfo=UTC),
    datetime(2025, 9, 17, tzinfo=UTC),
    datetime(2025, 11, 5, tzinfo=UTC),
    datetime(2025, 12, 17, tzinfo=UTC),
    # 2026
    datetime(2026, 1, 28, tzinfo=UTC),
    datetime(2026, 3, 18, tzinfo=UTC),
    datetime(2026, 5, 6, tzinfo=UTC),
    datetime(2026, 6, 17, tzinfo=UTC),
    datetime(2026, 7, 29, tzinfo=UTC),
    datetime(2026, 9, 16, tzinfo=UTC),
    datetime(2026, 11, 4, tzinfo=UTC),
    datetime(2026, 12, 16, tzinfo=UTC),
]

# CPI release dates (Bureau of Labor Statistics schedule)
CPI_DATES = [
    # 2025
    datetime(2025, 1, 15, tzinfo=UTC),
    datetime(2025, 2, 12, tzinfo=UTC),
    datetime(2025, 3, 12, tzinfo=UTC),
    datetime(2025, 4, 10, tzinfo=UTC),
    datetime(2025, 5, 13, tzinfo=UTC),
    datetime(2025, 6, 11, tzinfo=UTC),
    datetime(2025, 7, 11, tzinfo=UTC),
    datetime(2025, 8, 12, tzinfo=UTC),
    datetime(2025, 9, 10, tzinfo=UTC),
    datetime(2025, 10, 14, tzinfo=UTC),
    datetime(2025, 11, 13, tzinfo=UTC),
    datetime(2025, 12, 10, tzinfo=UTC),
    # 2026
    datetime(2026, 1, 14, tzinfo=UTC),
    datetime(2026, 2, 11, tzinfo=UTC),
    datetime(2026, 3, 11, tzinfo=UTC),
    datetime(2026, 4, 14, tzinfo=UTC),
    datetime(2026, 5, 12, tzinfo=UTC),
    datetime(2026, 6, 10, tzinfo=UTC),
    datetime(2026, 7, 14, tzinfo=UTC),
    datetime(2026, 8, 12, tzinfo=UTC),
    datetime(2026, 9, 11, tzinfo=UTC),
    datetime(2026, 10, 13, tzinfo=UTC),
    datetime(2026, 11, 12, tzinfo=UTC),
    datetime(2026, 12, 10, tzinfo=UTC),
]

# NFP (Non-Farm Payrolls) release dates (first Friday of each month)
NFP_DATES = [
    # 2025
    datetime(2025, 1, 10, tzinfo=UTC),
    datetime(2025, 2, 7, tzinfo=UTC),
    datetime(2025, 3, 7, tzinfo=UTC),
    datetime(2025, 4, 4, tzinfo=UTC),
    datetime(2025, 5, 2, tzinfo=UTC),
    datetime(2025, 6, 6, tzinfo=UTC),
    datetime(2025, 7, 3, tzinfo=UTC),
    datetime(2025, 8, 1, tzinfo=UTC),
    datetime(2025, 9, 5, tzinfo=UTC),
    datetime(2025, 10, 3, tzinfo=UTC),
    datetime(2025, 11, 7, tzinfo=UTC),
    datetime(2025, 12, 5, tzinfo=UTC),
    # 2026
    datetime(2026, 1, 9, tzinfo=UTC),
    datetime(2026, 2, 6, tzinfo=UTC),
    datetime(2026, 3, 6, tzinfo=UTC),
    datetime(2026, 4, 3, tzinfo=UTC),
    datetime(2026, 5, 1, tzinfo=UTC),
    datetime(2026, 6, 5, tzinfo=UTC),
    datetime(2026, 7, 2, tzinfo=UTC),
    datetime(2026, 8, 7, tzinfo=UTC),
    datetime(2026, 9, 4, tzinfo=UTC),
    datetime(2026, 10, 2, tzinfo=UTC),
    datetime(2026, 11, 6, tzinfo=UTC),
    datetime(2026, 12, 4, tzinfo=UTC),
]


def get_market_for_symbol(symbol: str) -> str:
    """
    Determine which market a symbol belongs to.

    Returns: Market code ('US', 'UK', 'EU', 'JP', 'SG', 'HK', 'IN', 'CRYPTO',
             'CME', 'COMEX', 'NYMEX', 'CBOT', 'CFE', 'EUREX', 'FOREX')
    """
    # CFD indices: map to underlying market hours
    if symbol.endswith("-CFD"):
        from src.core.symbol_registry import get_cfd_spec

        spec = get_cfd_spec(symbol)
        if spec:
            return spec.market_hours
        return "US"  # safe fallback for unknown CFDs

    # Futures: look up exchange from registry
    if symbol.endswith("-FUT"):
        from src.core.symbol_registry import get_contract_spec

        # CBOT grain futures have restricted hours (5h40m afternoon gap)
        _cbot_grain_symbols = {"ZC", "ZW", "ZS"}
        spec = get_contract_spec(symbol)
        if spec:
            if spec.ib_exchange == "CBOT" and spec.ib_symbol in _cbot_grain_symbols:
                return "CBOT_GRAIN"
            return spec.ib_exchange
        return "CME"  # fallback for unknown futures

    # Forex
    if symbol.endswith("-FX"):
        return "FOREX"

    # Crypto
    if symbol.endswith(("-USD", "USDT")):
        return "CRYPTO"

    # Check suffix mapping
    for suffix, market in SYMBOL_MARKET_MAP.items():
        if symbol.endswith(suffix):
            return market

    # Default to US for symbols without suffix
    return "US"


class TradingCalendar:
    """
    Multi-market trading calendar for v3.0.

    Provides market-aware checks for safe trading windows.
    """

    # Maximum number of earnings cache entries (prevents memory leak)
    MAX_EARNINGS_CACHE_SIZE = 100

    def __init__(self) -> None:
        self.earnings_cache: dict[str, tuple[datetime, datetime | None]] = {}
        self.cache_duration = timedelta(hours=24)

    def _enforce_cache_limit(self) -> None:
        """Remove oldest cache entries if cache exceeds size limit."""
        if len(self.earnings_cache) > self.MAX_EARNINGS_CACHE_SIZE:
            # Sort by cache time (oldest first) and remove oldest entries
            sorted_items = sorted(
                self.earnings_cache.items(),
                key=lambda x: x[1][0],  # Sort by cache_time (first element of tuple)
            )
            # Keep only the newest MAX_EARNINGS_CACHE_SIZE entries
            entries_to_remove = len(self.earnings_cache) - self.MAX_EARNINGS_CACHE_SIZE
            for symbol, _ in sorted_items[:entries_to_remove]:
                del self.earnings_cache[symbol]

    def is_fomc_day(self, date: datetime | None = None) -> bool:
        """Check if today is FOMC day."""
        date = date or datetime.now(tz=UTC)
        return any(f.date() == date.date() for f in FOMC_DATES)

    def is_cpi_day(self, date: datetime | None = None) -> bool:
        """Check if today is CPI release day (from BLS schedule)."""
        date = date or datetime.now(tz=UTC)
        return any(c.date() == date.date() for c in CPI_DATES)

    def is_nfp_day(self, date: datetime | None = None) -> bool:
        """Check if today is NFP release day (from BLS schedule)."""
        date = date or datetime.now(tz=UTC)
        return any(n.date() == date.date() for n in NFP_DATES)

    def get_earnings_date(self, symbol: str) -> datetime | None:
        """Get next earnings date for symbol."""
        # Check cache
        if symbol in self.earnings_cache:
            cache_time, earnings = self.earnings_cache[symbol]
            if datetime.now(tz=UTC) - cache_time < self.cache_duration:
                return earnings

        try:
            import yfinance as yf

            from src.utils.timeout import run_with_timeout

            cal = run_with_timeout(
                lambda: yf.Ticker(symbol).calendar,
                timeout=5.0,
                default=None,
                label=f"earnings({symbol})",
            )
            if (
                cal is not None
                and hasattr(cal, "empty")
                and not cal.empty  # pyright: ignore[reportAttributeAccessIssue]
                and hasattr(cal, "columns")
                and "Earnings Date" in cal.columns  # pyright: ignore[reportAttributeAccessIssue]
            ):
                ed = cal["Earnings Date"].iloc[0]
                if isinstance(ed, str):
                    ed = datetime.fromisoformat(ed)
                self.earnings_cache[symbol] = (datetime.now(tz=UTC), ed)
                self._enforce_cache_limit()
                return ed  # type: ignore[no-any-return]
        except Exception as e:
            logger.debug(f"Could not get earnings for {symbol}: {e}")

        self.earnings_cache[symbol] = (datetime.now(tz=UTC), None)
        self._enforce_cache_limit()
        return None

    def is_near_earnings(self, symbol: str, days_buffer: int = 3) -> tuple[bool, datetime | None]:
        """Check if symbol is within days_buffer of earnings."""
        market = get_market_for_symbol(symbol)
        # Skip instrument types without Yahoo earnings data
        _no_earnings_markets = {
            "CRYPTO",
            "CME",
            "COMEX",
            "NYMEX",
            "CBOT",
            "CFE",
            "EUREX",
            "FOREX",
        }
        if market in _no_earnings_markets or symbol.endswith("-CFD"):
            return False, None

        earnings = self.get_earnings_date(symbol)
        if not earnings:
            return False, None

        days_until = (earnings - datetime.now(tz=UTC)).days
        return -1 <= days_until <= days_buffer, earnings

    def is_market_open(self, symbol: str | None = None, dt: datetime | None = None) -> bool:
        """
        Check if the market for the given symbol is open.

        Args:
            symbol: Stock symbol (e.g., 'AAPL', 'BA.L', 'BNP.PA')
            dt: Optional datetime to check (defaults to now)

        Returns:
            True if market is open, False otherwise
        """
        market = get_market_for_symbol(symbol) if symbol else "US"

        # Crypto is always open
        if market == "CRYPTO":
            return True

        market_hours = MARKET_HOURS.get(market, MARKET_HOURS["US"])
        tz = market_hours.timezone

        # Get current time in market timezone
        now = datetime.now(tz)
        if dt:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz)
            now = dt.astimezone(tz)

        # Public holidays — exchange shut all day. Checked AFTER converting to
        # the market's local tz so a holiday in the EU is correctly flagged
        # even when the bot is running on UTC. See incident 2026-04-29 (paper
        # closing on stale ticks creates IB orphans).
        if _is_exchange_holiday(market, now):
            return False

        t = now.time()
        weekday = now.weekday()  # 0=Monday ... 6=Sunday

        if market_hours.overnight:
            # Overnight session: open_time > close_time (e.g. 18:00 → 17:00)
            # Session spans midnight. In session if t >= open OR t < close.
            in_session = (t >= market_hours.open_time) or (t < market_hours.close_time)
            if not in_session:
                return False
            # Check intra-session break (e.g., CBOT grain morning gap 8:45-9:30 AM ET)
            if (
                market_hours.lunch_start
                and market_hours.lunch_end
                and market_hours.lunch_start <= t < market_hours.lunch_end
            ):
                return False
            # Saturday: always closed
            if weekday == 5:
                return False
            # Sunday: only open after open_time (session starts Sunday evening)
            if weekday == 6:
                return t >= market_hours.open_time
            # Friday: only open before close_time (session ends Friday afternoon)
            if weekday == 4:
                return t < market_hours.close_time
            return True
        # Standard daytime session
        if weekday >= 5:
            return False

        # Check market hours
        if not (market_hours.open_time <= t < market_hours.close_time):
            return False

        # Check lunch break (if applicable) - return False if in lunch break
        return not (
            market_hours.lunch_start
            and market_hours.lunch_end
            and market_hours.lunch_start <= t < market_hours.lunch_end
        )

    def is_dangerous_hour(
        self, symbol: str | None = None, dt: datetime | None = None
    ) -> tuple[bool, str]:
        """
        Check for dangerous trading hours (opening/closing volatility).

        Args:
            symbol: Stock symbol to check market-specific hours
            dt: Optional datetime to check

        Returns: (is_dangerous, reason)
        """
        market = get_market_for_symbol(symbol) if symbol else "US"

        # Crypto has no dangerous hours
        if market == "CRYPTO":
            return False, "OK"

        market_hours = MARKET_HOURS.get(market, MARKET_HOURS["US"])
        tz = market_hours.timezone

        # Get time in market timezone
        now = datetime.now(tz)
        if dt:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz)
            now = dt.astimezone(tz)

        t = now.time()
        weekday = now.weekday()

        open_time = market_hours.open_time
        close_time = market_hours.close_time

        # Get timezone abbreviation for messages (e.g., EST, CET, GMT)
        tz_abbr = now.strftime("%Z") if hasattr(now, "strftime") else ""

        # Opening volatility (configurable, default 30 min)
        open_end_min = open_time.minute + OPENING_VOLATILITY_MINUTES
        open_end_hour = open_time.hour + (open_end_min // 60)
        open_end_min = open_end_min % 60
        open_end = time(open_end_hour, open_end_min)
        if open_time <= t < open_end:
            return (
                True,
                f"Opening volatility ({open_time.strftime('%H:%M')}-{open_end.strftime('%H:%M')} {tz_abbr})",
            )

        # Lunch hour (if market has lunch break)
        if (
            market_hours.lunch_start
            and market_hours.lunch_end
            and market_hours.lunch_start <= t < market_hours.lunch_end
        ):
            return (
                True,
                f"Lunch break ({market_hours.lunch_start.strftime('%H:%M')}-{market_hours.lunch_end.strftime('%H:%M')} {tz_abbr})",
            )

        # Closing volatility (configurable, default 30 min)
        if close_time.minute >= CLOSING_VOLATILITY_MINUTES:
            close_start = time(close_time.hour, close_time.minute - CLOSING_VOLATILITY_MINUTES)
        else:
            close_start_hour = (close_time.hour - 1) % 24  # Handle underflow
            close_start = time(
                close_start_hour, close_time.minute + (60 - CLOSING_VOLATILITY_MINUTES)
            )
        if close_start <= t < close_time:
            return (
                True,
                f"Closing volatility ({close_start.strftime('%H:%M')}-{close_time.strftime('%H:%M')} {tz_abbr})",
            )

        # Friday afternoon (last 2 hours) - weekend risk
        if weekday == 4:
            friday_cutoff_hour = (close_time.hour - 2) % 24  # Handle underflow
            friday_cutoff = time(friday_cutoff_hour, close_time.minute)
            if t >= friday_cutoff:
                return True, "Friday afternoon - weekend risk"

        return False, "OK"

    def should_close_for_eod(
        self, symbol: str, minutes_before_close: int | None = None
    ) -> tuple[bool, str]:
        """
        Check if position should be closed due to end-of-day (EOD).

        Returns True when within `minutes_before_close` of market close.
        Does NOT trigger during lunch break - only at actual market close.

        Args:
            symbol: Stock symbol to check
            minutes_before_close: Minutes before close to trigger (default from config)

        Returns:
            (should_close, reason)
        """
        if minutes_before_close is None:
            minutes_before_close = CLOSING_VOLATILITY_MINUTES

        market = get_market_for_symbol(symbol)

        # Crypto never closes
        if market == "CRYPTO":
            return False, "Crypto markets 24/7"

        market_hours = MARKET_HOURS.get(market, MARKET_HOURS["US"])
        tz = market_hours.timezone

        # Get current time in market timezone
        now = datetime.now(tz)

        # Public holidays — exchange shut all day. Don't fire EOD_CLOSE; the
        # position will be re-evaluated on next open within the legitimate
        # pre-close window. See incident 2026-04-29.
        if _is_exchange_holiday(market, now):
            return False, f"Holiday ({market})"

        # Weekend: daytime markets (stocks, CFDs) should close;
        # overnight markets (CME, FOREX) remain open on Friday evening
        if now.weekday() >= 5:
            if not market_hours.overnight:
                return True, f"Weekend - {market} market closed"
            return False, "Weekend"

        t = now.time()
        close_time = market_hours.close_time

        # Calculate EOD window start
        close_minutes = close_time.hour * 60 + close_time.minute
        eod_start_minutes = close_minutes - minutes_before_close
        eod_start = time(eod_start_minutes // 60, eod_start_minutes % 60)

        # Helper: format close time in user timezone
        def _format_close_time() -> str:
            close_time_str = close_time.strftime("%H:%M")
            if USER_TZ:
                try:
                    close_dt = now.replace(
                        hour=close_time.hour,
                        minute=close_time.minute,
                        second=0,
                        microsecond=0,
                    )
                    close_dt_local = close_dt.astimezone(USER_TZ)
                    close_time_str = close_dt_local.strftime("%H:%M")
                except Exception:
                    logger.debug("Timezone conversion fallback for %s", market, exc_info=True)
            return close_time_str

        # For overnight markets (CME, FOREX, CBOT, etc.), session spans midnight:
        # in_session = (t >= open_time) or (t < close_time)
        if market_hours.overnight:
            in_session = (t >= market_hours.open_time) or (t < close_time)
            if not in_session:
                return True, f"Market closed ({market})"
            # EOD window: only when approaching close_time from within session
            # (i.e., t is in the pre-close part: t < close_time)
            if t < close_time and eod_start <= t:
                return True, f"{market} closes {_format_close_time()}"
            return False, "Market open"

        # Daytime markets: standard EOD window check
        if eod_start <= t < close_time:
            return True, f"{market} closes {_format_close_time()}"

        # NOTE: do NOT fire EOD once ``t >= close_time``. Exchange is shut, so
        # paper would close at a stale price while IB cannot execute (orphan
        # IB position). Either the EOD window above already triggered the
        # close, or we hold overnight and re-evaluate on next open.
        # See incident 2026-04-29 (SPM/VAR orphans).

        return False, "Market open"

    def get_market_status(self, symbol: str) -> dict[str, Any]:
        """
        Get detailed market status for a symbol.

        Returns dict with market info, current status, and next open time.
        """
        market = get_market_for_symbol(symbol)

        if market == "CRYPTO":
            return {
                "market": "CRYPTO",
                "name": "24/7 Crypto Markets",
                "is_open": True,
                "local_time": datetime.now(tz=UTC).strftime("%H:%M"),
                "next_open": None,
            }

        market_hours = MARKET_HOURS.get(market, MARKET_HOURS["US"])
        tz = market_hours.timezone

        now = datetime.now(tz)

        is_open = self.is_market_open(symbol)

        # Calculate next open time
        next_open = None
        if not is_open:
            next_day = now
            if (
                market_hours.overnight
                and market_hours.close_time <= now.time() < market_hours.open_time
            ):
                # In daily maintenance break (e.g. CME 17:00-18:00 ET)
                # Next open is later today, not tomorrow
                pass
            elif now.time() >= market_hours.close_time or now.weekday() >= 5:
                # After close or weekend, find next trading day
                next_day = now + timedelta(days=1)
            while next_day.weekday() >= 5:
                next_day += timedelta(days=1)
            next_open = next_day.replace(
                hour=market_hours.open_time.hour,
                minute=market_hours.open_time.minute,
                second=0,
                microsecond=0,
            )

        return {
            "market": market,
            "name": market_hours.name,
            "is_open": is_open,
            "local_time": now.strftime("%H:%M %Z"),
            "hours": f"{market_hours.open_time.strftime('%H:%M')}-{market_hours.close_time.strftime('%H:%M')}",
            "lunch": f"{market_hours.lunch_start.strftime('%H:%M')}-{market_hours.lunch_end.strftime('%H:%M')}"
            if market_hours.lunch_start and market_hours.lunch_end
            else None,
            "next_open": next_open.strftime("%Y-%m-%d %H:%M %Z") if next_open else None,
        }

    def is_safe_to_trade(self, symbol: str, asset_type: str = "stocks") -> TradingWindow:
        """
        Comprehensive check: is it safe to trade now?

        Args:
            symbol: Symbol to check
            asset_type: 'stocks' or 'crypto'

        Returns:
            TradingWindow with all info
        """
        now = datetime.now(tz=UTC)
        warnings = []
        can_trade = True
        reason = "OK"
        next_safe = None

        market = get_market_for_symbol(symbol)

        # Crypto is always tradeable (except for macro events)
        if market == "CRYPTO" or asset_type == "crypto":
            # Skip market hours check for crypto
            pass
        else:
            # Stocks-specific checks
            # Market hours
            if not self.is_market_open(symbol):
                can_trade = False
                reason = "Market closed"
                status = self.get_market_status(symbol)
                if status["next_open"]:
                    next_safe = datetime.strptime(
                        status["next_open"].split(" ")[0] + " " + status["next_open"].split(" ")[1],
                        "%Y-%m-%d %H:%M",
                    ).replace(tzinfo=UTC)

            # Dangerous hours
            dangerous, danger_reason = self.is_dangerous_hour(symbol)
            if dangerous:
                can_trade = False
                reason = danger_reason
                # Calculate next safe time based on market
                market_hours = MARKET_HOURS.get(market, MARKET_HOURS["US"])
                tz = market_hours.timezone
                now_local = datetime.now(tz)
                t = now_local.time()

                open_time = market_hours.open_time

                # After opening volatility (handle minute and hour overflow)
                open_end_min = open_time.minute + OPENING_VOLATILITY_MINUTES
                open_end_hour = (open_time.hour + (open_end_min // 60)) % 24  # Handle hour overflow
                open_end_min = open_end_min % 60
                if open_time <= t < time(open_end_hour, open_end_min):
                    next_safe = now_local.replace(hour=open_end_hour, minute=open_end_min, second=0)
                # During lunch (check both lunch_start AND lunch_end are set)
                elif (
                    market_hours.lunch_start
                    and market_hours.lunch_end
                    and market_hours.lunch_start <= t < market_hours.lunch_end
                ):
                    next_safe = now_local.replace(
                        hour=market_hours.lunch_end.hour,
                        minute=market_hours.lunch_end.minute,
                        second=0,
                    )
                # Near close - next day
                else:
                    next_day = now_local + timedelta(days=1)
                    while next_day.weekday() >= 5:
                        next_day += timedelta(days=1)
                    next_safe = next_day.replace(hour=open_end_hour, minute=open_end_min, second=0)

        # FOMC (blocks all trading including crypto)
        if self.is_fomc_day():
            can_trade = False
            reason = "FOMC day - extreme volatility"
            next_safe = (now + timedelta(days=1)).replace(hour=10, minute=0)

        # CPI (wait until after 10:00 ET) - mainly affects US
        if self.is_cpi_day() and market in ["US", "CRYPTO"]:
            now_et = datetime.now(ET)
            if now_et.hour < 10:
                warnings.append("CPI release at 8:30 AM ET")
                if now_et.hour < 9:
                    can_trade = False
                    reason = "Awaiting CPI release"
                    next_safe = now.replace(hour=10, minute=0, second=0)

        # NFP (wait until after 10:00 ET) - mainly affects US
        if self.is_nfp_day() and market in ["US", "CRYPTO"]:
            now_et = datetime.now(ET)
            if now_et.hour < 10:
                warnings.append("NFP release at 8:30 AM ET")
                if now_et.hour < 9:
                    can_trade = False
                    reason = "Awaiting NFP release"
                    next_safe = now.replace(hour=10, minute=0, second=0)

        # Earnings check (stocks only)
        if asset_type == "stocks" and market != "CRYPTO":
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
            warnings=warnings,
        )

    def should_hold_overnight(self, symbol: str) -> tuple[bool, str]:
        """Determine if position should be held overnight.

        Crypto holds always (24/7). Stocks hold Mon-Thu; Fri and weekends close.
        Returns ``(should_hold, reason)``.
        """
        market = get_market_for_symbol(symbol)

        # Crypto: always hold overnight (24/7 market, no gaps)
        if market == "CRYPTO":
            return True, "Crypto - 24/7 market, no overnight gap risk"

        # Get current day of week in Eastern Time
        now = datetime.now(ET)

        weekday = now.weekday()  # 0=Monday, 4=Friday, 5=Saturday, 6=Sunday

        # Weekend: should not hold (market closed, position should already be closed)
        if weekday >= 5:
            return False, "Weekend - market closed"

        # Friday: DO NOT hold over weekend (gap risk)
        if weekday == 4:
            return False, "Friday - weekend gap risk"

        # Mon-Thu: Hold overnight (capture overnight gains)
        day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        return True, f"{day_names[weekday]} - overnight holding enabled"

    def is_friday_close_window(
        self,
        symbol: str,
        close_time: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        """
        Check if we're in the Friday close window for stocks.

        On Fridays, all stock positions should be closed by the specified time
        to avoid weekend gap risk. Supports multiple markets with different
        close times in their respective timezones.

        Args:
            symbol: Stock symbol to check
            close_time: Optional override time (HH:MM format, market local time)
            config: Optional overnight_holding config dict for market-specific times

        Returns:
            (is_close_window: bool, reason: str)
        """
        market = get_market_for_symbol(symbol)

        # Crypto: No Friday close window
        if market == "CRYPTO":
            return False, "Crypto - no Friday close, 24/7 market"

        # Get market hours for timezone
        market_hours = MARKET_HOURS.get(market, MARKET_HOURS["US"])
        tz = market_hours.timezone

        # Get current time in market's timezone
        now = datetime.now(tz)

        # Not Friday
        if now.weekday() != 4:
            return False, f"Not Friday (day={now.weekday()})"

        # Determine close time for this market
        if close_time is None:
            # Try to get from config
            if config:
                friday_times = config.get("stocks", {}).get("friday_close_times", {})
                close_time = friday_times.get(market, friday_times.get("default", "15:30"))
            else:
                # Default close times by market (30 min before close)
                default_times = {
                    "US": "15:30",  # NYSE/NASDAQ
                    "UK": "16:00",  # LSE
                    "EU": "17:00",  # Euronext
                    "JP": "14:30",  # TSE
                    "HK": "15:30",  # HKEX
                    "SG": "16:30",  # SGX
                    "IN": "15:00",  # NSE
                }
                close_time = default_times.get(market, "15:30")

        # Parse close time
        try:
            close_hour, close_min = map(int, str(close_time).split(":"))
        except (ValueError, AttributeError):
            close_hour, close_min = 15, 30  # Default

        # Check if we're past the close time
        current_minutes = now.hour * 60 + now.minute
        close_minutes = close_hour * 60 + close_min

        # Get timezone abbreviation for the message
        tz_abbr = now.strftime("%Z") if hasattr(now, "strftime") else market

        if current_minutes >= close_minutes:
            return True, f"{market} after {close_time} {tz_abbr}"

        return False, f"Friday before {close_time} {tz_abbr} ({market})"

    def get_upcoming_events(self, days: int = 7) -> list[dict[str, Any]]:
        """Get list of upcoming macro events."""
        now = datetime.now(tz=UTC)
        end = now + timedelta(days=days)

        events = [
            {"name": "FOMC Meeting", "date": fomc, "impact": "CRITICAL"}
            for fomc in FOMC_DATES
            if now <= fomc <= end
        ]
        events.extend(
            {"name": "CPI Release", "date": cpi, "impact": "HIGH"}
            for cpi in CPI_DATES
            if now <= cpi <= end
        )
        events.extend(
            {"name": "NFP Release", "date": nfp, "impact": "HIGH"}
            for nfp in NFP_DATES
            if now <= nfp <= end
        )

        events.sort(key=lambda x: x["date"])  # type: ignore[arg-type, return-value]
        return events


def print_calendar_status() -> None:
    """Print current calendar status for all markets."""
    cal = TradingCalendar()
    now = datetime.now(tz=UTC)

    print("\n" + "=" * 70)
    print("TRADING CALENDAR STATUS - MULTI-MARKET")
    print("=" * 70)

    print(f"\nLocal Time: {now.strftime('%Y-%m-%d %H:%M')}")

    # Show all market statuses
    print("\nMARKET STATUS:")
    print("-" * 70)

    test_symbols = [
        ("AAPL", "US"),
        ("BA.L", "UK"),
        ("BNP.PA", "EU"),
        ("9984.T", "JP"),
        ("D05.SI", "SG"),
        ("1810.HK", "HK"),
        ("TCS.NS", "IN"),
        ("BTC-USD", "CRYPTO"),
    ]

    for symbol, market in test_symbols:
        status = cal.get_market_status(symbol)
        is_open = "[OPEN]  " if status["is_open"] else "[CLOSED]"
        lunch = f" (Lunch: {status['lunch']})" if status.get("lunch") else ""
        print(
            f"  {market:6} {symbol:10} {is_open:12} | {status['local_time']:15} | Hours: {status.get('hours', 'N/A')}{lunch}"
        )

    print("\nTODAY:")
    print(f"  FOMC: {'YES!' if cal.is_fomc_day() else 'No'}")
    print(f"  CPI:  {'YES!' if cal.is_cpi_day() else 'No'}")
    print(f"  NFP:  {'YES!' if cal.is_nfp_day() else 'No'}")

    print("\nUPCOMING EVENTS (7 days):")
    events = cal.get_upcoming_events(7)
    if events:
        for e in events:
            print(f"  {e['date'].strftime('%Y-%m-%d')}: {e['name']} ({e['impact']})")
    else:
        print("  No major events")

    print("\nTRADING WINDOW CHECK:")
    print("-" * 70)
    for symbol, market in test_symbols:
        asset_type = "crypto" if market == "CRYPTO" else "stocks"
        window = cal.is_safe_to_trade(symbol, asset_type)
        status_str = "[OK]     " if window.can_trade else "[BLOCKED]"
        print(f"  {symbol:10} {status_str:12} {window.reason}")

    print("=" * 70)


if __name__ == "__main__":
    print_calendar_status()
