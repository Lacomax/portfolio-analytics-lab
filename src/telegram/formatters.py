"""
Pure formatting functions for Telegram bot messages.

All functions in this module are PURE: no I/O, no network, no state, no logging.
They take data in and return formatted strings.

Extracted from telegram_daemon.py (Phase 1 of 7-phase refactor).
"""

from datetime import datetime
from typing import Any

# =========================================================================
# Portfolio / State Helpers
# =========================================================================


def extract_portfolios(state: dict) -> dict:
    """Extract portfolios dict from V4 state (V4 has nested 'portfolios' key).

    V4 structure: {"portfolios": {"conservative": {...}, ...}, "metadata": {...}}
    V3 structure: {"con": {...}, "hybrid": {...}, ...}

    Returns the portfolios dict directly accessible by portfolio name.
    """
    return dict(state.get("portfolios", state))


def unpack_portfolios(state: dict) -> tuple[dict, dict, dict, dict, dict]:
    """Extract and unpack all 5 portfolios from state.

    Returns: (conservative, hybrid, smart, carver, max) dicts.
    """
    p = extract_portfolios(state)
    return (
        p.get("conservative", {}),
        p.get("hybrid", {}),
        p.get("smart", {}),
        p.get("carver", {}),
        p.get("max", {}),
    )


# =========================================================================
# Number / Value Formatting
# =========================================================================


def format_shares(shares: float) -> str:
    """Format shares/coins in compact format.

    Examples:
        0.02 -> x0.02
        0.945 -> x0.95
        215 -> x215
        1500 -> x1.5K
        25900 -> x26K
        1500000 -> x1.5M
    """
    if shares < 1:
        return f"x{shares:.2f}"
    elif shares < 1000:
        return f"x{shares:.0f}"
    elif shares < 1000000:
        return f"x{shares / 1000:.1f}K"
    else:
        return f"x{shares / 1000000:.1f}M"


def calc_position_pnl(pos: dict[str, Any], live_price: float) -> float:
    """Calculate P&L for a single position.

    Delegates to the unified pnl_calculator module (single source of truth).

    Args:
        pos: Position dict with entry_price, shares, direction
        live_price: Current market price

    Returns: Gross P&L (price difference only, no fees)
    """
    from src.utils.pnl_calculator import calc_position_pnl_from_dict

    return calc_position_pnl_from_dict(pos, live_price)


def calc_open_positions_pnl(
    positions: list[dict], live_prices: dict[str, float]
) -> tuple[float, float, float]:
    """Calculate gross P&L and fees for open positions (multiplier-aware).

    Returns: (gross_pnl, entry_fees, expected_exit_fees)
    """
    gross_pnl = 0.0
    entry_fees = 0.0
    for pos in positions:
        current = live_prices.get(pos["symbol"])
        if current is None:
            current = pos.get("current_price") or pos["entry_price"]
        gross_pnl += calc_position_pnl(pos, current)
        entry_fees += pos.get("entry_commission", 0)
    return gross_pnl, entry_fees, entry_fees  # exit fees ~ entry fees


# =========================================================================
# Time / Duration Formatting
# =========================================================================


def format_countdown(total_mins: int) -> str:
    """Format minutes as countdown string (e.g., '1h23m', '45m', '2d5h').

    Args:
        total_mins: Total minutes to format

    Returns: Compact time string
    """
    if total_mins <= 0:
        return "now"
    if total_mins < 60:
        return f"{total_mins}m"
    hours = total_mins // 60
    mins = total_mins % 60
    if hours >= 24:
        days = hours // 24
        hours = hours % 24
        return f"{days}d{hours}h"
    return f"{hours}h{mins:02d}m"


def format_duration(dur_mins: int) -> str:
    """Format duration in minutes to compact string (e.g., '3d', '5h', '23m').

    Used for position/trade duration display. Different from format_countdown
    in that it shows only the largest unit.

    Args:
        dur_mins: Duration in minutes

    Returns: Compact duration string
    """
    if dur_mins >= 1440:
        return f"{dur_mins // 1440}d"
    elif dur_mins >= 60:
        return f"{dur_mins // 60}h"
    else:
        return f"{dur_mins}m"


# =========================================================================
# Symbol Classification
# =========================================================================

# European market suffixes
_EUROPE_SUFFIXES = (
    ".L",
    ".MC",
    ".PA",
    ".DE",
    ".MI",
    ".AS",
    ".SW",
    ".LS",
    ".OL",
    ".HE",
    ".AT",
    ".CO",
    ".ST",
)

# Asian market suffixes
_ASIA_SUFFIXES = (".T", ".HK", ".SI", ".NS", ".KS", ".TW", ".SS", ".SZ")

# Emerging market suffixes
_EMERGING_SUFFIXES = (".JO", ".BA", ".AX", ".SN", ".BK", ".JK")


def get_market(symbol: str) -> str:
    """Classify symbol by market for display grouping.

    Args:
        symbol: Trading symbol (e.g., 'AAPL', 'BTC-USD', 'BA.L', 'MET-FUT', 'EURUSD-FX', 'IBUS500-CFD')

    Returns: Market category string: 'us', 'crypto', 'europe', 'asia', 'emerging', 'futures', 'forex', 'cfds'
    """
    if symbol.endswith("-CFD"):
        return "cfds"
    if symbol.endswith("-FUT"):
        return "futures"
    if symbol.endswith("-FX"):
        return "forex"
    if symbol.endswith("-USD"):
        return "crypto"
    elif any(symbol.endswith(ext) for ext in _EUROPE_SUFFIXES):
        return "europe"
    elif any(symbol.endswith(ext) for ext in _ASIA_SUFFIXES):
        return "asia"
    elif any(symbol.endswith(ext) for ext in _EMERGING_SUFFIXES):
        return "emerging"
    elif symbol.endswith(".CA"):
        return "us"  # Canada uses same hours as US
    else:
        return "us"


def get_market_prefix(symbol: str) -> str:
    """Get 2-char market prefix for symbol display.

    Args:
        symbol: Trading symbol

    Returns: 2-char prefix: 'CF', 'FU', 'FX', 'CR', 'EU', 'AS', 'EM', or 'US'
    """
    if symbol.endswith("-CFD"):
        return "CF"
    if symbol.endswith("-FUT"):
        return "FU"
    if symbol.endswith("-FX"):
        return "FX"
    if symbol.endswith("-USD"):
        return "CR"
    if any(symbol.endswith(s) for s in _EUROPE_SUFFIXES):
        return "EU"
    if any(symbol.endswith(s) for s in (".T", ".HK", ".SI")):
        return "AS"
    if any(symbol.endswith(s) for s in (".NS", ".KS", ".AX", ".JO", ".SN", ".BA")):
        return "EM"
    return "US"


# =========================================================================
# Exit Reason Formatting
# =========================================================================


def short_exit_reason(reason: str) -> str:
    """Map exit reason to 3-character code for compact display.

    Args:
        reason: Full exit reason string (e.g., 'TRAILING_STOP', 'TARGET_HIT')

    Returns: 3-char code (e.g., 'TRL', 'TGT', 'STP')
    """
    reason_upper = reason.upper()
    if "TRAILING" in reason_upper:
        return "TRL"
    elif "STOP_LOSS" in reason_upper:
        return "STP"
    elif "BREAKEVEN" in reason_upper:
        return "BEV"
    elif "TARGET" in reason_upper:
        return "TGT"
    elif "TIME_EXIT" in reason_upper or "24H" in reason_upper:
        return "TIM"
    elif "MANUAL" in reason_upper:
        return "MAN"
    elif (
        "EOD" in reason_upper
        or "MARKET_CLOSE" in reason_upper
        or "US_MARKET" in reason_upper
    ):
        return "EOD"
    elif "PARTIAL" in reason_upper:
        return "50%"
    elif "PROTECTIVE" in reason_upper:
        return "PRO"
    elif "ROLL" in reason_upper:
        return "ROL"
    else:
        return reason_upper[:3]


# =========================================================================
# Message Formatting
# =========================================================================


def truncate_message(msg: str, max_length: int = 4096) -> str:
    """Truncate message to Telegram's character limit, closing open HTML tags.

    Args:
        msg: Message to truncate (may contain HTML tags: pre, b, i, code)
        max_length: Maximum message length (Telegram limit is 4096)

    Returns: Truncated message with notice if shortened, all HTML tags closed.
    """
    if len(msg) <= max_length:
        return msg

    suffix = "\n\n<i>... (truncated)</i>"
    # Reserve space for suffix + potential closing tags
    reserve = len(suffix) + 40
    cut_point = max(0, max_length - reserve)
    truncated = msg[:cut_point]

    # Try to break at last newline for clean cut
    last_nl = truncated.rfind("\n")
    if last_nl > cut_point - 200 and last_nl > 0:
        truncated = truncated[:last_nl]

    # Close any open HTML tags to prevent Telegram BadRequest
    for tag in ("pre", "code", "b", "i"):
        open_count = truncated.lower().count(f"<{tag}")
        close_count = truncated.lower().count(f"</{tag}")
        if open_count > close_count:
            truncated += f"</{tag}>"

    return truncated + suffix


def format_signal_detail(signal: dict) -> str:
    """Format detailed signal info for expanded view.

    Args:
        signal: Signal dict with symbol, entry_price, stop_loss, target, risk_reward

    Returns: Formatted string with entry/stop/target prices
    """
    symbol = signal["symbol"]
    entry = signal.get("entry_price", 0)
    stop = signal.get("stop_loss", 0)
    target = signal.get("target", 0)
    rr = signal.get("risk_reward", 0)

    # Format prices based on magnitude
    if entry > 100:
        prices = f"E:{entry:.0f} S:{stop:.0f} T:{target:.0f}"
    elif entry > 1:
        prices = f"E:{entry:.2f} S:{stop:.2f} T:{target:.2f}"
    else:
        prices = f"E:{entry:.4f} S:{stop:.4f} T:{target:.4f}"

    return f"  {symbol}: {prices} R:R={rr:.2f}\n"


def format_entry_time(entry_time_str: str) -> tuple[str, str]:
    """Parse entry time string and return display string and duration.

    Args:
        entry_time_str: ISO format datetime string

    Returns:
        Tuple of (display_str, duration_str).
        display_str: "DD/MM HH:MM" or "--/-- --:--" on error
        duration_str: compact duration or "--" on error
    """
    entry_display = "--/-- --:--"
    dur_str = "--"
    if entry_time_str:
        try:
            entry_dt = datetime.fromisoformat(entry_time_str.replace("Z", "+00:00"))
            if entry_dt.tzinfo is not None:
                entry_dt = entry_dt.replace(tzinfo=None)
            entry_display = entry_dt.strftime("%d/%m %H:%M")
            dur_mins = int((datetime.now() - entry_dt).total_seconds() // 60)
            dur_str = format_duration(dur_mins)
        except (ValueError, TypeError):
            pass
    return entry_display, dur_str


# =========================================================================
# Portfolio Name Mapping
# =========================================================================

# Full name -> 3-letter abbreviation
PORTFOLIO_SHORT_NAMES: dict[str, str] = {
    "conservative": "CON",
    "hybrid": "HYB",
    "smart": "SMT",
    "carver": "CVR",
    "max": "MAX",
}

# Portfolio flag letters (for CHSKM display)
PORTFOLIO_FLAG_LETTERS: dict[str, str] = {
    "conservative": "C",
    "hybrid": "H",
    "smart": "S",
    "carver": "K",
    "max": "M",
}

# All 5 portfolio keys in standard order
PORTFOLIO_KEYS: list[str] = ["conservative", "hybrid", "smart", "carver", "max"]

# All 5 portfolio short names in standard order
PORTFOLIO_NAMES: list[str] = ["CON", "HYB", "SMT", "CVR", "MAX"]


# =========================================================================
# Market Sort Helpers
# =========================================================================


def market_sort_key(symbol: str) -> tuple[int, str]:
    """Sort key for ordering positions by market: Europe, US, Crypto/Futures/Forex, Asia.

    Args:
        symbol: Trading symbol

    Returns: Tuple for sorting (priority, symbol)
    """
    if any(symbol.endswith(s) for s in _EUROPE_SUFFIXES[:5]):
        return (0, symbol)  # Europe first
    elif "-FUT" in symbol:
        return (2, symbol)  # Futures (same priority as crypto)
    elif "-USD" in symbol:
        return (2, symbol)  # Crypto
    elif "-FX" in symbol:
        return (3, symbol)  # Forex
    elif any(symbol.endswith(s) for s in (".T", ".SI", ".HK", ".NS")):
        return (4, symbol)  # Asia
    else:
        return (1, symbol)  # US stocks
