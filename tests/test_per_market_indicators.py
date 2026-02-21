"""Test per-market indicator parameter loading and merging."""

from src.config.dataclasses import PerMarketIndicatorParams
from src.core.trading_config import TradingConfig


class TestPerMarketIndicatorParams:
    def test_dataclass_creation(self):
        p = PerMarketIndicatorParams(ema_fast=7, rsi_period=10)
        assert p.ema_fast == 7
        assert p.rsi_period == 10
        assert p.macd_fast is None

    def test_all_fields_optional(self):
        p = PerMarketIndicatorParams()
        for field_name in p.__dataclass_fields__:
            assert getattr(p, field_name) is None

    def test_get_indicator_params_global_fallback(self):
        config = TradingConfig()
        params = config.get_indicator_params("unknown_market")
        assert params["ema_fast"] == 9
        assert params["macd_fast"] == 12
        assert params["rsi_period"] == 14

    def test_get_indicator_params_with_dataclass_override(self):
        config = TradingConfig(
            per_market_indicators={
                "crypto": PerMarketIndicatorParams(ema_fast=7, rsi_period=10),
            }
        )
        params = config.get_indicator_params("crypto")
        assert params["ema_fast"] == 7
        assert params["rsi_period"] == 10
        assert params["macd_fast"] == 12  # global fallback

    def test_get_indicator_params_dict_override(self):
        config = TradingConfig(
            per_market_indicators={
                "us_stock": {"ema_fast": 12, "rsi_period": 21},
            }
        )
        params = config.get_indicator_params("us_stock")
        assert params["ema_fast"] == 12
        assert params["rsi_period"] == 21
        assert params["macd_fast"] == 12

    def test_config_loader_method_exists(self):
        from src.config.loader import Config

        cfg = Config()
        params = cfg.get_indicator_params_for_market("crypto")
        assert isinstance(params, dict)
        assert "ema_fast" in params

    def test_config_loader_returns_global_defaults(self):
        from src.config.loader import Config

        cfg = Config()
        params = cfg.get_indicator_params_for_market("nonexistent_market")
        assert params["ema_fast"] == 9
        assert params["macd_fast"] == 12

    def test_config_loader_forex_overrides(self):
        """Verify forex optimizer results are loaded from config.yaml."""
        from src.config.loader import Config

        cfg = Config()
        params = cfg.get_indicator_params_for_market("forex")
        assert params["ema_fast"] == 14  # Optimizer: 14 (global: 9)
        assert params["ema_medium"] == 31  # Optimizer: 31 (global: 21)
        assert params["macd_slow"] == 19  # Optimizer: 19 (global: 26)
        assert params["rsi_period"] == 12  # Optimizer: 12 (global: 14)

    def test_config_loader_us_stock_overrides(self):
        """Verify us_stock optimizer results are loaded from config.yaml."""
        from src.config.loader import Config

        cfg = Config()
        params = cfg.get_indicator_params_for_market("us_stock")
        assert params["ema_fast"] == 12  # Optimizer: 12 (global: 9)
        assert params["macd_fast"] == 6  # Optimizer: 6 (global: 12)
        assert params["rsi_period"] == 26  # Optimizer: 26 (global: 14)

    def test_trading_config_from_yaml_loads_per_market(self):
        """Verify TradingConfig.from_config_yaml() populates per_market_indicators."""
        config = TradingConfig.from_config_yaml()
        assert "forex" in config.per_market_indicators
        assert "us_stock" in config.per_market_indicators
        forex = config.get_indicator_params("forex")
        assert forex["ema_fast"] == 14
        assert forex["bollinger_std"] == 1.534
