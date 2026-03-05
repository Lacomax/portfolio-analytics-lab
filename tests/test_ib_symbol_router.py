"""Tests for ibkr/symbol_router.py — Yahoo → IB symbol translation."""

import pytest

from src.core.symbol_registry import parse_symbol

pytestmark = pytest.mark.ib


class TestParseSymbolUS:
    def test_us_stock(self):
        result = parse_symbol("AAPL")
        assert result == {
            "symbol": "AAPL",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "USD",
        }

    def test_us_stock_pltr(self):
        result = parse_symbol("PLTR")
        assert result["currency"] == "USD"
        assert result["exchange"] == "SMART"


class TestParseSymbolCrypto:
    def test_btc(self):
        result = parse_symbol("BTC-USD")
        assert result == {
            "symbol": "BTC",
            "sec_type": "CRYPTO",
            "exchange": "PAXOS",
            "currency": "USD",
        }

    def test_eth(self):
        result = parse_symbol("ETH-USD")
        assert result["exchange"] == "PAXOS"

    def test_paxos_sol(self):
        # SOL is on both PAXOS and ZEROHASH; PAXOS preferred
        result = parse_symbol("SOL-USD")
        assert result["exchange"] == "PAXOS"

    def test_zerohash_doge(self):
        result = parse_symbol("DOGE-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_zerohash_avax(self):
        result = parse_symbol("AVAX-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_paxos_atom(self):
        # ATOM not in either set — falls through to PAXOS default
        result = parse_symbol("ATOM-USD")
        assert result["exchange"] == "PAXOS"

    def test_zerohash_ada(self):
        result = parse_symbol("ADA-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_unsupported_bnb_falls_to_paxos(self):
        # BNB not available on IB — defaults to PAXOS (will fail qualification)
        result = parse_symbol("BNB-USD")
        assert result["exchange"] == "PAXOS"
        assert result["symbol"] == "BNB"


class TestParseSymbolLSE:
    def test_barc(self):
        result = parse_symbol("BARC.L")
        assert result == {
            "symbol": "BARC",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "GBP",
        }

    def test_bp_period_suffix(self):
        """BP.L → BP. (needs trailing period for IB)."""
        result = parse_symbol("BP.L")
        assert result["symbol"] == "BP."
        assert result["currency"] == "GBP"

    def test_ba_period_suffix(self):
        result = parse_symbol("BA.L")
        assert result["symbol"] == "BA."

    def test_rio(self):
        result = parse_symbol("RIO.L")
        assert result["symbol"] == "RIO"
        assert result["currency"] == "GBP"


class TestParseSymbolEuropean:
    def test_spanish(self):
        result = parse_symbol("TEF.MC")
        assert result["exchange"] == "SMART"
        assert result["currency"] == "EUR"

    def test_french(self):
        result = parse_symbol("BNP.PA")
        assert result["currency"] == "EUR"

    def test_italian(self):
        result = parse_symbol("ENEL.MI")
        assert result["currency"] == "EUR"

    def test_german(self):
        result = parse_symbol("SAP.DE")
        assert result["currency"] == "EUR"

    def test_dutch(self):
        result = parse_symbol("ASML.AS")
        assert result["currency"] == "EUR"

    def test_swiss(self):
        result = parse_symbol("NESN.SW")
        assert result["currency"] == "CHF"


class TestParseSymbolAsian:
    def test_tokyo(self):
        result = parse_symbol("9984.T")
        assert result == {
            "symbol": "9984",
            "sec_type": "STK",
            "exchange": "TSEJ",
            "currency": "JPY",
        }

    def test_hong_kong(self):
        result = parse_symbol("1810.HK")
        assert result["exchange"] == "SEHK"
        assert result["currency"] == "HKD"

    def test_singapore(self):
        result = parse_symbol("D05.SI")
        assert result["exchange"] == "SGX"
        assert result["currency"] == "SGD"

    def test_australia(self):
        result = parse_symbol("BHP.AX")
        assert result["exchange"] == "ASX"
        assert result["currency"] == "AUD"
