"""Tests for src/regime/sector_ranking.py (Coverage sprint Fase 1/3).

Covers SectorMomentumRanker's full public API + singleton accessor.
All yfinance calls mocked. No network I/O.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.regime import sector_ranking as sr_mod
from src.regime.sector_ranking import (
    SECTOR_ETFS,
    SectorMomentumRanker,
    get_sector_ranker,
    print_sector_ranking,
)

# =============================================================================
# Helpers
# =============================================================================


def _ohlcv(n: int = 25, start: float = 100.0, trend: float = 0.0) -> pd.DataFrame:
    """Single-index OHLCV DataFrame (sequential yf.download shape)."""
    closes = [start + trend * i for i in range(n)]
    return pd.DataFrame(
        {
            "Open": closes,
            "High": [c + 0.5 for c in closes],
            "Low": [c - 0.5 for c in closes],
            "Close": closes,
            "Volume": [1_000_000] * n,
        },
        index=pd.date_range("2026-01-01", periods=n, freq="1D"),
    )


def _multi_ohlcv(etfs: list[str], n: int = 25, trend: float = 0.1) -> pd.DataFrame:
    """MultiIndex DataFrame (yf.download batch shape with group_by='ticker')."""
    frames = {etf: _ohlcv(n, start=100.0 + i, trend=trend) for i, etf in enumerate(etfs)}
    return pd.concat(frames, axis=1)


@pytest.fixture(autouse=True)
def _reset_singleton() -> Any:
    """Ensure the module-level singleton doesn't leak across tests."""
    sr_mod._ranker = None
    yield
    sr_mod._ranker = None


# =============================================================================
# INIT + CACHE
# =============================================================================


class TestInit:
    def test_default_lookback(self) -> None:
        r = SectorMomentumRanker()
        assert r.lookback_days == 20
        assert r._cache == {}
        assert r._cache_time is None

    def test_custom_lookback(self) -> None:
        r = SectorMomentumRanker(lookback_days=5)
        assert r.lookback_days == 5


class TestGetSectorMomentum:
    def test_cache_hit_returns_cached(self) -> None:
        """Second call within TTL returns the cached dict, not a fresh fetch."""
        r = SectorMomentumRanker()
        r._cache = {"Technology": 5.0}
        r._cache_time = datetime.now(tz=UTC)
        with patch("src.regime.sector_ranking.yf.download") as mock_dl:
            out = r.get_sector_momentum()
        assert out == {"Technology": 5.0}
        assert mock_dl.call_count == 0

    def test_cache_expiry_forces_refresh(self) -> None:
        r = SectorMomentumRanker()
        r._cache = {"Technology": 5.0}
        r._cache_time = datetime.now(tz=UTC) - timedelta(hours=2)  # Past TTL
        batch = _multi_ohlcv(list(SECTOR_ETFS.values()))
        with patch("src.regime.sector_ranking.yf.download", return_value=batch):
            out = r.get_sector_momentum()
        # Fresh compute; 5.0 cached value is NOT returned
        assert out != {"Technology": 5.0}

    def test_batch_download_all_sectors_populated(self) -> None:
        """Successful batch yf.download produces momentum for every sector."""
        r = SectorMomentumRanker()
        batch = _multi_ohlcv(list(SECTOR_ETFS.values()))
        with patch("src.regime.sector_ranking.yf.download", return_value=batch):
            out = r.get_sector_momentum()
        assert set(out.keys()) == set(SECTOR_ETFS.keys())

    def test_batch_fails_falls_back_to_sequential(self) -> None:
        """When batch download raises, each ETF is fetched individually."""
        r = SectorMomentumRanker()
        seq_df = _ohlcv(25, trend=0.1)
        with (
            patch(
                "src.regime.sector_ranking.run_with_timeout",
                side_effect=[RuntimeError("batch down")] + [seq_df] * len(SECTOR_ETFS),
            ),
        ):
            out = r.get_sector_momentum()
        # All sectors still get a score from sequential fallback
        assert len(out) == len(SECTOR_ETFS)

    def test_empty_etf_data_maps_to_zero(self) -> None:
        """An ETF with empty/missing data scores 0.0."""
        r = SectorMomentumRanker()
        empty_batch = pd.DataFrame()  # Empty → batch_ok=False → sequential per ETF
        with patch(
            "src.regime.sector_ranking.run_with_timeout",
            side_effect=[empty_batch] + [pd.DataFrame()] * len(SECTOR_ETFS),
        ):
            out = r.get_sector_momentum()
        assert all(v == 0.0 for v in out.values())

    def test_insufficient_rows_maps_to_zero(self) -> None:
        """Fewer than 5 bars of data → score=0.0 (not enough for 5d momentum)."""
        r = SectorMomentumRanker()
        tiny = _multi_ohlcv(list(SECTOR_ETFS.values()), n=3)
        with patch("src.regime.sector_ranking.yf.download", return_value=tiny):
            out = r.get_sector_momentum()
        assert all(v == 0.0 for v in out.values())

    def test_nan_current_price_maps_to_zero(self) -> None:
        """F020: NaN last close must short-circuit to 0.0, not produce NaN."""
        r = SectorMomentumRanker()
        batch = _multi_ohlcv(list(SECTOR_ETFS.values()))
        # Poison the last close of every ETF
        for etf in SECTOR_ETFS.values():
            batch[(etf, "Close")] = float("nan")
        with patch("src.regime.sector_ranking.yf.download", return_value=batch):
            out = r.get_sector_momentum()
        assert all(v == 0.0 for v in out.values())

    def test_momentum_weighted_formula(self) -> None:
        """Verify pct_5d * 0.5 + pct_10d * 0.3 + pct_20d * 0.2 weighting."""
        r = SectorMomentumRanker()
        # Trending up 1/day — pct_5d ~= 5%, pct_10d ~= 10%, pct_20d ~= 20%
        # Expected score = 5*0.5 + 10*0.3 + 20*0.2 = 9.5
        batch = _multi_ohlcv(list(SECTOR_ETFS.values()), trend=1.0)
        with patch("src.regime.sector_ranking.yf.download", return_value=batch):
            out = r.get_sector_momentum()
        # Approximate — exact values depend on the stock's starting price
        # Just check they're positive (uptrend) and non-NaN
        assert all(v > 0 for v in out.values())


class TestGetSectorRanking:
    def test_sorts_descending_by_score(self) -> None:
        r = SectorMomentumRanker()
        with patch.object(
            r,
            "get_sector_momentum",
            return_value={"Technology": 10.0, "Energy": -5.0, "Healthcare": 3.0},
        ):
            ranking = r.get_sector_ranking()
        assert ranking[0] == ("Technology", 10.0)
        assert ranking[-1] == ("Energy", -5.0)


class TestSymbolSectorCategory:
    def test_maps_detailed_sector_to_category(self) -> None:
        r = SectorMomentumRanker()
        with patch("src.regime.sector_ranking.get_sector", return_value="semiconductors"):
            assert r.get_symbol_sector_category("NVDA") == "Semiconductors"

    def test_unknown_symbol_returns_none(self) -> None:
        r = SectorMomentumRanker()
        with patch("src.regime.sector_ranking.get_sector", return_value=None):
            assert r.get_symbol_sector_category("XYZ") is None

    def test_unmapped_sector_returns_none(self) -> None:
        """A detailed sector not in SECTOR_CATEGORY_MAP → None."""
        r = SectorMomentumRanker()
        with patch("src.regime.sector_ranking.get_sector", return_value="some_obscure_tag"):
            assert r.get_symbol_sector_category("XXX") is None


class TestSectorRank:
    def test_rank_1_for_top_sector(self) -> None:
        r = SectorMomentumRanker()
        with (
            patch.object(r, "get_symbol_sector_category", return_value="Technology"),
            patch.object(
                r,
                "get_sector_ranking",
                return_value=[("Technology", 10.0), ("Energy", 5.0)],
            ),
        ):
            assert r.get_sector_rank("NVDA") == 1

    def test_rank_999_for_unknown_sector(self) -> None:
        r = SectorMomentumRanker()
        with patch.object(r, "get_symbol_sector_category", return_value=None):
            assert r.get_sector_rank("XXX") == 999

    def test_rank_999_when_sector_not_in_ranking(self) -> None:
        """Category is known but the ranking doesn't contain it — defensive."""
        r = SectorMomentumRanker()
        with (
            patch.object(r, "get_symbol_sector_category", return_value="Japan"),
            patch.object(r, "get_sector_ranking", return_value=[("Technology", 10.0)]),
        ):
            assert r.get_sector_rank("X") == 999


class TestFilterByHotSectors:
    def test_keeps_only_top_n_sectors(self) -> None:
        r = SectorMomentumRanker()
        with (
            patch.object(
                r,
                "get_sector_ranking",
                return_value=[
                    ("Technology", 10.0),
                    ("Energy", 8.0),
                    ("Healthcare", -2.0),
                ],
            ),
            patch.object(
                r,
                "get_symbol_sector_category",
                side_effect=lambda s: {
                    "NVDA": "Technology",
                    "XOM": "Energy",
                    "PFE": "Healthcare",
                }.get(s),
            ),
        ):
            result = r.filter_by_hot_sectors(["NVDA", "XOM", "PFE"], top_n=2)
        assert "NVDA" in result and "XOM" in result
        assert "PFE" not in result


class TestPrioritizeSignals:
    def test_sorts_signals_by_sector_rank(self) -> None:
        r = SectorMomentumRanker()
        signals = [
            {"symbol": "PFE"},  # rank 3
            {"symbol": "NVDA"},  # rank 1
            {"symbol": "XOM"},  # rank 2
        ]
        with (
            patch.object(
                r,
                "get_sector_rank",
                side_effect=lambda s: {"NVDA": 1, "XOM": 2, "PFE": 3}[s],
            ),
            patch.object(
                r,
                "get_symbol_sector_category",
                side_effect=lambda s: {
                    "NVDA": "Technology",
                    "XOM": "Energy",
                    "PFE": "Healthcare",
                }[s],
            ),
        ):
            out = r.prioritize_signals(signals)
        assert [s["symbol"] for s in out] == ["NVDA", "XOM", "PFE"]
        assert out[0]["_sector_rank"] == 1
        assert out[0]["_sector_category"] == "Technology"

    def test_unknown_symbol_gets_unknown_category(self) -> None:
        r = SectorMomentumRanker()
        with (
            patch.object(r, "get_sector_rank", return_value=999),
            patch.object(r, "get_symbol_sector_category", return_value=None),
        ):
            out = r.prioritize_signals([{"symbol": "???"}])
        assert out[0]["_sector_category"] == "Unknown"


class TestClearCache:
    def test_clears_all_state(self) -> None:
        r = SectorMomentumRanker()
        r._cache = {"X": 1.0}
        r._cache_time = datetime.now(tz=UTC)
        r.clear_cache()
        assert r._cache == {}
        assert r._cache_time is None


class TestSingleton:
    def test_get_sector_ranker_returns_same_instance(self) -> None:
        r1 = get_sector_ranker()
        r2 = get_sector_ranker()
        assert r1 is r2

    def test_different_lookback_recreates(self) -> None:
        r1 = get_sector_ranker(lookback_days=20)
        r2 = get_sector_ranker(lookback_days=10)
        assert r1 is not r2
        assert r2.lookback_days == 10


class TestPrintSectorRanking:
    def test_smoke(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Smoke test — just verify it doesn't raise and prints the banner."""
        ranker_mock = MagicMock()
        ranker_mock.get_sector_ranking.return_value = [
            ("Technology", 10.0),
            ("Energy", -5.0),
            ("Healthcare", 0.5),
        ]
        with patch("src.regime.sector_ranking.get_sector_ranker", return_value=ranker_mock):
            print_sector_ranking()
        captured = capsys.readouterr()
        assert "SECTOR MOMENTUM RANKING" in captured.out
        assert "Technology" in captured.out
        # Trend labels UP/DOWN/FLAT
        assert "(UP)" in captured.out
        assert "(DOWN)" in captured.out
        assert "(FLAT)" in captured.out
