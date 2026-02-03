"""
Math Utilities for Trading Bot

Safe mathematical operations to prevent runtime errors like ZeroDivisionError.

Usage:
    from src.utils.math_utils import safe_divide, safe_pct_change

    # Safe division with default fallback
    ratio = safe_divide(profit, cost, default=0)

    # Percentage change
    pct = safe_pct_change(new_value, old_value)
"""

# Type alias for numeric values (int or float)
Number = int | float


def safe_divide(numerator: Number, denominator: Number, default: Number = 0) -> float:
    """
    Safe division avoiding ZeroDivisionError.

    Args:
        numerator: The value to divide
        denominator: The value to divide by
        default: Value to return if denominator is zero or None

    Returns:
        numerator / denominator, or default if division not possible

    Examples:
        >>> safe_divide(10, 2)
        5.0
        >>> safe_divide(10, 0)
        0
        >>> safe_divide(10, 0, default=-1)
        -1
        >>> safe_divide(10, None)
        0
    """
    if denominator is None or denominator == 0:
        return float(default)
    return float(numerator) / float(denominator)


def safe_pct_change(new_value: Number, old_value: Number, default: Number = 0) -> float:
    """
    Calculate percentage change safely.

    Args:
        new_value: Current value
        old_value: Previous value (base for percentage)
        default: Value to return if old_value is zero or None

    Returns:
        Percentage change as decimal (0.1 = 10%), or default if not calculable

    Examples:
        >>> safe_pct_change(110, 100)
        0.1
        >>> safe_pct_change(50, 100)
        -0.5
        >>> safe_pct_change(100, 0)
        0
    """
    if old_value is None or old_value == 0:
        return float(default)
    return (float(new_value) - float(old_value)) / float(old_value)


def safe_ratio(
    part: Number, whole: Number, default: Number = 0, as_percentage: bool = False
) -> float:
    """
    Calculate ratio of part to whole safely.

    Args:
        part: The numerator (part of the whole)
        whole: The denominator (total)
        default: Value to return if whole is zero or None
        as_percentage: If True, multiply by 100

    Returns:
        Ratio as decimal or percentage, or default if not calculable

    Examples:
        >>> safe_ratio(25, 100)
        0.25
        >>> safe_ratio(25, 100, as_percentage=True)
        25.0
        >>> safe_ratio(10, 0)
        0
    """
    # Check for division failure explicitly (not by comparing result to default)
    if whole is None or whole == 0:
        return float(default)

    result = float(part) / float(whole)
    if as_percentage:
        return result * 100
    return result


def clamp(value: Number, min_val: Number, max_val: Number) -> Number:
    """
    Clamp a value between minimum and maximum bounds.

    Args:
        value: The value to clamp
        min_val: Minimum allowed value
        max_val: Maximum allowed value

    Returns:
        Value clamped to [min_val, max_val]

    Examples:
        >>> clamp(5, 0, 10)
        5
        >>> clamp(-5, 0, 10)
        0
        >>> clamp(15, 0, 10)
        10
    """
    return max(min_val, min(value, max_val))
