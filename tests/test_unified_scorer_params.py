"""Test that UnifiedSignalScorer accepts custom indicator params.

Task 1 of the indicator optimizer plan: verify that previously module-level
constants (MACD, ROC, OBV, KAMA, ER, volume) are overridable via __init__
and that a from_params() factory method works for optimizer integration.
"""

import numpy as np
import pandas as pd

from src.signals.unified_scorer import UnifiedSignalScorer


def _make_df(n: int = 100) -> pd.DataFrame:
    """Generate synthetic OHLCV DataFrame with DatetimeIndex."""
    np.random.seed(42)
    close = 100 + np.cumsum(np.random.randn(n) * 0.5)
    dates = pd.date_range("2025-01-01", periods=n, freq="1h")
    return pd.DataFrame(
        {
            "open": close - 0.2,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "volume": np.random.randint(1000, 10000, n).astype(float),
        },
        index=dates,
    )


class TestCustomIndicatorParams:
    """Test that indicator period constants are overridable via __init__."""

    def test_custom_macd_params(self) -> None:
        scorer = UnifiedSignalScorer(macd_fast=8, macd_slow=20, macd_signal=6)
        assert scorer.macd_fast == 8
        assert scorer.macd_slow == 20
        assert scorer.macd_signal == 6

    def test_custom_roc_params(self) -> None:
        scorer = UnifiedSignalScorer(roc_short=3, roc_medium=8, roc_long=15)
        assert scorer.roc_short == 3
        assert scorer.roc_medium == 8
        assert scorer.roc_long == 15

    def test_custom_kama_params(self) -> None:
        scorer = UnifiedSignalScorer(kama_fast=3, kama_slow=25, kama_slope_bars=3)
        assert scorer.kama_fast == 3
        assert scorer.kama_slow == 25
        assert scorer.kama_slope_bars == 3

    def test_custom_obv_and_volume_params(self) -> None:
        scorer = UnifiedSignalScorer(obv_ema_period=15, volume_avg_bars=14)
        assert scorer.obv_ema_period == 15
        assert scorer.volume_avg_bars == 14

    def test_custom_er_period(self) -> None:
        scorer = UnifiedSignalScorer(er_period=8)
        assert scorer.er_period == 8

    def test_default_params_unchanged(self) -> None:
        """Default scorer should use config.yaml values (backward compat)."""
        scorer = UnifiedSignalScorer()
        assert scorer.macd_fast == 12
        assert scorer.macd_slow == 26
        assert scorer.macd_signal == 9
        assert scorer.roc_short == 5
        assert scorer.roc_medium == 10
        assert scorer.roc_long == 20
        assert scorer.obv_ema_period == 20
        assert scorer.volume_avg_bars == 21
        assert scorer.er_period == 10
        assert scorer.kama_fast == 2
        assert scorer.kama_slow == 30
        assert scorer.kama_slope_bars == 5

    def test_custom_params_affect_signal(self) -> None:
        """Different params should produce different signals."""
        df = _make_df(100)
        s1 = UnifiedSignalScorer()
        s2 = UnifiedSignalScorer(macd_fast=6, macd_slow=18, rsi_period=7)
        sig1 = s1.generate_signal(df, "TEST")
        sig2 = s2.generate_signal(df, "TEST")
        # Scores should differ (not identical)
        assert sig1.score != sig2.score

    def test_custom_params_affect_indicators(self) -> None:
        """Custom params should change calculated indicator values."""
        df = _make_df(100)
        s1 = UnifiedSignalScorer()
        s2 = UnifiedSignalScorer(macd_fast=6, macd_slow=18, roc_short=3)
        ind1 = s1.calculate_indicators(df.copy(), use_cache=False, symbol="T1")
        ind2 = s2.calculate_indicators(df.copy(), use_cache=False, symbol="T2")
        # MACD values should differ (align lengths via shared index)
        shared = ind1.index.intersection(ind2.index)
        macd1 = ind1.loc[shared, "macd"].dropna()
        macd2 = ind2.loc[shared, "macd"].dropna()
        common = macd1.index.intersection(macd2.index)
        assert not np.allclose(macd1.loc[common], macd2.loc[common])
        # ROC values should differ (roc_short=5 vs 3 → different column values)
        roc1 = ind1.loc[shared, "roc_5"].dropna()
        roc2 = ind2.loc[shared, "roc_5"].dropna()
        common_roc = roc1.index.intersection(roc2.index)
        assert not np.allclose(roc1.loc[common_roc], roc2.loc[common_roc])

    def test_from_params_factory(self) -> None:
        """Accept a dict of params for easy optimizer integration."""
        params = {
            "ema_fast": 7,
            "macd_fast": 8,
            "rsi_period": 10,
            "bollinger_std": 2.5,
            "roc_short": 3,
            "obv_ema_period": 15,
            "er_period": 8,
            "kama_fast": 3,
        }
        scorer = UnifiedSignalScorer.from_params(params)
        assert scorer.ema_fast == 7
        assert scorer.macd_fast == 8
        assert scorer.rsi_period == 10
        assert scorer.bb_std == 2.5
        assert scorer.roc_short == 3
        assert scorer.obv_ema_period == 15
        assert scorer.er_period == 8
        assert scorer.kama_fast == 3

    def test_from_params_unknown_keys_ignored(self) -> None:
        """Unknown keys should be silently ignored."""
        params = {"ema_fast": 7, "unknown_param": 999}
        scorer = UnifiedSignalScorer.from_params(params)
        assert scorer.ema_fast == 7

    def test_from_params_empty_dict(self) -> None:
        """Empty dict should produce default scorer."""
        scorer = UnifiedSignalScorer.from_params({})
        assert scorer.macd_fast == 12
        assert scorer.rsi_period == 14
