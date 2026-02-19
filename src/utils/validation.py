#!/usr/bin/env python3
"""
Data Validation Utilities
=========================
Validates market data, signals, and trading parameters to ensure data quality.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class ValidationLevel(Enum):
    """Validation strictness levels."""

    STRICT = "strict"  # Fail on any issue
    NORMAL = "normal"  # Fail on critical issues only
    LENIENT = "lenient"  # Warn but don't fail


@dataclass
class ValidationResult:
    """Result of a validation check."""

    is_valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: dict[str, Any] = field(default_factory=dict)

    def add_error(self, msg: str) -> None:
        self.errors.append(msg)
        self.is_valid = False

    def add_warning(self, msg: str) -> None:
        self.warnings.append(msg)

    def merge(self, other: "ValidationResult") -> "ValidationResult":
        """Merge another validation result into this one."""
        return ValidationResult(
            is_valid=self.is_valid and other.is_valid,
            errors=self.errors + other.errors,
            warnings=self.warnings + other.warnings,
            info={**self.info, **other.info},
        )

    def __str__(self) -> str:
        status = "VALID" if self.is_valid else "INVALID"
        parts = [f"Status: {status}"]
        if self.errors:
            parts.append(f"Errors: {self.errors}")
        if self.warnings:
            parts.append(f"Warnings: {self.warnings}")
        return " | ".join(parts)


class OHLCVValidator:
    """
    Validates OHLCV market data for common issues.
    """

    def __init__(self, level: ValidationLevel = ValidationLevel.NORMAL):
        self.level = level

    def validate(self, df: pd.DataFrame, symbol: str = "UNKNOWN") -> ValidationResult:
        """
        Validate OHLCV DataFrame.

        Args:
            df: DataFrame with OHLCV columns
            symbol: Symbol for error messages

        Returns:
            ValidationResult with any issues found
        """
        result = ValidationResult(is_valid=True)

        # Check if DataFrame is empty
        if df.empty:
            result.add_error(f"{symbol}: DataFrame is empty")
            return result

        # Check required columns
        required_cols = ["open", "high", "low", "close", "volume"]
        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            # Try case-insensitive match
            df_cols_lower = {c.lower(): c for c in df.columns}
            for col in missing_cols:
                if col in df_cols_lower:
                    result.add_warning(
                        f"{symbol}: Column '{col}' has different case: '{df_cols_lower[col]}'"
                    )
                else:
                    result.add_error(f"{symbol}: Missing required column: {col}")

        if not result.is_valid:
            return result

        # Validate data types
        for col in required_cols:
            if col in df.columns and not np.issubdtype(df[col].dtype, np.number):  # pyright: ignore[reportArgumentType]
                result.add_error(f"{symbol}: Column '{col}' is not numeric")

        if not result.is_valid:
            return result

        # Check for NaN values
        nan_counts = df[required_cols].isna().sum()
        for col, count in nan_counts.items():
            if count > 0:
                pct = count / len(df) * 100
                if pct > 10:
                    result.add_error(
                        f"{symbol}: Column '{col}' has {pct:.1f}% NaN values"
                    )
                elif pct > 1:
                    result.add_warning(
                        f"{symbol}: Column '{col}' has {count} NaN values ({pct:.1f}%)"
                    )

        # Check OHLC relationships
        invalid_high = (df["high"] < df["low"]).sum()
        if invalid_high > 0:
            result.add_error(f"{symbol}: {invalid_high} bars have high < low")

        invalid_open = ((df["open"] > df["high"]) | (df["open"] < df["low"])).sum()
        if invalid_open > 0:
            result.add_warning(
                f"{symbol}: {invalid_open} bars have open outside H/L range"
            )

        invalid_close = ((df["close"] > df["high"]) | (df["close"] < df["low"])).sum()
        if invalid_close > 0:
            result.add_warning(
                f"{symbol}: {invalid_close} bars have close outside H/L range"
            )

        # Check for negative values
        negative_prices = (df[["open", "high", "low", "close"]] < 0).any().any()
        if negative_prices:
            result.add_error(f"{symbol}: Contains negative prices")

        negative_volume = (df["volume"] < 0).sum()
        if negative_volume > 0:
            result.add_error(f"{symbol}: {negative_volume} bars have negative volume")

        # Check for extreme values (possible data errors)
        for col in ["open", "high", "low", "close"]:
            returns = df[col].pct_change(fill_method=None).abs()
            extreme = (returns > 0.5).sum()  # 50% single-bar moves
            if extreme > 0:
                result.add_warning(
                    f"{symbol}: {extreme} extreme price moves (>50%) in '{col}'"
                )

        # Check for gaps in data
        if hasattr(df.index, "to_pydatetime") or isinstance(df.index, pd.DatetimeIndex):
            # Has datetime index
            df.index.to_series().diff()
            # This would need interval-specific logic

        # Add stats to info
        result.info = {
            "symbol": symbol,
            "rows": len(df),
            "date_range": f"{df.index[0]} to {df.index[-1]}" if len(df) > 0 else "N/A",
            "price_range": f"${df['low'].min():.2f} - ${df['high'].max():.2f}",
            "avg_volume": int(df["volume"].mean()) if "volume" in df.columns else 0,
        }

        return result


class SignalValidator:
    """
    Validates trading signals for consistency and safety.
    """

    def __init__(
        self,
        min_score: float = -100,
        max_score: float = 100,
        required_fields: list[str] | None = None,
    ):
        self.min_score = min_score
        self.max_score = max_score
        self.required_fields = required_fields or ["symbol", "score", "direction"]

    def validate(self, signal: dict[str, Any]) -> ValidationResult:
        """
        Validate a trading signal.

        Args:
            signal: Signal dictionary

        Returns:
            ValidationResult
        """
        result = ValidationResult(is_valid=True)

        # Check required fields
        for field_name in self.required_fields:
            if field_name not in signal:
                result.add_error(f"Missing required field: {field_name}")

        if not result.is_valid:
            return result

        # Validate score range
        score = signal.get("score", 0)
        if not isinstance(score, (int, float)):
            result.add_error(f"Score must be numeric, got {type(score)}")
        elif score < self.min_score or score > self.max_score:
            result.add_error(
                f"Score {score} out of range [{self.min_score}, {self.max_score}]"
            )

        # Validate direction
        direction = signal.get("direction", "").upper()
        valid_directions = ["LONG", "SHORT", "NEUTRAL", "BUY", "SELL", "HOLD"]
        if direction and direction not in valid_directions:
            result.add_warning(f"Unusual direction: {direction}")

        # Validate prices if present
        if "entry_price" in signal and "stop_loss" in signal:
            entry = signal["entry_price"]
            stop = signal["stop_loss"]
            if direction in ["LONG", "BUY"] and stop > entry:
                result.add_error(f"Long trade stop ({stop}) above entry ({entry})")
            elif direction in ["SHORT", "SELL"] and stop < entry:
                result.add_error(f"Short trade stop ({stop}) below entry ({entry})")

        # Validate risk/reward if present
        if "risk_reward" in signal:
            rr = signal["risk_reward"]
            if rr < 0:
                result.add_error(f"Negative risk/reward ratio: {rr}")
            elif rr < 1:
                result.add_warning(f"Risk/reward less than 1:1 ({rr:.2f})")

        return result


def validate_ohlcv(df: pd.DataFrame, symbol: str = "UNKNOWN") -> ValidationResult:
    """Quick validation of OHLCV data."""
    return OHLCVValidator().validate(df, symbol)


def validate_signal(signal: dict[str, Any]) -> ValidationResult:
    """Quick validation of a trading signal."""
    return SignalValidator().validate(signal)


if __name__ == "__main__":
    # Test OHLCV validation
    print("Testing OHLCV Validation...")
    df = pd.DataFrame(
        {
            "open": [100, 101, 102, 103, 104],
            "high": [102, 103, 104, 105, 106],
            "low": [99, 100, 101, 102, 103],
            "close": [101, 102, 103, 104, 105],
            "volume": [1000, 1100, 1200, 1300, 1400],
        }
    )
    result = validate_ohlcv(df, "TEST")
    print(result)

    # Test signal validation
    print("\nTesting Signal Validation...")
    signal = {
        "symbol": "AAPL",
        "score": 75,
        "direction": "LONG",
        "entry_price": 150.0,
        "stop_loss": 145.0,
        "target": 160.0,
        "risk_reward": 2.0,
    }
    result = validate_signal(signal)
    print(result)
