"""
Non-Linear Slippage Model for Backtests
=========================================
Realistic slippage calculation based on order size relative to daily volume.

Current problem:
- Fixed slippage (0.02%) is unrealistic
- Large orders have more market impact
- Small orders pay mostly spread, not impact

Non-linear model:
  Slippage = Base + (Size_Ratio)² × Impact_Factor + Asset_Penalty

Where:
- Base: Minimum slippage (spread)
- Size_Ratio: Order size / Daily volume
- Impact_Factor: Multiplier for market impact
- Asset_Penalty: Extra cost for crypto (wider spreads)

Example:
  $10K order on stock with $1M daily volume:
  - Size_ratio = 10K / 1M = 0.01 (1%)
  - Impact = (0.01)² × 0.1 = 0.00001 (0.001%)
  - Total = 0.02% + 0.001% = 0.021%

Usage:
    from backtests.utils.slippage_model import SlippageModel

    model = SlippageModel(model='non_linear')

    slippage = model.calculate(
        position_value=10000,
        avg_daily_volume=1000000,
        avg_price=100.0,
        is_crypto=False
    )
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class SlippageModelType(Enum):
    """Slippage model types."""
    FIXED = 'fixed'           # Fixed percentage
    LINEAR = 'linear'         # Linear with volume
    NON_LINEAR = 'non_linear' # Quadratic with volume (most realistic)


@dataclass
class SlippageConfig:
    """Configuration for slippage calculation."""

    # Model type
    model: SlippageModelType = SlippageModelType.NON_LINEAR

    # Fixed model
    fixed_pct: float = 0.0002  # 0.02%

    # Linear model
    linear_base_pct: float = 0.0001      # 0.01% base
    linear_impact_factor: float = 0.05   # 5% of size ratio

    # Non-linear model (recommended)
    nonlinear_base_pct: float = 0.0002      # 0.02% base (spread)
    nonlinear_impact_multiplier: float = 0.1  # Impact multiplier
    nonlinear_size_threshold: float = 0.01  # Only apply impact if > 1% of volume

    # Asset-specific penalties
    crypto_penalty: float = 0.0002   # +0.02% for crypto (wider spreads)
    leveraged_penalty: float = 0.0001  # +0.01% for leveraged ETFs

    # Caps
    max_slippage_pct: float = 0.01  # Cap at 1% (extreme cases)
    min_slippage_pct: float = 0.0001  # Minimum 0.01%


class SlippageModel:
    """
    Calculate realistic slippage for backtest trades.

    Supports multiple models:
    - Fixed: Constant percentage
    - Linear: Linear relationship with order size
    - Non-linear: Quadratic relationship (most realistic)
    """

    def __init__(self, config: Optional[SlippageConfig] = None):
        """
        Initialize slippage model.

        Args:
            config: SlippageConfig instance (or None for defaults)
        """
        self.config = config or SlippageConfig()

    @classmethod
    def from_dict(cls, config_dict: dict):
        """
        Create from configuration dictionary.

        Args:
            config_dict: Config dict from config.yaml

        Returns:
            SlippageModel instance
        """
        model_str = config_dict.get('model', 'non_linear')
        model_type = SlippageModelType(model_str)

        config = SlippageConfig(
            model=model_type,
            fixed_pct=config_dict.get('fixed_pct', 0.0002),
            linear_base_pct=config_dict.get('linear_base_pct', 0.0001),
            linear_impact_factor=config_dict.get('linear_impact_factor', 0.05),
            nonlinear_base_pct=config_dict.get('base_pct', 0.0002),
            nonlinear_impact_multiplier=config_dict.get('impact_multiplier', 0.1),
            nonlinear_size_threshold=config_dict.get('size_threshold', 0.01),
            crypto_penalty=config_dict.get('crypto_penalty', 0.0002),
            leveraged_penalty=config_dict.get('leveraged_penalty', 0.0001),
            max_slippage_pct=config_dict.get('max_slippage_pct', 0.01),
            min_slippage_pct=config_dict.get('min_slippage_pct', 0.0001),
        )

        return cls(config)

    def calculate(
        self,
        position_value: float,
        avg_daily_volume: float,
        avg_price: float,
        is_crypto: bool = False,
        is_leveraged: bool = False
    ) -> float:
        """
        Calculate slippage for a trade.

        Args:
            position_value: Dollar value of position
            avg_daily_volume: Average daily share volume
            avg_price: Average price per share
            is_crypto: True if cryptocurrency
            is_leveraged: True if leveraged ETF

        Returns:
            Slippage as decimal (e.g., 0.0002 = 0.02%)
        """
        if self.config.model == SlippageModelType.FIXED:
            slippage = self._calculate_fixed()

        elif self.config.model == SlippageModelType.LINEAR:
            slippage = self._calculate_linear(
                position_value, avg_daily_volume, avg_price
            )

        elif self.config.model == SlippageModelType.NON_LINEAR:
            slippage = self._calculate_nonlinear(
                position_value, avg_daily_volume, avg_price
            )

        else:
            logger.warning(f"Unknown slippage model: {self.config.model}, using fixed")
            slippage = self._calculate_fixed()

        # Add asset-specific penalties
        if is_crypto:
            slippage += self.config.crypto_penalty

        if is_leveraged:
            slippage += self.config.leveraged_penalty

        # Apply caps
        slippage = max(self.config.min_slippage_pct, slippage)
        slippage = min(self.config.max_slippage_pct, slippage)

        return slippage

    def _calculate_fixed(self) -> float:
        """Fixed slippage model."""
        return self.config.fixed_pct

    def _calculate_linear(
        self,
        position_value: float,
        avg_daily_volume: float,
        avg_price: float
    ) -> float:
        """
        Linear slippage model.

        Slippage = Base + Size_Ratio × Impact_Factor
        """
        # Calculate daily dollar volume
        daily_dollar_volume = avg_daily_volume * avg_price

        if daily_dollar_volume <= 0:
            # No volume data, use conservative estimate
            return self.config.linear_base_pct * 2

        # Size ratio (position / daily volume)
        size_ratio = position_value / daily_dollar_volume

        # Linear impact
        impact = size_ratio * self.config.linear_impact_factor

        return self.config.linear_base_pct + impact

    def _calculate_nonlinear(
        self,
        position_value: float,
        avg_daily_volume: float,
        avg_price: float
    ) -> float:
        """
        Non-linear (quadratic) slippage model.

        Slippage = Base + (Size_Ratio)² × Impact_Multiplier

        This is most realistic because market impact grows non-linearly.
        Small orders don't move the market much, but large orders have
        quadratic impact as you consume the order book.

        Example:
          $10K order on $1M daily volume:
            size_ratio = 0.01 (1%)
            impact = (0.01)² × 0.1 = 0.00001 (0.001%)
            total = 0.02% + 0.001% = 0.021%

          $100K order on $1M daily volume:
            size_ratio = 0.10 (10%)
            impact = (0.10)² × 0.1 = 0.001 (0.1%)
            total = 0.02% + 0.1% = 0.12%
        """
        # Calculate daily dollar volume
        daily_dollar_volume = avg_daily_volume * avg_price

        if daily_dollar_volume <= 0:
            # No volume data, use conservative estimate
            return self.config.nonlinear_base_pct * 3

        # Size ratio (position / daily volume)
        size_ratio = position_value / daily_dollar_volume

        # Only apply impact if above threshold
        if size_ratio > self.config.nonlinear_size_threshold:
            # Quadratic impact
            impact = (size_ratio ** 2) * self.config.nonlinear_impact_multiplier
        else:
            # Below threshold, no impact (just spread)
            impact = 0

        return self.config.nonlinear_base_pct + impact

    def estimate_total_cost(
        self,
        position_value: float,
        avg_daily_volume: float,
        avg_price: float,
        commission: float,
        is_crypto: bool = False,
        is_leveraged: bool = False
    ) -> dict:
        """
        Estimate total trading costs (commission + slippage).

        Args:
            position_value: Dollar value of position
            avg_daily_volume: Average daily volume
            avg_price: Average price
            commission: Commission in dollars
            is_crypto: True if crypto
            is_leveraged: True if leveraged ETF

        Returns:
            Dictionary with cost breakdown
        """
        slippage_pct = self.calculate(
            position_value, avg_daily_volume, avg_price,
            is_crypto, is_leveraged
        )

        slippage_dollars = position_value * slippage_pct

        return {
            'position_value': position_value,
            'commission': commission,
            'slippage_pct': slippage_pct,
            'slippage_dollars': slippage_dollars,
            'total_cost': commission + slippage_dollars,
            'total_cost_pct': (commission + slippage_dollars) / position_value if position_value > 0 else 0
        }


# =============================================================================
# Convenience Functions
# =============================================================================

def calculate_slippage(
    position_value: float,
    avg_daily_volume: float,
    avg_price: float,
    is_crypto: bool = False,
    model: str = 'non_linear'
) -> float:
    """
    Quick slippage calculation with default settings.

    Args:
        position_value: Dollar value of position
        avg_daily_volume: Average daily volume
        avg_price: Average price
        is_crypto: True if cryptocurrency
        model: Model type ('fixed', 'linear', 'non_linear')

    Returns:
        Slippage as decimal

    Example:
        >>> slippage = calculate_slippage(10000, 1000000, 100.0)
        >>> print(f"Slippage: {slippage:.4%}")  # 0.0201%
    """
    config = SlippageConfig(model=SlippageModelType(model))
    slippage_model = SlippageModel(config)

    return slippage_model.calculate(
        position_value, avg_daily_volume, avg_price, is_crypto
    )


if __name__ == '__main__':
    # Example usage and tests
    print("Non-Linear Slippage Model Examples\n" + "="*50)

    model = SlippageModel()  # Use defaults (non-linear)

    # Test cases
    test_cases = [
        # (position_value, daily_volume, price, is_crypto, description)
        (10000, 1000000, 100.0, False, "Small order (1% of volume)"),
        (50000, 1000000, 100.0, False, "Medium order (5% of volume)"),
        (100000, 1000000, 100.0, False, "Large order (10% of volume)"),
        (10000, 500000, 50.0, True, "Crypto with lower volume"),
        (10000, 10000000, 100.0, False, "Tiny order (0.1% of volume)"),
    ]

    print("\nSlippage Estimates:")
    print(f"{'Description':<30} {'Position':<12} {'Volume':<12} {'Slippage':<10} {'$Cost'}")
    print("-" * 80)

    for pos_val, vol, price, is_crypto, desc in test_cases:
        slippage = model.calculate(pos_val, vol, price, is_crypto=is_crypto)
        cost = pos_val * slippage

        print(f"{desc:<30} ${pos_val:>10,.0f} ${vol:>10,.0f} {slippage:>8.4%} ${cost:>6.2f}")

    print("\nComparison of Models:")
    print(f"{'Model':<15} {'Slippage':<12} {'$Cost'}")
    print("-" * 40)

    test_value = 10000
    test_volume = 1000000
    test_price = 100.0

    for model_type in ['fixed', 'linear', 'non_linear']:
        config = SlippageConfig(model=SlippageModelType(model_type))
        m = SlippageModel(config)
        slippage = m.calculate(test_value, test_volume, test_price)
        cost = test_value * slippage
        print(f"{model_type:<15} {slippage:>10.4%} ${cost:>7.2f}")

    print("\n✨ Non-linear model provides most realistic slippage estimates")
