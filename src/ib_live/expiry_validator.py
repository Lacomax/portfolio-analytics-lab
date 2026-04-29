"""Futures expiry date validator — compares our rules against IB contract details.

After IB qualifies a futures contract, it returns the actual
``lastTradeDateOrContractMonth`` (YYYYMMDD).  This module compares that
date against our locally-calculated expiry from ``futures_roll.get_expiry_date()``
and alerts when the delta exceeds a tolerance (default 2 days).

Usage::

    from src.ib_live.expiry_validator import validate_futures_expiry

    validate_futures_expiry(
        symbol="ZW-FUT",
        contract=qualified_contract,
        validation_cache=cache_dict,
        log=logger,
        notify_fn=telegram.send,
    )
"""

from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

from src.core.futures_roll import get_expiry_date
from src.core.symbol_registry import get_contract_spec

logger = logging.getLogger(__name__)

# Maximum acceptable delta between our calculated expiry and IB's last trade date.
# >2 days likely means our expiry_rule is wrong (not just a holiday shift).
MAX_ACCEPTABLE_DELTA_DAYS = 2

# CME futures month codes (used in IB ``localSymbol`` like "MCLM6" = MCL June 2026).
# Source: CME Group standard month-code convention.
_FUTURES_MONTH_CODES: dict[str, int] = {
    "F": 1, "G": 2, "H": 3, "J": 4, "K": 5, "M": 6,
    "N": 7, "Q": 8, "U": 9, "V": 10, "X": 11, "Z": 12,
}  # fmt: skip


def validate_futures_expiry(
    symbol: str,
    contract: Any,
    validation_cache: dict[str, bool],
    log: logging.Logger | None = None,
    notify_fn: Callable[[str], None] | None = None,
) -> None:
    """Compare our calculated expiry date against IB's actual last trade date.

    Args:
        symbol: Yahoo-format symbol (e.g. ``"ZW-FUT"``).
        contract: Qualified IB contract (must have ``lastTradeDateOrContractMonth``).
        validation_cache: Mutable dict to prevent duplicate alerts.
            Key = ``"SYMBOL_YYYYMMDD"``, value = True.
        log: Logger instance (falls back to module logger).
        notify_fn: Optional callback for Telegram alerts (HTML format).
    """
    _log = log or logger

    # Only validate futures
    sec_type = getattr(contract, "secType", "")
    if sec_type != "FUT":
        return

    # Extract IB's resolved date
    ib_date_str = getattr(contract, "lastTradeDateOrContractMonth", "")
    if not ib_date_str:
        return

    # Build cache key (symbol + IB's resolved date)
    cache_key = f"{symbol}_{ib_date_str}"
    if cache_key in validation_cache:
        return
    validation_cache[cache_key] = True

    # Parse IB date (YYYYMMDD after qualification, or YYYYMM if unresolved)
    ib_date = _parse_ib_date(ib_date_str)
    if ib_date is None:
        _log.debug("Cannot parse IB date %r for %s — skipping validation", ib_date_str, symbol)
        return

    # Look up our expiry rule
    spec = get_contract_spec(symbol)
    if spec is None:
        return

    expiry_rule = spec.expiry_rule or "third_friday"

    # Resolve contract month. For families that terminate in the prior calendar
    # month (e.g. NYMEX crude CL/MCL), ``ib_date_str[:6]`` is wrong by one month.
    # Prefer ``localSymbol`` (e.g. "MCLM6") which is the canonical contract-month
    # label; fall back to the LTD prefix when the symbol is missing or
    # unparseable.
    local_symbol = getattr(contract, "localSymbol", "") or ""
    contract_month = _contract_month_from_local_symbol(local_symbol, ib_date_str)
    if contract_month is None:
        contract_month = ib_date_str[:6]

    try:
        our_date = get_expiry_date(contract_month, expiry_rule)
    except ValueError:
        _log.debug(
            "Cannot compute expiry for %s month=%s rule=%s", symbol, contract_month, expiry_rule
        )
        return

    delta_days = abs((ib_date - our_date).days)

    if delta_days > MAX_ACCEPTABLE_DELTA_DAYS:
        msg = (
            f"EXPIRY MISMATCH: {symbol} ({contract_month}) — "
            f"our rule '{expiry_rule}' = {our_date}, IB = {ib_date}, "
            f"delta = {delta_days}d"
        )
        _log.warning(msg)
        if notify_fn:
            try:
                notify_fn(
                    f"<b>FUTURES EXPIRY MISMATCH</b>\n\n"
                    f"Symbol: {symbol}\n"
                    f"Contract: {contract_month}\n"
                    f"Our expiry: {our_date} ({expiry_rule})\n"
                    f"IB expiry: {ib_date}\n"
                    f"Delta: {delta_days} day(s)\n\n"
                    f"<b>ACTION NEEDED</b>: expiry_rule may be wrong.\n"
                    f"Roll timing could be off by {delta_days} days."
                )
            except Exception:
                _log.debug("Failed to send expiry mismatch notification", exc_info=True)
    elif delta_days > 0:
        _log.info(
            "Expiry OK (minor delta): %s (%s) — ours=%s, IB=%s, delta=%dd",
            symbol,
            contract_month,
            our_date,
            ib_date,
            delta_days,
        )
    else:
        _log.debug("Expiry validated: %s (%s) = %s ✓", symbol, contract_month, our_date)


def _parse_ib_date(date_str: str) -> date | None:
    """Parse IB's lastTradeDateOrContractMonth field.

    After ``qualifyContracts()``, IB resolves to YYYYMMDD format.
    Before resolution, it may remain as YYYYMM.

    Returns:
        Parsed date, or None if format is unrecognized.
    """
    try:
        if len(date_str) == 8:
            return date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:8]))
        if len(date_str) == 6:
            # Unresolved YYYYMM — can't do exact comparison.
            # Return last day of month as approximation.
            import calendar

            year = int(date_str[:4])
            month = int(date_str[4:6])
            _, last_day = calendar.monthrange(year, month)
            return date(year, month, last_day)
    except (ValueError, IndexError):
        pass
    return None


def _contract_month_from_local_symbol(local_symbol: str, ib_date_str: str) -> str | None:
    """Extract YYYYMM contract-month from an IB ``localSymbol``.

    IB's ``localSymbol`` follows the CME convention ``ROOT + MONTH_CODE + YEAR``
    where ``MONTH_CODE`` is one letter (F/G/H/J/K/M/N/Q/U/V/X/Z) and ``YEAR`` is
    one digit. Example: ``"MCLM6"`` = MCL June 2026, ``"CLN6"`` = CL July 2026.

    The 1-digit year is ambiguous (M6 could be 2016, 2026, 2036, ...). We
    disambiguate by anchoring to the LTD year from ``ib_date_str``: pick the
    decade-of-LTD-year and snap the contract year to ±5 years of LTD year.

    Args:
        local_symbol: IB localSymbol string. Empty / unparseable returns None.
        ib_date_str: IB ``lastTradeDateOrContractMonth`` (YYYYMMDD or YYYYMM)
            used as the year anchor.

    Returns:
        ``"YYYYMM"`` contract-month string, or ``None`` if either input is
        unparseable.
    """
    if not local_symbol or not ib_date_str or len(ib_date_str) < 4:
        return None

    # The month code is the last alpha character; the year digit(s) follow.
    code_idx = -1
    for i in range(len(local_symbol) - 1, -1, -1):
        if local_symbol[i].isalpha():
            code_idx = i
            break
    if code_idx < 0 or code_idx == len(local_symbol) - 1:
        return None

    code = local_symbol[code_idx]
    if code not in _FUTURES_MONTH_CODES:
        return None
    month = _FUTURES_MONTH_CODES[code]

    year_digits = local_symbol[code_idx + 1 :]
    if not year_digits.isdigit():
        return None

    try:
        ltd_year = int(ib_date_str[:4])
    except ValueError:
        return None

    # Anchor the year: pick the candidate within ±5 years of LTD year.
    last_digit = int(year_digits[-1])
    candidate = (ltd_year // 10) * 10 + last_digit
    if candidate - ltd_year > 5:
        candidate -= 10
    elif ltd_year - candidate > 5:
        candidate += 10

    return f"{candidate:04d}{month:02d}"
