"""
Signal Validation Module
========================
Validates trading signals before caching/storage to prevent bad data propagation.

FIX (2026-02-05): Created to centralize signal validation logic.
Previously, signal caches would accept and save NaN values, which then
caused downstream trading logic to make bad decisions.

Usage:
    from src.signals.validation import validate_signal, is_valid_signal

    # Before caching
    if validate_signal(signal_dict):
        cache[symbol] = signal_dict
    else:
        logger.warning(f"Rejected invalid signal for {symbol}")

    # When reading from cache
    cached = cache.get(symbol)
    if cached and is_valid_signal(cached):
        return cached
    return None  # Invalid cached data
"""

from __future__ import annotations

import logging
import math
from typing import Any, TypeGuard

logger = logging.getLogger(__name__)

# Valid directions per unified_scorer.py
VALID_DIRECTIONS = frozenset(["STRONG_LONG", "LONG", "NEUTRAL", "SHORT", "STRONG_SHORT"])

# Valid entry qualities per unified_scorer.py
VALID_ENTRY_QUALITIES = frozenset(["EXCELLENT", "GOOD", "FAIR", "POOR"])

# Score range per unified_scorer.py (-100 to +100)
MIN_SCORE = -100.0
MAX_SCORE = 100.0

# Reasonable R:R bounds (0.5 to 10.0 based on historical analysis)
MIN_RR_RATIO = 0.5
MAX_RR_RATIO = 10.0


def _is_nan_or_none(value: Any) -> bool:
    """Check if value is NaN, None, or not a valid number."""
    if value is None:
        return True
    if isinstance(value, float):
        return math.isnan(value) or math.isinf(value)
    return not isinstance(value, (int, float))


def _is_valid_number(value: Any) -> TypeGuard[float]:
    """TypeGuard: True if value is a finite int/float (narrows to float for mypy).

    Used instead of `_is_nan_or_none(x) ... float(x)  # type: ignore` to let
    mypy narrow the type after the guard, removing per-site type:ignore
    suppressions.
    """
    if not isinstance(value, (int, float)):
        return False
    return not (isinstance(value, float) and (math.isnan(value) or math.isinf(value)))


def validate_signal(
    signal: dict[str, Any],
    symbol: str | None = None,
    strict: bool = True,
    log_rejections: bool = True,
) -> bool:
    """
    Validate a signal dictionary before caching.

    Args:
        signal: Signal dictionary with score, direction, price, etc.
        symbol: Symbol name (for logging, extracted from signal if not provided)
        strict: If True, reject signals with any suspicious values
                If False, only reject signals with definitely invalid values
        log_rejections: If True, log warnings for rejected signals

    Returns:
        True if signal is valid and safe to cache, False otherwise.

    Required fields (always validated):
        - score: Must be float in [-100, 100] range, not NaN
        - direction: Must be one of VALID_DIRECTIONS
        - entry_quality: Must be one of VALID_ENTRY_QUALITIES
        - price: Must be positive number, not NaN

    Optional fields (validated if present):
        - stop_loss: Must be positive number, not NaN
        - target: Must be positive number, not NaN
        - risk_reward: Must be positive number in reasonable range, not NaN
    """
    if signal is None or not isinstance(signal, dict):
        if log_rejections:
            logger.warning("[SIGNAL_REJECT] Signal is None or not a dict")
        return False

    # Extract symbol for logging
    sym = symbol or signal.get("symbol", "UNKNOWN")

    # Validate score (CRITICAL - most common source of bad data)
    score = signal.get("score")
    if not _is_valid_number(score):
        if log_rejections:
            logger.warning(f"[SIGNAL_REJECT] {sym} - Score is NaN/None/invalid: {score}")
        return False

    if not (MIN_SCORE <= score <= MAX_SCORE):
        if log_rejections:
            logger.warning(
                f"[SIGNAL_REJECT] {sym} - Score {score} out of range [{MIN_SCORE}, {MAX_SCORE}]"
            )
        return False

    # Validate direction
    direction = signal.get("direction")
    if direction not in VALID_DIRECTIONS:
        if log_rejections:
            logger.warning(f"[SIGNAL_REJECT] {sym} - Invalid direction: {direction}")
        return False

    # Validate entry quality
    entry_quality = signal.get("entry_quality")
    if entry_quality not in VALID_ENTRY_QUALITIES:
        if log_rejections:
            logger.warning(f"[SIGNAL_REJECT] {sym} - Invalid entry_quality: {entry_quality}")
        return False

    # Validate price (can be 'price' or 'entry_price' depending on context)
    # Use `is not None` to avoid treating price=0.0 as missing (Audit v8 H09)
    price = signal.get("price") if signal.get("price") is not None else signal.get("entry_price")
    if not _is_valid_number(price) or price <= 0:
        if log_rejections:
            logger.warning(f"[SIGNAL_REJECT] {sym} - Invalid price: {price}")
        return False

    # Validate stop_loss if present
    stop_loss = signal.get("stop_loss")
    if stop_loss is not None and (_is_nan_or_none(stop_loss) or stop_loss <= 0):
        if log_rejections:
            logger.warning(f"[SIGNAL_REJECT] {sym} - Invalid stop_loss: {stop_loss}")
        return False

    # Validate target if present
    target = signal.get("target")
    if target is not None and (_is_nan_or_none(target) or target <= 0):
        if log_rejections:
            logger.warning(f"[SIGNAL_REJECT] {sym} - Invalid target: {target}")
        return False

    # Validate risk_reward if present
    risk_reward = signal.get("risk_reward")
    if risk_reward is not None:
        if _is_nan_or_none(risk_reward):
            if log_rejections:
                logger.warning(f"[SIGNAL_REJECT] {sym} - Invalid risk_reward: {risk_reward}")
            return False
        if strict and (risk_reward < MIN_RR_RATIO or risk_reward > MAX_RR_RATIO):
            if log_rejections:
                logger.warning(
                    f"[SIGNAL_REJECT] {sym} - Risk/reward {risk_reward:.2f} outside "
                    f"reasonable range [{MIN_RR_RATIO}, {MAX_RR_RATIO}]"
                )
            return False

    # Cross-validate price/stop/target consistency if all present
    if strict and stop_loss is not None and target is not None:
        is_long = direction in ("LONG", "STRONG_LONG")
        if is_long:
            # For long: stop < price < target
            if stop_loss >= price:
                if log_rejections:
                    logger.warning(
                        f"[SIGNAL_REJECT] {sym} - Long but stop_loss {stop_loss:.2f} >= price {price:.2f}"
                    )
                return False
            if target <= price:
                if log_rejections:
                    logger.warning(
                        f"[SIGNAL_REJECT] {sym} - Long but target {target:.2f} <= price {price:.2f}"
                    )
                return False
        elif direction in ("SHORT", "STRONG_SHORT"):
            # For short: target < price < stop
            if stop_loss <= price:
                if log_rejections:
                    logger.warning(
                        f"[SIGNAL_REJECT] {sym} - Short but stop_loss {stop_loss:.2f} <= price {price:.2f}"
                    )
                return False
            if target >= price:
                if log_rejections:
                    logger.warning(
                        f"[SIGNAL_REJECT] {sym} - Short but target {target:.2f} >= price {price:.2f}"
                    )
                return False

    return True


def is_valid_signal(signal: dict[str, Any], log_rejections: bool = False) -> bool:
    """
    Quick validation check for cached signals (non-strict mode).

    Use this when reading from cache - allows more lenient validation
    since strict validation was already done when caching.

    Args:
        signal: Signal dictionary to validate
        log_rejections: If True, log warnings for invalid signals

    Returns:
        True if signal has valid critical fields (score, direction, price)
    """
    return validate_signal(signal, strict=False, log_rejections=log_rejections)


def sanitize_signal(signal: dict[str, Any]) -> dict[str, Any] | None:
    """
    Attempt to sanitize a signal by removing/fixing invalid fields.

    If critical fields are invalid, returns None.
    If only optional fields are invalid, removes them and returns cleaned signal.

    Args:
        signal: Signal dictionary to sanitize

    Returns:
        Sanitized signal dict, or None if not salvageable
    """
    if signal is None or not isinstance(signal, dict):
        return None

    # Check critical fields - if any are bad, signal is not salvageable
    score = signal.get("score")
    if not _is_valid_number(score) or not (MIN_SCORE <= score <= MAX_SCORE):
        return None

    direction = signal.get("direction")
    if direction not in VALID_DIRECTIONS:
        return None

    price = signal.get("price") or signal.get("entry_price")
    if not _is_valid_number(price) or price <= 0:
        return None

    # Create cleaned copy
    cleaned = signal.copy()

    # Clean optional fields
    optional_numeric = ["stop_loss", "target", "risk_reward", "confidence", "atr"]
    for field in optional_numeric:
        if field in cleaned and _is_nan_or_none(cleaned[field]):
            del cleaned[field]

    # Fix entry_quality if invalid (score narrowed to float above)
    if cleaned.get("entry_quality") not in VALID_ENTRY_QUALITIES:
        abs_score = abs(score)
        if abs_score >= 60:
            cleaned["entry_quality"] = "EXCELLENT"
        elif abs_score >= 40:
            cleaned["entry_quality"] = "GOOD"
        elif abs_score >= 20:
            cleaned["entry_quality"] = "FAIR"
        else:
            cleaned["entry_quality"] = "POOR"

    return cleaned
