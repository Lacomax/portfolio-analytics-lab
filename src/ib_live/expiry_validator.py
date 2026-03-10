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

    # Our contract month: extract YYYYMM from IB's resolved YYYYMMDD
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
