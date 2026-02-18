"""Test get_market_group() for per-market indicator routing."""

import pytest

from src.core.symbol_classifier import get_market_group


class TestGetMarketGroup:
    @pytest.mark.parametrize(
        "symbol, expected",
        [
            # Crypto
            ("BTC-USD", "crypto"),
            ("ETH-USD", "crypto"),
            ("SOL-USD", "crypto"),
            # US stocks
            ("AAPL", "us_stock"),
            ("MSFT", "us_stock"),
            ("GOOGL", "us_stock"),
            # European
            ("AZN.L", "european"),
            ("IBE.MC", "european"),
            ("SAN.PA", "european"),
            ("UCG.MI", "european"),
            ("SAP.DE", "european"),
            ("ASML.AS", "european"),
            ("UBSG.SW", "european"),
            ("NHY.OL", "european"),
            ("EUROB.AT", "european"),
            ("BCP.LS", "european"),
            ("NOKIA.HE", "european"),
            # Asian
            ("9984.T", "asian"),
            ("D05.SI", "asian"),
            ("1299.HK", "asian"),
            ("RELIANCE.NS", "asian"),
            ("CBA.AX", "asian"),
            ("2409.TW", "asian"),
            # Emerging
            ("BTI.JO", "emerging"),
            ("GGAL.BA", "emerging"),
            # Futures (including crypto futures)
            ("MES-FUT", "futures"),
            ("MNQ-FUT", "futures"),
            ("MGC-FUT", "futures"),
            ("MET-FUT", "futures"),
            # Forex
            ("EURUSD-FX", "forex"),
            ("GBPUSD-FX", "forex"),
            ("USDJPY-FX", "forex"),
            # CFD
            ("IBUS500-CFD", "cfd"),
            ("IBDE40-CFD", "cfd"),
            ("IBJP225-CFD", "cfd"),
            # Leveraged ETFs
            ("SOXL", "leveraged"),
            ("TQQQ", "leveraged"),
            # Fallback
            ("UNKNOWN", "us_stock"),
        ],
    )
    def test_market_group(self, symbol: str, expected: str) -> None:
        assert get_market_group(symbol) == expected
