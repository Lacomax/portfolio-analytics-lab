"""
Configuration validation.

Fail-fast validation of raw config dictionaries loaded from YAML.
"""

import logging
from typing import Any

from .exceptions import ConfigValidationError

logger = logging.getLogger(__name__)


def validate_config(config: dict[str, Any]) -> None:
    """
    Validate config values have correct types and ranges.

    This function performs fail-fast validation:
    - Type validation: Ensures numeric values are numbers, not strings
    - Range validation: Ensures values are within acceptable bounds
    - Order validation: Ensures ordered thresholds are in correct sequence

    Args:
        config: Raw config dictionary loaded from YAML

    Raises:
        ConfigValidationError: If any validation check fails

    Examples of issues caught:
        - timing.scan_interval_seconds = 0 (would cause infinite loop)
        - indicators.atr_period = 0 (would cause division by zero)
        - positions.max_position_pct = 1.5 (should be 0-1)
        - vix_thresholds not in ascending order
    """
    errors: list[str] = []

    # =========================================================================
    # TIMING VALIDATION (Critical: prevents infinite loops)
    # =========================================================================
    timing = config.get("timing", {})

    scan_interval = timing.get("scan_interval_seconds", 60)
    if not isinstance(scan_interval, (int, float)):
        errors.append(
            f"timing.scan_interval_seconds must be a number, got {type(scan_interval).__name__}: {scan_interval}"
        )
    elif scan_interval <= 0:
        errors.append(
            f"timing.scan_interval_seconds must be > 0 to avoid infinite loop, got {scan_interval}"
        )

    cooldown_minutes = timing.get("cooldown_minutes", 30)
    if not isinstance(cooldown_minutes, (int, float)):
        errors.append(
            f"timing.cooldown_minutes must be a number, got {type(cooldown_minutes).__name__}: {cooldown_minutes}"
        )
    elif cooldown_minutes < 0:
        errors.append(f"timing.cooldown_minutes must be >= 0, got {cooldown_minutes}")

    price_cache = timing.get("price_cache_seconds", 30)
    if not isinstance(price_cache, (int, float)):
        errors.append(
            f"timing.price_cache_seconds must be a number, got {type(price_cache).__name__}: {price_cache}"
        )
    elif price_cache < 0:
        errors.append(f"timing.price_cache_seconds must be >= 0, got {price_cache}")

    # =========================================================================
    # INDICATORS VALIDATION (Critical: prevents division by zero)
    # =========================================================================
    indicators = config.get("indicators", {})

    atr_period = indicators.get("atr_period", 14)
    if not isinstance(atr_period, int):
        errors.append(
            f"indicators.atr_period must be an int, got {type(atr_period).__name__}: {atr_period}"
        )
    elif atr_period <= 0:
        errors.append(
            f"indicators.atr_period must be > 0 to avoid division by zero, got {atr_period}"
        )

    rsi_period = indicators.get("rsi_period", 14)
    if not isinstance(rsi_period, int):
        errors.append(
            f"indicators.rsi_period must be an int, got {type(rsi_period).__name__}: {rsi_period}"
        )
    elif rsi_period <= 0:
        errors.append(f"indicators.rsi_period must be > 0, got {rsi_period}")

    # Other indicator periods that must be positive integers
    for period_name in [
        "sma_fast",
        "sma_medium",
        "sma_slow",
        "ema_fast",
        "ema_medium",
        "ema_trend",
        "macd_fast",
        "macd_slow",
        "macd_signal",
        "bollinger_period",
        "volume_avg_bars",
        "efficiency_ratio_period",
    ]:
        period_value = indicators.get(period_name)
        if period_value is not None:
            if not isinstance(period_value, int):
                errors.append(
                    f"indicators.{period_name} must be an int, got {type(period_value).__name__}: {period_value}"
                )
            elif period_value <= 0:
                errors.append(f"indicators.{period_name} must be > 0, got {period_value}")

    bollinger_std = indicators.get("bollinger_std", 2.0)
    if not isinstance(bollinger_std, (int, float)):
        errors.append(
            f"indicators.bollinger_std must be a number, got {type(bollinger_std).__name__}: {bollinger_std}"
        )
    elif bollinger_std <= 0:
        errors.append(f"indicators.bollinger_std must be > 0, got {bollinger_std}")

    # =========================================================================
    # FRACTION RANGE VALIDATION (0 to 1)
    # These config values are stored as fractions (e.g. 0.15 = 15%).
    # =========================================================================
    fraction_fields = [
        (
            "positions.max_position_pct",
            config.get("positions", {}).get("max_position_pct"),
        ),
        (
            "risk.correlation_threshold_stock",
            config.get("risk", {}).get("correlation_threshold_stock"),
        ),
        (
            "crypto.correlation_threshold",
            config.get("crypto", {}).get("correlation_threshold"),
        ),
        ("carver.max_position_pct", config.get("carver", {}).get("max_position_pct")),
        (
            "entry.min_efficiency_ratio",
            config.get("entry", {}).get("min_efficiency_ratio"),
        ),
    ]

    for path, value in fraction_fields:
        if value is not None:
            if not isinstance(value, (int, float)):
                errors.append(f"{path} must be a number, got {type(value).__name__}: {value}")
            elif not 0 <= value <= 1:
                errors.append(f"{path} must be between 0 and 1, got {value}")

    # =========================================================================
    # PERCENTAGE RANGE VALIDATION (0 to 100)
    # These config values are stored as whole percentages (e.g. 1.0 = 1%),
    # and the code divides by 100 when using them as multipliers.
    # =========================================================================
    percent_fields = [
        ("carver.atr_risk_pct", config.get("carver", {}).get("atr_risk_pct")),
    ]

    for path, value in percent_fields:
        if value is not None:
            if not isinstance(value, (int, float)):
                errors.append(f"{path} must be a number, got {type(value).__name__}: {value}")
            elif not 0 <= value <= 100:
                errors.append(f"{path} must be between 0 and 100, got {value}")

    # =========================================================================
    # VIX THRESHOLDS ORDER VALIDATION (must be ascending)
    # =========================================================================
    vix = config.get("vix_thresholds", {})
    if vix:
        vix_low = vix.get("low", 15)
        vix_moderate = vix.get("moderate", 20)
        vix_elevated = vix.get("elevated", 25)
        vix_high = vix.get("high", 30)
        vix_panic = vix.get("panic", 35)

        # Type validation
        for name, val in [
            ("low", vix_low),
            ("moderate", vix_moderate),
            ("elevated", vix_elevated),
            ("high", vix_high),
            ("panic", vix_panic),
        ]:
            if not isinstance(val, (int, float)):
                errors.append(
                    f"vix_thresholds.{name} must be a number, got {type(val).__name__}: {val}"
                )

        # Order validation
        thresholds = [vix_low, vix_moderate, vix_elevated, vix_high, vix_panic]
        if all(isinstance(t, int | float) for t in thresholds) and thresholds != sorted(thresholds):
            errors.append(
                f"vix_thresholds must be in ascending order (low < moderate < elevated < high < panic), got: {thresholds}"
            )

    # =========================================================================
    # POSITIONS VALIDATION
    # =========================================================================
    positions = config.get("positions", {})

    max_total = positions.get("max_total", 10)
    if not isinstance(max_total, int):
        errors.append(
            f"positions.max_total must be an int, got {type(max_total).__name__}: {max_total}"
        )
    elif max_total < 1:
        errors.append(f"positions.max_total must be >= 1, got {max_total}")

    max_stocks = positions.get("max_stocks", 9)
    if not isinstance(max_stocks, int):
        errors.append(
            f"positions.max_stocks must be an int, got {type(max_stocks).__name__}: {max_stocks}"
        )
    elif max_stocks < 0:
        errors.append(f"positions.max_stocks must be >= 0, got {max_stocks}")

    max_crypto = positions.get("max_crypto", 4)
    if not isinstance(max_crypto, int):
        errors.append(
            f"positions.max_crypto must be an int, got {type(max_crypto).__name__}: {max_crypto}"
        )
    elif max_crypto < 0:
        errors.append(f"positions.max_crypto must be >= 0, got {max_crypto}")

    # =========================================================================
    # EXIT VALIDATION
    # =========================================================================
    exit_config = config.get("exit", {})

    breakeven_pct = exit_config.get("breakeven_pct", 0.75)
    if not isinstance(breakeven_pct, (int, float)):
        errors.append(
            f"exit.breakeven_pct must be a number, got {type(breakeven_pct).__name__}: {breakeven_pct}"
        )
    elif breakeven_pct < 0:
        errors.append(f"exit.breakeven_pct must be >= 0, got {breakeven_pct}")

    trailing_stop = exit_config.get("trailing_stop", {})
    for asset_type in ["stock", "crypto", "leveraged"]:
        ts_value = trailing_stop.get(asset_type)
        if ts_value is not None:
            if not isinstance(ts_value, (int, float)):
                errors.append(
                    f"exit.trailing_stop.{asset_type} must be a number, got {type(ts_value).__name__}: {ts_value}"
                )
            elif ts_value <= 0:
                errors.append(f"exit.trailing_stop.{asset_type} must be > 0, got {ts_value}")

    # =========================================================================
    # CIRCUIT BREAKERS VALIDATION
    # =========================================================================
    cb = config.get("circuit_breakers", {})
    if cb:
        daily_loss = cb.get("daily_loss_pct", 2.0)
        if not isinstance(daily_loss, (int, float)):
            errors.append(
                f"circuit_breakers.daily_loss_pct must be a number, got {type(daily_loss).__name__}: {daily_loss}"
            )
        elif daily_loss <= 0:
            errors.append(f"circuit_breakers.daily_loss_pct must be > 0, got {daily_loss}")

        weekly_loss = cb.get("weekly_loss_pct", 5.0)
        if not isinstance(weekly_loss, (int, float)):
            errors.append(
                f"circuit_breakers.weekly_loss_pct must be a number, got {type(weekly_loss).__name__}: {weekly_loss}"
            )
        elif weekly_loss <= 0:
            errors.append(f"circuit_breakers.weekly_loss_pct must be > 0, got {weekly_loss}")

        max_dd = cb.get("max_drawdown_pct", 10.0)
        if not isinstance(max_dd, (int, float)):
            errors.append(
                f"circuit_breakers.max_drawdown_pct must be a number, got {type(max_dd).__name__}: {max_dd}"
            )
        elif max_dd <= 0:
            errors.append(f"circuit_breakers.max_drawdown_pct must be > 0, got {max_dd}")

        # Circuit breaker thresholds should be in ascending order
        if all(isinstance(v, int | float) for v in [daily_loss, weekly_loss, max_dd]) and not (
            daily_loss <= weekly_loss <= max_dd
        ):
            errors.append(
                f"circuit_breakers thresholds should be in ascending order (daily <= weekly <= max_drawdown), got: daily={daily_loss}, weekly={weekly_loss}, max_dd={max_dd}"
            )

        vix_halt = cb.get("vix_halt_level", 35.0)
        if not isinstance(vix_halt, (int, float)):
            errors.append(
                f"circuit_breakers.vix_halt_level must be a number, got {type(vix_halt).__name__}: {vix_halt}"
            )
        elif vix_halt <= 0:
            errors.append(f"circuit_breakers.vix_halt_level must be > 0, got {vix_halt}")

        portfolio_heat = cb.get("portfolio_heat_max_pct", 6.0)
        if not isinstance(portfolio_heat, (int, float)):
            errors.append(
                f"circuit_breakers.portfolio_heat_max_pct must be a number, got {type(portfolio_heat).__name__}: {portfolio_heat}"
            )
        elif portfolio_heat <= 0 or portfolio_heat > 100:
            errors.append(
                f"circuit_breakers.portfolio_heat_max_pct must be between 0 and 100, got {portfolio_heat}"
            )

    # =========================================================================
    # RISK VALIDATION
    # =========================================================================
    risk = config.get("risk", {})

    daily_loss_limit = risk.get("daily_loss_limit_pct", -3.0)
    if not isinstance(daily_loss_limit, (int, float)):
        errors.append(
            f"risk.daily_loss_limit_pct must be a number, got {type(daily_loss_limit).__name__}: {daily_loss_limit}"
        )
    elif daily_loss_limit > 0:
        errors.append(
            f"risk.daily_loss_limit_pct should be negative (loss limit), got {daily_loss_limit}"
        )

    emergency_dd = risk.get("emergency_drawdown_pct", 10.0)
    if not isinstance(emergency_dd, (int, float)):
        errors.append(
            f"risk.emergency_drawdown_pct must be a number, got {type(emergency_dd).__name__}: {emergency_dd}"
        )
    elif emergency_dd <= 0 or emergency_dd > 100:
        errors.append(f"risk.emergency_drawdown_pct must be between 0 and 100, got {emergency_dd}")

    # =========================================================================
    # ENTRY VALIDATION
    # =========================================================================
    entry = config.get("entry", {})

    min_rr = entry.get("min_risk_reward", 1.1)
    if not isinstance(min_rr, (int, float)):
        errors.append(
            f"entry.min_risk_reward must be a number, got {type(min_rr).__name__}: {min_rr}"
        )
    elif min_rr <= 0:
        errors.append(f"entry.min_risk_reward must be > 0, got {min_rr}")

    # =========================================================================
    # DAEMON VALIDATION
    # =========================================================================
    daemon = config.get("daemon", {})

    heartbeat_timeout = daemon.get("heartbeat_timeout_seconds", 360)
    if not isinstance(heartbeat_timeout, (int, float)):
        errors.append(
            f"daemon.heartbeat_timeout_seconds must be a number, got {type(heartbeat_timeout).__name__}: {heartbeat_timeout}"
        )
    elif heartbeat_timeout <= 0:
        errors.append(f"daemon.heartbeat_timeout_seconds must be > 0, got {heartbeat_timeout}")

    daemon_scan_interval = daemon.get("scan_interval_seconds", 300)
    if not isinstance(daemon_scan_interval, (int, float)):
        errors.append(
            f"daemon.scan_interval_seconds must be a number, got {type(daemon_scan_interval).__name__}: {daemon_scan_interval}"
        )
    elif daemon_scan_interval <= 0:
        errors.append(f"daemon.scan_interval_seconds must be > 0, got {daemon_scan_interval}")

    # =========================================================================
    # SCORING WEIGHTS VALIDATION (must sum to ~1.0)
    # =========================================================================
    scoring = config.get("scoring", {})

    for weights_key in ["weights_trending", "weights_ranging"]:
        weights = scoring.get(weights_key, {})
        if weights:
            weight_values = []
            for component in ["trend", "momentum", "volatility", "volume", "reversion"]:
                w = weights.get(component, 0)
                if not isinstance(w, (int, float)):
                    errors.append(
                        f"scoring.{weights_key}.{component} must be a number, got {type(w).__name__}: {w}"
                    )
                elif w < 0 or w > 1:
                    errors.append(
                        f"scoring.{weights_key}.{component} must be between 0 and 1, got {w}"
                    )
                else:
                    weight_values.append(w)

            if len(weight_values) == 5:
                total = sum(weight_values)
                if not 0.99 <= total <= 1.01:  # Allow small floating point tolerance
                    errors.append(f"scoring.{weights_key} weights must sum to 1.0, got {total:.4f}")

    # =========================================================================
    # CARVER VALIDATION
    # =========================================================================
    carver = config.get("carver", {})

    atr_multiplier = carver.get("atr_multiplier", 1.5)
    if atr_multiplier is not None:
        if not isinstance(atr_multiplier, (int, float)):
            errors.append(
                f"carver.atr_multiplier must be a number, got {type(atr_multiplier).__name__}: {atr_multiplier}"
            )
        elif atr_multiplier <= 0:
            errors.append(f"carver.atr_multiplier must be > 0, got {atr_multiplier}")

    kelly_max = carver.get("kelly_max_fraction", 0.10)
    if kelly_max is not None:
        if not isinstance(kelly_max, (int, float)):
            errors.append(
                f"carver.kelly_max_fraction must be a number, got {type(kelly_max).__name__}: {kelly_max}"
            )
        elif kelly_max <= 0 or kelly_max > 1:
            errors.append(f"carver.kelly_max_fraction must be between 0 and 1, got {kelly_max}")

    # =========================================================================
    # CONSTANTS VALIDATION
    # =========================================================================
    constants = config.get("constants", {})

    trading_days = constants.get("trading_days_per_year", 252)
    if not isinstance(trading_days, int):
        errors.append(
            f"constants.trading_days_per_year must be an int, got {type(trading_days).__name__}: {trading_days}"
        )
    elif trading_days <= 0:
        errors.append(f"constants.trading_days_per_year must be > 0, got {trading_days}")

    # =========================================================================
    # DATA SOURCE VALIDATION
    # =========================================================================
    data_source = config.get("data_source", {})

    primary = data_source.get("primary", "auto")
    if primary not in ["auto", "ibkr", "yahoo"]:
        errors.append(f"data_source.primary must be 'auto', 'ibkr', or 'yahoo', got '{primary}'")

    ibkr = data_source.get("ibkr", {})
    ibkr_port = ibkr.get("port", 4002)
    if not isinstance(ibkr_port, int):
        errors.append(
            f"data_source.ibkr.port must be an int, got {type(ibkr_port).__name__}: {ibkr_port}"
        )
    elif ibkr_port <= 0 or ibkr_port > 65535:
        errors.append(f"data_source.ibkr.port must be between 1 and 65535, got {ibkr_port}")

    # =========================================================================
    # CORRELATED PAIRS SYMMETRY CHECK (non-fatal warning)
    # =========================================================================
    from src.core.symbol_registry import validate_correlated_pairs

    issues = validate_correlated_pairs()
    if issues:
        logger.warning("CORRELATED_PAIRS asymmetry: %s", issues)

    # =========================================================================
    # RAISE IF ERRORS
    # =========================================================================
    if errors:
        raise ConfigValidationError(
            "Config validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
        )
