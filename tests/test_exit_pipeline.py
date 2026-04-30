"""
Tests for src.paper_trading.exit_pipeline - Exit Orchestration.

Covers:
  - exit_position: full exit for long/short, margin instruments, commission, cash
  - partial_exit_position: fractional exit, margin-aware cash, is_partial=True
  - process_close_requests: IPC via close_requests.json (Telegram daemon)
  - check_smart_exits: SMART A1 partial profit + breakeven
  - check_max_exits: differentiated crypto vs stock partials + time exits
  - check_hybrid_exits: crypto delegates to smart, stocks do nothing
  - update_position: EOD check, evaluate_exit delegation, adaptive ATR
  - update_all_positions: full loop with price fetch + portfolio-specific exits
  - try_signal_aware_reset: V1 trailing stop reset via signal re-evaluation
  - try_signal_aware_hold_v2: V2 hold unless opposing signal

Created: 2026-02-12
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from src.core.trading_config import (
    SignalAwareConfig,
    SignalAwareTrailingConfig,
    SignalAwareTrailingV2Config,
    SmartConfig,
    TradingConfig,
)
from src.core.types import Position
from src.paper_trading.exit_pipeline import ExitPipeline
from src.paper_trading.portfolio import Portfolio
from tests.conftest import make_config as _make_config


def _make_position(
    symbol: str = "AAPL",
    direction: str = "long",
    entry_price: float = 150.0,
    shares: float = 10.0,
    stop_loss: float = 145.0,
    target: float = 165.0,
    current_price: float = 155.0,
    atr: float = 2.5,
    entry_time: datetime | None = None,
    signal_quality: str = "GOOD",
    signal_score: float = 65.0,
    entry_commission: float = 1.0,
    partial_exit_done: bool = False,
    multiplier: float = 1.0,
    margin_cost: float = 0.0,
    trailing_stop: float | None = None,
    highest_price: float = 0.0,
    lowest_price: float = 0.0,
    trailing_resets: int = 0,
    trailing_holds: int = 0,
    last_reset_time: datetime | None = None,
) -> Position:
    """Create a test position with sensible defaults."""
    if entry_time is None:
        entry_time = datetime.now(tz=UTC) - timedelta(hours=1)
    if trailing_stop is None:
        trailing_stop = stop_loss
    return Position(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        shares=shares,
        stop_loss=stop_loss,
        target=target,
        current_price=current_price,
        atr=atr,
        entry_time=entry_time,
        signal_quality=signal_quality,
        signal_score=signal_score,
        signal_price=entry_price,
        entry_commission=entry_commission,
        partial_exit_done=partial_exit_done,
        multiplier=multiplier,
        margin_cost=margin_cost,
        trailing_stop=trailing_stop,
        highest_price=highest_price if highest_price > 0 else current_price,
        lowest_price=lowest_price if lowest_price > 0 else entry_price - 1.0,
        trailing_resets=trailing_resets,
        trailing_holds=trailing_holds,
        last_reset_time=last_reset_time,
    )


def _make_portfolio(name: str = "SMART", capital: float = 10000.0) -> Portfolio:
    """Create a portfolio with given name and capital."""
    return Portfolio(name=name, initial_capital=capital)


def _make_exit_pipeline(
    config: TradingConfig | None = None,
    portfolios: dict[str, Portfolio] | None = None,
) -> ExitPipeline:
    """Create an ExitPipeline with mocked dependencies."""
    if config is None:
        config = _make_config()
    if portfolios is None:
        portfolios = {"smart": _make_portfolio("SMART")}

    scanner = MagicMock()
    scanner.get_current_price.return_value = 155.0
    scanner.get_signal_smart.return_value = None

    calendar = MagicMock()
    calendar.should_close_for_eod.return_value = (False, "")
    calendar.is_market_open.return_value = True
    calendar.should_close_positions.return_value = False
    calendar.is_friday_close_window.return_value = (False, "")

    entry_pipeline = MagicMock()
    state_manager = MagicMock()

    # Mock get_config to avoid reading real config.yaml
    mock_cfg = MagicMock()
    mock_cfg.market_hours.eod_close_minutes = 15
    mock_cfg.exit.adaptive_atr.enabled = False
    mock_cfg.exit.trailing_stop.crypto = 1.5
    mock_cfg.exit.trailing_stop.stock = 2.0
    mock_cfg.sector_move_threshold = 1.5
    mock_cfg._raw = {}

    with patch("src.paper_trading.exit_pipeline.get_config", return_value=mock_cfg):
        pipeline = ExitPipeline(
            config=config,
            scanner=scanner,
            calendar=calendar,
            entry_pipeline=entry_pipeline,
            state_manager=state_manager,
            portfolios=portfolios,
            logger_instance=logging.getLogger("test_exit_pipeline"),
        )

    return pipeline


# =============================================================================
# TestExitPosition
# =============================================================================


class TestExitPosition:
    """Tests for ExitPipeline.exit_position (full exit)."""

    def test_normal_stock_exit_long(self):
        """Normal long stock exit: position removed, trade created, cash updated."""
        portfolio = _make_portfolio("SMART", 10000.0)
        pos = _make_position(symbol="AAPL", entry_price=150.0, shares=10, current_price=160.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10  # 8500 cash

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        result = pipeline.exit_position(portfolio, "AAPL", "TARGET", exit_price_override=160.0)

        assert result is True
        assert "AAPL" not in portfolio.positions
        assert len(portfolio.trades) == 1

        trade = portfolio.trades[0]
        assert trade.symbol == "AAPL"
        assert trade.exit_price == 160.0
        assert trade.exit_reason == "TARGET"
        assert trade.is_partial is False
        # P&L = (160 - 150) * 10 = 100
        assert trade.pnl == pytest.approx(100.0)

        # Cash: was 8500, plus 10 * 160 - commission
        assert portfolio.cash > 8500.0

    def test_short_position_exit(self):
        """Short position P&L = (entry - exit) * shares."""
        portfolio = _make_portfolio("SMART", 10000.0)
        pos = _make_position(
            symbol="TSLA",
            direction="short",
            entry_price=200.0,
            shares=5,
            current_price=180.0,
        )
        portfolio.positions["TSLA"] = pos
        # Short: cash increases by entry notional, then on close returns entry notional minus movement
        portfolio.cash -= 200.0 * 5  # simplified initial deduction

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        result = pipeline.exit_position(portfolio, "TSLA", "STOP_LOSS", exit_price_override=180.0)

        assert result is True
        trade = portfolio.trades[0]
        # Short P&L = (200 - 180) * 5 = 100 (profit since price dropped)
        assert trade.pnl == pytest.approx(100.0)

    def test_margin_instrument_exit_returns_margin_plus_pnl(self):
        """Margin instrument: cash += margin_cost * shares + PnL, NOT notional."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(
            symbol="MES-FUT",
            entry_price=5000.0,
            shares=2,
            current_price=5050.0,
            multiplier=5.0,
            margin_cost=1500.0,  # $1500 margin per contract
        )
        portfolio.positions["MES-FUT"] = pos
        # On entry, cash was reduced by margin_cost * shares = 3000
        portfolio.cash = 10000.0 - 1500.0 * 2  # 7000

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})

        result = pipeline.exit_position(portfolio, "MES-FUT", "TARGET", exit_price_override=5050.0)

        assert result is True
        trade = portfolio.trades[0]
        # P&L = (5050 - 5000) * 2 * 5.0 = 500
        assert trade.pnl == pytest.approx(500.0)

        # Cash should be ~ 7000 + margin_returned(3000) + PnL(500) - commission
        # margin_cost * shares + pnl_cash - commission
        commission = trade.exit_commission
        expected_cash = 7000.0 + (1500.0 * 2) + 500.0 - commission
        assert portfolio.cash == pytest.approx(expected_cash, abs=0.01)

    def test_commission_deducted(self):
        """Exit commission is recorded in trade and added to total_commissions."""
        portfolio = _make_portfolio("SMART", 10000.0)
        pos = _make_position(symbol="AAPL", shares=10)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        trade = portfolio.trades[0]
        assert trade.exit_commission > 0
        assert portfolio.total_commissions > 0

    def test_trade_record_uses_real_ib_entry_commission_when_available(self):
        """When the position carries a real IB entry fee, the resulting Trade
        record stores the IB real value — not the paper-side estimate. This
        is the principled fix from the 2026-04-30 audit: paper estimates run
        at decision time (sizing, breakeven, profit/fee filter), but the
        historical record reflects the reality IB charged us."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(symbol="AAPL", shares=10, entry_commission=1.50)
        # Position was opened via IB. ib_execution carries the real entry fee.
        pos.ib_execution = {
            "status": "OPEN",
            "fill_price": 150.10,
            "entry_paper_price": 150.0,
            "fill_shares": 10,
            "commission": 0.85,  # ← IB real fee, ~half of paper estimate
            "current_stop": 145.0,
        }
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        trade = portfolio.trades[0]
        assert trade.entry_commission == pytest.approx(0.85), (
            f"Trade record should carry the IB real entry fee (0.85), "
            f"got {trade.entry_commission}. Paper estimate was 1.50 — using "
            f"that here would understate fees and overstate net P&L."
        )

    def test_trade_record_uses_real_ib_exit_commission_when_available(self):
        """Symmetrically: when ``_sync_ib_exit`` has stamped the real IB exit
        fee on the position, the Trade record uses that value (not the
        paper-side commission re-computed at trade-creation time)."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(symbol="AAPL", shares=10, entry_commission=1.50)
        pos.ib_execution = {
            "status": "OPEN",
            "fill_price": 150.10,
            "entry_paper_price": 150.0,
            "fill_shares": 10,
            "commission": 0.85,
            "exit_commission": 0.92,  # ← IB real exit fee
            "current_stop": 145.0,
        }
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        trade = portfolio.trades[0]
        assert trade.exit_commission == pytest.approx(0.92), (
            f"Trade record should carry the IB real exit fee (0.92), got {trade.exit_commission}."
        )

    def test_paper_only_position_keeps_paper_estimates(self):
        """Without ``ib_execution`` (paper-only portfolios), the Trade record
        falls back to the paper-side estimator — the existing behavior for
        CONSERVATIVE/HYBRID/SMART/MAX is preserved."""
        portfolio = _make_portfolio("SMART", 10000.0)
        pos = _make_position(symbol="AAPL", shares=10, entry_commission=1.50)
        pos.ib_execution = None  # Paper-only — no IB data
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        trade = portfolio.trades[0]
        # Entry comes from position.entry_commission (paper, set at entry).
        assert trade.entry_commission == pytest.approx(1.50)
        # Exit was computed by calculate_commission inside exit_position.
        assert trade.exit_commission > 0  # whatever the estimator returned

    def test_ib_executed_but_no_exit_commission_yet_uses_paper_for_exit(self):
        """If IB entry succeeded but the exit commission has NOT been stamped
        (e.g. ``_sync_ib_exit`` hadn't run yet because the deferred-close path
        is in flight), use the paper estimate for ``exit_commission``. Entry
        still comes from the IB real value already on the position."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(symbol="AAPL", shares=10, entry_commission=1.50)
        pos.ib_execution = {
            "status": "OPEN",
            "fill_price": 150.10,
            "fill_shares": 10,
            "commission": 0.85,  # ← IB entry real
            # NOTE: no "exit_commission" key
        }
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        trade = portfolio.trades[0]
        # Entry uses IB real (since available)
        assert trade.entry_commission == pytest.approx(0.85)
        # Exit falls back to paper estimate (since IB exit not yet stamped)
        assert trade.exit_commission > 0
        # Sanity: paper estimate is in the ~$1+ range for a $1500 stock trade
        assert trade.exit_commission >= 1.0

    def test_total_commissions_no_double_count_on_ib_exit(self):
        """``total_commissions`` must increment by the paper estimate ONLY,
        never by ``ib_execution.exit_commission`` as well.

        Background: ``exit_pipeline.exit_position`` was adding the real IB
        exit commission to ``total_commissions`` via ``ib_exit_comm`` AND the
        paper estimated commission via the unconditional ``+= commission``
        line. For every CARVER trade that exited via IB, the exit fee was
        counted twice in the accumulator. The result inflated /status'
        ``Realized`` (back-computed from ``equity + total_fees - unrealized``)
        by the sum of historical ``ib_execution.exit_commission`` values
        (~$250 over 56 IB-exited CARVER trades on 2026-04-29).

        Real IB exit commissions are still preserved on
        ``ib_execution.exit_commission`` for TCA. This test pins the
        accumulator: paper estimates ONLY.
        """
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(symbol="AAPL", shares=10, entry_commission=1.50)
        # Simulate that the entry already happened with IB executor:
        # ib_execution dict carries the real IB entry fill data.
        pos.ib_execution = {
            "status": "OPEN",
            "fill_price": 150.10,
            "entry_paper_price": 150.0,
            "fill_shares": 10,
            "commission": 0.85,
            "current_stop": 145.0,
        }
        # Pre-populate a real IB exit commission on the position so the
        # exit path picks it up via ``ib_execution.get("exit_commission")``.
        pos.ib_execution["exit_commission"] = 0.92
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        # Snapshot pre-exit total_commissions (only entry + open-position
        # entry comm has accumulated so far).
        commissions_before = portfolio.total_commissions

        # Compute the paper estimate explicitly so the test does not depend on
        # the Trade record's commission field — which since the 2026-04-30
        # audit reflects the IB real value (e.g. 0.92 here), not the paper
        # estimate. The accumulator (``total_commissions``) still tracks the
        # paper estimate so paper-side cash math stays consistent.
        from src.core.commission import calculate_commission

        expected_paper_estimate = calculate_commission(10, 155.0, "AAPL")
        assert expected_paper_estimate > 0
        # Sanity: paper estimate and IB real are clearly distinguishable so
        # a regression that picked the wrong one would be visible here.
        assert abs(expected_paper_estimate - 0.92) > 0.10

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        # The accumulator must increase by the paper estimate ONLY,
        # not by paper_estimate + ib_real_exit_commission.
        actual_delta = portfolio.total_commissions - commissions_before
        assert actual_delta == pytest.approx(expected_paper_estimate, abs=0.01), (
            f"total_commissions delta should equal paper estimate only "
            f"({expected_paper_estimate:.4f}), got {actual_delta:.4f}. "
            f"If delta ~ paper + IB ({expected_paper_estimate + 0.92:.4f}), "
            f"the double-count bug regressed."
        )

        # The real IB exit commission is still preserved on the trade record's
        # ib_execution dict for TCA / /slippage analytics.
        trade = portfolio.trades[0]
        assert trade.ib_execution is not None
        assert trade.ib_execution.get("exit_commission") == pytest.approx(0.92)

    def test_exit_nonexistent_symbol_returns_false(self):
        """Exiting a symbol not in the portfolio returns False."""
        portfolio = _make_portfolio("SMART")
        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        result = pipeline.exit_position(portfolio, "NONEXIST", "STOP_LOSS")
        assert result is False

    def test_recently_closed_tracking(self):
        """Exited symbol is added to recently_closed dict."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="MSFT")
        portfolio.positions["MSFT"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.exit_position(portfolio, "MSFT", "TARGET")

        assert "MSFT" in portfolio.recently_closed

    def test_cooling_period_updated_on_exit(self):
        """entry_pipeline.update_cooling_period() is called after exit."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL")
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.exit_position(portfolio, "AAPL", "STOP_LOSS")

        # Verify the critical side effect: cooling period was updated
        pipeline.entry_pipeline.update_cooling_period.assert_called_once()
        # Verify the trade was recorded (behavioral result of the exit)
        assert len(portfolio.trades) == 1
        assert portfolio.trades[0].symbol == "AAPL"
        assert portfolio.trades[0].exit_reason == "STOP_LOSS"

    def test_exit_with_multiplier_futures(self):
        """Futures exit: P&L includes multiplier."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(
            symbol="MNQ-FUT",
            entry_price=18000.0,
            shares=1,
            multiplier=2.0,
            margin_cost=2200.0,
            current_price=18100.0,
        )
        portfolio.positions["MNQ-FUT"] = pos
        portfolio.cash -= 2200.0

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.exit_position(portfolio, "MNQ-FUT", "TARGET", exit_price_override=18100.0)

        trade = portfolio.trades[0]
        # P&L = (18100 - 18000) * 1 * 2.0 = 200
        assert trade.pnl == pytest.approx(200.0)


# =============================================================================
# TestPartialExitPosition
# =============================================================================


class TestPartialExitPosition:
    """Tests for ExitPipeline.partial_exit_position."""

    def test_partial_50pct_stock(self):
        """50% partial exit: shares reduced, trade is_partial=True."""
        portfolio = _make_portfolio("SMART", 10000.0)
        pos = _make_position(symbol="AAPL", entry_price=150.0, shares=10, current_price=160.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        result = pipeline.partial_exit_position(portfolio, "AAPL", 5.0, "PARTIAL_PROFIT")

        assert result is True
        # Position still exists with reduced shares
        assert "AAPL" in portfolio.positions
        assert portfolio.positions["AAPL"].shares == pytest.approx(5.0)
        assert portfolio.positions["AAPL"].partial_exit_done is True

        # Trade created with is_partial=True
        assert len(portfolio.trades) == 1
        trade = portfolio.trades[0]
        assert trade.is_partial is True
        assert trade.shares == pytest.approx(5.0)
        assert trade.exit_reason == "PARTIAL_PROFIT"

    def test_partial_cash_returned_for_long_stock(self):
        """Partial exit returns correct cash for long stock position."""
        portfolio = _make_portfolio("SMART", 10000.0)
        pos = _make_position(symbol="AAPL", entry_price=150.0, shares=10, current_price=160.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash = 8500.0  # after buying 10 shares at 150

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.partial_exit_position(portfolio, "AAPL", 5.0, "PARTIAL_PROFIT")

        # Cash returned: 5 * 160 - exit_commission
        trade = portfolio.trades[0]
        expected_cash = 8500.0 + (5.0 * 160.0) - trade.exit_commission
        assert portfolio.cash == pytest.approx(expected_cash, abs=0.01)

    def test_partial_margin_instrument_returns_margin_plus_pnl(self):
        """Margin instrument partial: returns margin_cost * partial_shares + PnL."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(
            symbol="IBUS500-CFD",
            entry_price=5000.0,
            shares=4,
            multiplier=1.0,
            margin_cost=500.0,
            current_price=5050.0,
        )
        portfolio.positions["IBUS500-CFD"] = pos
        portfolio.cash = 10000.0 - 500.0 * 4  # 8000

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.partial_exit_position(portfolio, "IBUS500-CFD", 2.0, "PARTIAL_PROFIT")

        trade = portfolio.trades[0]
        # PnL for partial: (5050 - 5000) * 2 * 1.0 = 100
        # Cash return: margin_cost(500) * 2 + pnl_cash(100) - commission
        expected_return = 500.0 * 2 + 100.0 - trade.exit_commission
        assert portfolio.cash == pytest.approx(8000.0 + expected_return, abs=0.01)

    def test_partial_does_not_remove_position(self):
        """Partial exit keeps position in portfolio."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL", shares=10, current_price=160.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.partial_exit_position(portfolio, "AAPL", 3.0, "PARTIAL_PROFIT")

        assert "AAPL" in portfolio.positions
        assert portfolio.positions["AAPL"].shares == pytest.approx(7.0)

    def test_partial_exceeding_shares_triggers_full_exit(self):
        """If partial shares >= total shares, it delegates to full exit."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL", shares=10, current_price=160.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        result = pipeline.partial_exit_position(portfolio, "AAPL", 10.0, "FULL_EXIT")

        # Should have done a full exit (delegates to exit_position)
        assert result is True
        assert "AAPL" not in portfolio.positions

    def test_partial_nonexistent_symbol_returns_false(self):
        """Partial exit on non-existent symbol returns False."""
        portfolio = _make_portfolio("SMART")
        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        result = pipeline.partial_exit_position(portfolio, "NONEXIST", 5.0, "PARTIAL")
        assert result is False


# =============================================================================
# TestProcessCloseRequests
# =============================================================================


@pytest.fixture
def _isolate_close_queue(tmp_path, monkeypatch):
    """Redirect close_queue StateStore to tmp_path for test isolation."""
    from src.persistence.store import StateStore

    monkeypatch.setattr("src.utils.close_queue._STORE", StateStore(tmp_path / "state"))
    monkeypatch.setattr(
        "src.utils.close_queue._LEGACY_PAPER_FILE", tmp_path / "close_requests.json"
    )
    monkeypatch.setattr(
        "src.utils.close_queue._LEGACY_IB_FILE", tmp_path / "ib_close_requests.json"
    )


def _queue_paper_request(request: dict) -> None:
    """Test helper: enqueue a paper close request via the public API."""
    from src.utils.close_queue import append_paper_close_requests

    append_paper_close_requests([request])


class TestProcessCloseRequests:
    """Tests for ExitPipeline.process_close_requests (Telegram IPC)."""

    def test_no_file_no_action(self, _isolate_close_queue):
        """Empty close queue -> no action."""
        portfolio = _make_portfolio("SMART")
        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        pipeline.process_close_requests()

        assert len(portfolio.trades) == 0

    def test_file_with_matching_symbol_triggers_exit(self, _isolate_close_queue):
        """Close request for a held symbol triggers exit."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL", current_price=155.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.scanner.get_current_price.return_value = 155.0

        _queue_paper_request(
            {
                "symbol": "AAPL",
                "portfolio": "smart",
                "requested_at": "2026-02-12T10:00:00",
            }
        )

        pipeline.process_close_requests()

        assert "AAPL" not in portfolio.positions
        assert len(portfolio.trades) == 1
        assert portfolio.trades[0].exit_reason == "MANUAL_TELEGRAM"

    def test_file_with_nonmatching_symbol_no_exit(self, _isolate_close_queue):
        """Close request for a symbol NOT held triggers no exit."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL")
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        _queue_paper_request(
            {
                "symbol": "MSFT",
                "portfolio": "smart",
                "requested_at": "2026-02-12T10:00:00",
            }
        )

        pipeline.process_close_requests()

        # AAPL should still be there, MSFT was never held
        assert "AAPL" in portfolio.positions
        assert len(portfolio.trades) == 0

    def test_corrupted_json_handled_gracefully(self, _isolate_close_queue, tmp_path):
        """Corrupted StateStore file does not crash process_close_requests."""
        portfolio = _make_portfolio("SMART")
        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        # Write garbage into the StateStore-backed file path.
        store_file = tmp_path / "state" / "ipc_queue" / "close_paper.json"
        store_file.parent.mkdir(parents=True, exist_ok=True)
        store_file.write_text("{invalid json!!")

        # Should not raise
        pipeline.process_close_requests()


# =============================================================================
# TestCheckSmartExits
# =============================================================================


class TestCheckSmartExits:
    """Tests for ExitPipeline.check_smart_exits (SMART A1 partial)."""

    def test_partial_exit_triggered_at_threshold(self):
        """Partial exit fires when P&L exceeds SMART partial threshold."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=1.5, partial_exit_fraction=0.5))
        portfolio = _make_portfolio("SMART")
        # Position with +2.0% profit (above 1.5% threshold)
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=102.0,
            partial_exit_done=False,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash = 9000.0

        pipeline = _make_exit_pipeline(config=config, portfolios={"smart": portfolio})

        pipeline.check_smart_exits(portfolio, "AAPL", pos, 102.0)

        # Partial exit should have been triggered
        assert len(portfolio.trades) == 1
        assert portfolio.trades[0].is_partial is True
        # Position should still exist with reduced shares
        assert "AAPL" in portfolio.positions
        assert portfolio.positions["AAPL"].at_breakeven is True

    def test_no_partial_if_already_done(self):
        """No partial exit if partial_exit_done is already True."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=1.5))
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=105.0,
            partial_exit_done=True,
        )
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(config=config, portfolios={"smart": portfolio})
        pipeline.check_smart_exits(portfolio, "AAPL", pos, 105.0)

        assert len(portfolio.trades) == 0

    def test_no_partial_if_below_threshold(self):
        """No partial exit if P&L is below the threshold."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=2.0))
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=101.0,
            partial_exit_done=False,
        )
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(config=config, portfolios={"smart": portfolio})
        pipeline.check_smart_exits(portfolio, "AAPL", pos, 101.0)

        assert len(portfolio.trades) == 0

    def test_trailing_stop_moved_to_breakeven_after_partial(self):
        """After SMART partial exit, trailing stop moves to entry price (long)."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=1.0, partial_exit_fraction=0.5))
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=102.0,
            trailing_stop=97.0,
            partial_exit_done=False,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash = 9000.0

        pipeline = _make_exit_pipeline(config=config, portfolios={"smart": portfolio})
        pipeline.check_smart_exits(portfolio, "AAPL", pos, 102.0)

        remaining = portfolio.positions.get("AAPL")
        assert remaining is not None
        # Trailing stop should be at least entry price for long
        assert remaining.trailing_stop >= 100.0


# =============================================================================
# TestCheckMaxExits
# =============================================================================


class TestCheckMaxExits:
    """Tests for ExitPipeline.check_max_exits (crypto/stock differentiated)."""

    def test_crypto_partial_at_threshold(self):
        """Crypto partial exit at config threshold (default 1.5%)."""
        portfolio = _make_portfolio("MAX")
        # BTC-USD with +3% profit (above default 1.5% crypto threshold)
        pos = _make_position(
            symbol="BTC-USD",
            entry_price=60000.0,
            shares=0.1,
            current_price=61800.0,
            partial_exit_done=False,
        )
        portfolio.positions["BTC-USD"] = pos
        portfolio.cash = 4000.0

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        pipeline.check_max_exits(portfolio, "BTC-USD", pos, 61800.0)

        # Partial should have been triggered via check_smart_partial_exit(portfolio_name="MAX")
        assert pos.partial_exit_done is True or len(portfolio.trades) > 0

    def test_stock_partial_at_threshold(self):
        """Stock partial exit at config threshold (default 2.0%)."""
        portfolio = _make_portfolio("MAX")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=103.0,
            partial_exit_done=False,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash = 9000.0

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        pipeline.check_max_exits(portfolio, "AAPL", pos, 103.0)

        # 3% profit >= 2.0% stock threshold → partial triggers
        assert pos.partial_exit_done is True

    def test_crypto_time_exit_at_24h(self):
        """Crypto time exit after 24h (low profit)."""
        portfolio = _make_portfolio("MAX")
        pos = _make_position(
            symbol="ETH-USD",
            entry_price=3000.0,
            shares=1.0,
            current_price=3005.0,
            entry_time=datetime.now(tz=UTC) - timedelta(hours=25),
            partial_exit_done=True,  # skip partial logic
        )
        portfolio.positions["ETH-USD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        result = pipeline.check_max_exits(portfolio, "ETH-USD", pos, 3005.0)

        # pnl_pct ~ 0.17% which is below time_exit_min_profit (1.0%)
        assert result == "TIME_EXIT"

    def test_stock_time_exit_at_48h(self):
        """Stock time exit after 48h market time (low profit)."""
        portfolio = _make_portfolio("MAX")
        # Use 97h to ensure >48h market time even with 2 weekend days subtracted
        pos = _make_position(
            symbol="MSFT",
            entry_price=400.0,
            shares=5,
            current_price=401.0,
            entry_time=datetime.now(tz=UTC) - timedelta(hours=97),
            partial_exit_done=True,
        )
        portfolio.positions["MSFT"] = pos

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        result = pipeline.check_max_exits(portfolio, "MSFT", pos, 401.0)

        # pnl_pct ~ 0.25% < 1.0% threshold
        assert result == "TIME_EXIT"

    def test_no_time_exit_if_profitable(self):
        """No time exit if position is above min profit threshold."""
        portfolio = _make_portfolio("MAX")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=102.0,
            entry_time=datetime.now(tz=UTC) - timedelta(hours=49),
            partial_exit_done=True,
        )
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        result = pipeline.check_max_exits(portfolio, "AAPL", pos, 102.0)

        # pnl_pct = 2.0% which is above time_exit_min_profit (1.0%)
        assert result is None

    def test_no_partial_if_already_done(self):
        """No partial exit if partial_exit_done is already True."""
        portfolio = _make_portfolio("MAX")
        pos = _make_position(
            symbol="BTC-USD",
            entry_price=60000.0,
            shares=0.1,
            current_price=62000.0,
            partial_exit_done=True,
            entry_time=datetime.now(tz=UTC) - timedelta(hours=1),
        )
        portfolio.positions["BTC-USD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        pipeline.check_max_exits(portfolio, "BTC-USD", pos, 62000.0)

        # No partial trade should have been created
        assert len(portfolio.trades) == 0


# =============================================================================
# TestCheckHybridExits
# =============================================================================


class TestCheckHybridExits:
    """Tests for ExitPipeline.check_hybrid_exits (HYBRID v2: SMART exits for all instruments)."""

    def test_crypto_delegates_to_smart_exits(self):
        """HYBRID crypto symbols delegate to check_smart_exits."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=1.0, partial_exit_fraction=0.5))
        portfolio = _make_portfolio("HYBRID")
        pos = _make_position(
            symbol="BTC-USD",
            entry_price=60000.0,
            shares=0.1,
            current_price=61200.0,
            partial_exit_done=False,
        )
        portfolio.positions["BTC-USD"] = pos
        portfolio.cash = 4000.0

        pipeline = _make_exit_pipeline(config=config, portfolios={"hybrid": portfolio})
        pipeline.check_hybrid_exits(portfolio, "BTC-USD", pos, 61200.0)

        # Should have triggered partial (2.0% profit > 1.0% threshold)
        assert len(portfolio.trades) >= 1
        assert portfolio.trades[0].is_partial is True

    def test_stocks_delegate_to_smart_exits(self):
        """HYBRID v2: stock symbols also delegate to check_smart_exits (partial exits apply)."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=1.0, partial_exit_fraction=0.5))
        portfolio = _make_portfolio("HYBRID")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=105.0,
            partial_exit_done=False,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash = 9000.0

        pipeline = _make_exit_pipeline(config=config, portfolios={"hybrid": portfolio})
        pipeline.check_hybrid_exits(portfolio, "AAPL", pos, 105.0)

        # HYBRID v2: SMART partial exits apply to ALL instruments (5% profit > 1% threshold)
        assert len(portfolio.trades) >= 1
        assert portfolio.trades[0].is_partial is True


# =============================================================================
# TestCheckCarverExits
# =============================================================================


class TestCheckCarverExits:
    """Tests for ExitPipeline.check_carver_exits (A1 partial like SMART)."""

    def test_carver_partial_exit_triggered(self):
        """CARVER partial exit uses SMART threshold."""
        config = _make_config(smart=SmartConfig(partial_exit_pct=1.0, partial_exit_fraction=0.5))
        portfolio = _make_portfolio("CARVER")
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=102.0,
            partial_exit_done=False,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash = 9000.0

        pipeline = _make_exit_pipeline(config=config, portfolios={"carver": portfolio})
        pipeline.check_carver_exits(portfolio, "AAPL", pos, 102.0)

        assert len(portfolio.trades) == 1
        assert portfolio.trades[0].is_partial is True
        assert portfolio.positions["AAPL"].at_breakeven is True


# =============================================================================
# TestUpdatePosition
# =============================================================================


class TestUpdatePosition:
    """Tests for ExitPipeline.update_position (core exit delegation)."""

    def test_eod_close_for_stocks(self):
        """EOD close is triggered for regular stocks near market close."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL")
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.calendar.should_close_for_eod.return_value = (
            True,
            "US market closing",
        )

        reason, price = pipeline.update_position("smart", "AAPL", pos, 155.0)

        assert reason is not None
        assert "EOD_CLOSE" in reason

    def test_no_eod_for_crypto(self):
        """Crypto symbols skip the EOD check entirely."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="BTC-USD", entry_price=60000.0, current_price=61000.0)
        portfolio.positions["BTC-USD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        # Even if calendar says close, crypto should skip EOD
        pipeline.calendar.should_close_for_eod.return_value = (True, "EOD!")

        reason, price = pipeline.update_position("smart", "BTC-USD", pos, 61000.0)

        # Should NOT return EOD (crypto skips), reason may be None or from evaluate_exit
        if reason is not None:
            assert "EOD" not in reason

    def test_no_eod_for_futures(self):
        """Futures symbols skip the EOD check (near-24h market)."""
        portfolio = _make_portfolio("CARVER")
        pos = _make_position(symbol="MES-FUT", entry_price=5000.0, current_price=5010.0)
        portfolio.positions["MES-FUT"] = pos

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.calendar.should_close_for_eod.return_value = (True, "closing")

        reason, price = pipeline.update_position("carver", "MES-FUT", pos, 5010.0)

        if reason is not None:
            assert "EOD" not in reason

    def test_no_trailing_stop_after_market_close_for_equity(self):
        """Stale-price trailing stops must NOT fire after the equity exchange
        closes — even if the price (last bar) is below the trail level. The
        2026-04-29 incident: VAR.OL trailing-stop fired at 18:45 CET (Oslo
        closed at 16:30), paper closed at the stale price, IB couldn't
        execute, position became orphan. Position is held overnight; trail
        is re-evaluated when the market re-opens with live ticks.
        """
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(
            symbol="VAR.OL",
            entry_price=46.0,
            current_price=44.0,  # Stale tick below trail
            trailing_stop=45.0,  # Trail level — would fire if evaluated
        )
        portfolio.positions["VAR.OL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        # Calendar says: market is closed
        pipeline.calendar.is_market_open = MagicMock(return_value=False)
        pipeline.calendar.should_close_for_eod.return_value = (False, "")

        reason, price = pipeline.update_position("carver", "VAR.OL", pos, 44.0)

        # Trail must NOT fire while market is closed. Position stays open.
        assert reason is None, (
            f"Trail-stop fired at stale price post-close (reason={reason!r}). "
            f"This produces IB orphans because IB cannot execute on a closed "
            f"exchange. Should be deferred to next open."
        )

    def test_trailing_stop_still_fires_when_market_open(self):
        """Regression guard: when market IS open, trailing-stop logic must
        continue to fire normally. Only the closed-market path is gated."""
        portfolio = _make_portfolio("CARVER", 10000.0)
        pos = _make_position(
            symbol="VAR.OL",
            entry_price=46.0,
            current_price=44.0,
            stop_loss=45.0,  # Stop-loss level — clearly hit
            trailing_stop=45.0,
        )
        portfolio.positions["VAR.OL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"carver": portfolio})
        pipeline.calendar.is_market_open = MagicMock(return_value=True)
        pipeline.calendar.should_close_for_eod.return_value = (False, "")

        reason, price = pipeline.update_position("carver", "VAR.OL", pos, 44.0)

        # Some exit reason should be returned (STOP_LOSS or TRAILING_STOP).
        assert reason is not None

    def test_crypto_exits_unaffected_by_market_hours(self):
        """24/7 crypto must NOT be affected by the new market-hours gate."""
        portfolio = _make_portfolio("MAX", 10000.0)
        pos = _make_position(
            symbol="BTC-USD",
            entry_price=60000.0,
            current_price=58000.0,
            stop_loss=59000.0,
            trailing_stop=59000.0,
        )
        portfolio.positions["BTC-USD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        # Even if calendar said market is "closed", crypto runs 24/7.
        pipeline.calendar.is_market_open = MagicMock(return_value=False)
        pipeline.calendar.should_close_for_eod.return_value = (False, "")

        reason, price = pipeline.update_position("max", "BTC-USD", pos, 58000.0)

        # Crypto must still evaluate exits regardless of calendar state.
        assert reason is not None

    def test_stop_loss_hit_returns_exit(self):
        """When price drops below stop, evaluate_exit returns STOP_LOSS."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            trailing_stop=145.0,
            current_price=144.0,
        )
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        reason, price = pipeline.update_position("smart", "AAPL", pos, 144.0)

        assert reason is not None
        assert "STOP" in reason

    def test_target_hit_returns_exit(self):
        """When price exceeds target, evaluate_exit returns TARGET."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            trailing_stop=145.0,
            target=160.0,
            current_price=161.0,
        )
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        reason, price = pipeline.update_position("smart", "AAPL", pos, 161.0)

        assert reason is not None
        assert "TARGET" in reason

    def test_nonexistent_portfolio_returns_none(self):
        """update_position with a missing portfolio key returns (None, None)."""
        pipeline = _make_exit_pipeline(portfolios={"smart": _make_portfolio("SMART")})
        pos = _make_position(symbol="AAPL")

        reason, price = pipeline.update_position("nonexistent", "AAPL", pos, 155.0)

        assert reason is None
        assert price is None


# =============================================================================
# TestSignalAwareReset
# =============================================================================


class TestSignalAwareReset:
    """Tests for ExitPipeline.try_signal_aware_reset (V1)."""

    def test_reset_when_signal_supports(self):
        """V1 reset succeeds when signal still supports the direction."""
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1=SignalAwareTrailingConfig(
                    enabled=True,
                    max_resets_per_position=2,
                    cooldown_minutes=5,
                    min_score_for_reset=10,
                    portfolios=["smart"],
                ),
            )
        )
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            direction="long",
            atr=2.5,
            highest_price=158.0,
            trailing_resets=0,
        )
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(config=config, portfolios={"smart": portfolio})
        pipeline.scanner.get_signal_smart.return_value = {"score": 30}

        result = pipeline.try_signal_aware_reset("smart", "AAPL", pos, 155.0)

        assert result is True
        assert pos.trailing_resets == 1
        assert pos.last_reset_time is not None

    def test_no_reset_when_max_resets_reached(self):
        """No reset when trailing_resets >= max_resets."""
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1=SignalAwareTrailingConfig(
                    enabled=True,
                    max_resets_per_position=2,
                    portfolios=["smart"],
                ),
            )
        )
        pos = _make_position(symbol="AAPL", trailing_resets=2)

        pipeline = _make_exit_pipeline(
            config=config, portfolios={"smart": _make_portfolio("SMART")}
        )

        result = pipeline.try_signal_aware_reset("smart", "AAPL", pos, 155.0)
        assert result is False

    def test_no_reset_when_v1_disabled(self):
        """No reset when v1.enabled is False."""
        config = _make_config(
            signal_aware=SignalAwareConfig(v1=SignalAwareTrailingConfig(enabled=False))
        )
        pos = _make_position(symbol="AAPL")

        pipeline = _make_exit_pipeline(
            config=config, portfolios={"smart": _make_portfolio("SMART")}
        )

        result = pipeline.try_signal_aware_reset("smart", "AAPL", pos, 155.0)
        assert result is False

    def test_no_reset_for_non_signal_aware_portfolio(self):
        """No reset for portfolios not in signal_aware.v1.portfolios."""
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1=SignalAwareTrailingConfig(enabled=True, portfolios=["smart"]),
            )
        )
        pos = _make_position(symbol="AAPL")

        pipeline = _make_exit_pipeline(
            config=config,
            portfolios={"conservative": _make_portfolio("CONSERVATIVE")},
        )

        result = pipeline.try_signal_aware_reset("conservative", "AAPL", pos, 155.0)
        assert result is False


# =============================================================================
# TestSignalAwareHoldV2
# =============================================================================


class TestSignalAwareHoldV2:
    """Tests for ExitPipeline.try_signal_aware_hold_v2 (V2)."""

    def test_hold_when_no_opposing_signal(self):
        """V2 hold succeeds when no opposing signal exists."""
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2=SignalAwareTrailingV2Config(
                    enabled=True,
                    max_holds_per_position=3,
                    cooldown_minutes=5,
                    min_opposing_score=25,
                    portfolios=["smart"],
                ),
            )
        )
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL", direction="long", trailing_holds=0)
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(config=config, portfolios={"smart": portfolio})
        # Signal score = 10 (positive, same direction as long) -> NOT opposing
        pipeline.scanner.get_signal_smart.return_value = {"score": 10}

        result = pipeline.try_signal_aware_hold_v2("smart", "AAPL", pos, 155.0)

        assert result is True
        assert pos.trailing_holds == 1

    def test_no_hold_when_opposing_signal(self):
        """V2 does NOT hold when a strong opposing signal exists."""
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2=SignalAwareTrailingV2Config(
                    enabled=True,
                    max_holds_per_position=3,
                    min_opposing_score=25,
                    portfolios=["smart"],
                ),
            )
        )
        pos = _make_position(symbol="AAPL", direction="long", trailing_holds=0)

        pipeline = _make_exit_pipeline(
            config=config, portfolios={"smart": _make_portfolio("SMART")}
        )
        # Score = -30 (strongly opposing for a long position)
        pipeline.scanner.get_signal_smart.return_value = {"score": -30}

        result = pipeline.try_signal_aware_hold_v2("smart", "AAPL", pos, 155.0)

        assert result is False

    def test_no_hold_when_max_holds_reached(self):
        """No hold when trailing_holds >= max_holds."""
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2=SignalAwareTrailingV2Config(
                    enabled=True,
                    max_holds_per_position=3,
                    portfolios=["smart"],
                ),
            )
        )
        pos = _make_position(symbol="AAPL", trailing_holds=3)

        pipeline = _make_exit_pipeline(
            config=config, portfolios={"smart": _make_portfolio("SMART")}
        )

        result = pipeline.try_signal_aware_hold_v2("smart", "AAPL", pos, 155.0)
        assert result is False


# =============================================================================
# TestUpdateAllPositions
# =============================================================================


class TestUpdateAllPositions:
    """Tests for ExitPipeline.update_all_positions (full loop)."""

    def test_price_update_propagates(self):
        """Current price is updated from scanner for each position."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL", current_price=150.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.scanner.get_current_price.return_value = 157.0

        with patch(
            "src.paper_trading.exit_pipeline.get_price_in_usd",
            side_effect=lambda p, s: p,
        ):
            pipeline.update_all_positions()

        # If position still exists (no exit triggered), price should be updated
        if "AAPL" in portfolio.positions:
            assert portfolio.positions["AAPL"].current_price == pytest.approx(157.0)

    def test_stop_loss_triggers_full_exit(self):
        """Position hitting stop loss during update loop gets exited."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(
            symbol="AAPL",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            trailing_stop=145.0,
            current_price=150.0,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        # Return price below stop
        pipeline.scanner.get_current_price.return_value = 143.0

        with patch(
            "src.paper_trading.exit_pipeline.get_price_in_usd",
            side_effect=lambda p, s: p,
        ):
            pipeline.update_all_positions()

        assert "AAPL" not in portfolio.positions
        assert len(portfolio.trades) >= 1

    def test_none_price_skips_position(self):
        """If scanner returns None price, position is skipped without error."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL")
        portfolio.positions["AAPL"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.scanner.get_current_price.return_value = None

        with patch(
            "src.paper_trading.exit_pipeline.get_price_in_usd",
            side_effect=lambda p, s: p,
        ):
            pipeline.update_all_positions()

        # Position should still be there (skipped)
        assert "AAPL" in portfolio.positions

    def test_max_portfolio_time_exit_in_loop(self):
        """MAX portfolio time exit is processed in update_all_positions."""
        portfolio = _make_portfolio("MAX")
        # 97h ensures >48h market time even with 2 weekend days subtracted
        pos = _make_position(
            symbol="AAPL",
            entry_price=100.0,
            shares=10,
            current_price=100.5,
            entry_time=datetime.now(tz=UTC) - timedelta(hours=97),
            partial_exit_done=True,
        )
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 100.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"max": portfolio})
        pipeline.scanner.get_current_price.return_value = 100.5

        with patch(
            "src.paper_trading.exit_pipeline.get_price_in_usd",
            side_effect=lambda p, s: p,
        ):
            pipeline.update_all_positions()

        # Position should be exited due to TIME_EXIT
        assert "AAPL" not in portfolio.positions
        assert any("TIME_EXIT" in t.exit_reason for t in portfolio.trades)

    def test_error_in_one_position_does_not_crash_loop(self):
        """An error updating one position does not prevent updating others."""
        portfolio = _make_portfolio("SMART")
        pos_a = _make_position(symbol="AAPL", current_price=150.0)
        pos_b = _make_position(symbol="MSFT", current_price=300.0)
        portfolio.positions["AAPL"] = pos_a
        portfolio.positions["MSFT"] = pos_b
        portfolio.cash -= 150.0 * 10 + 300.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})

        # First call raises, second succeeds
        pipeline.scanner.get_current_price.side_effect = [
            RuntimeError("fetch failed"),
            305.0,
        ]

        with patch(
            "src.paper_trading.exit_pipeline.get_price_in_usd",
            side_effect=lambda p, s: p,
        ):
            # Should not raise
            pipeline.update_all_positions()


# =============================================================================
# TestCfdEodClose
# =============================================================================


class TestCfdEodClose:
    """Tests for CFD index positions being subject to EOD close (v3.55.2 bug fix).

    CFDs follow their underlying exchange hours (e.g., IBJP225-CFD follows
    TSE 09:00-15:00 JST) and must NOT be blanket-exempted from EOD checks.
    """

    def test_eod_close_for_cfd_jp_market(self):
        """CFD index position is closed when should_close_for_eod returns True."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="IBJP225-CFD", entry_price=38000.0, current_price=38100.0)
        portfolio.positions["IBJP225-CFD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.calendar.should_close_for_eod.return_value = (
            True,
            "JP closes 15:00",
        )

        reason, price = pipeline.update_position("smart", "IBJP225-CFD", pos, 38100.0)

        assert reason is not None
        assert "EOD_CLOSE" in reason
        assert "JP closes" in reason

    def test_friday_close_for_cfd(self):
        """CFD index position triggers Friday close when in window."""
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="IBJP225-CFD", entry_price=38000.0, current_price=38100.0)
        portfolio.positions["IBJP225-CFD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        # EOD check passes (not in last N minutes), but Friday close triggers
        pipeline.calendar.should_close_for_eod.return_value = (False, "")
        pipeline.calendar.is_friday_close_window.return_value = (
            True,
            "Friday close window (JP after 14:30 JST)",
        )

        reason, price = pipeline.update_position("smart", "IBJP225-CFD", pos, 38100.0)

        assert reason is not None
        assert "FRIDAY_CLOSE" in reason

    def test_weekend_forces_close_for_daytime_market(self):
        """should_close_for_eod returns True on Saturday for daytime markets."""
        from src.calendar.trading_calendar import TradingCalendar

        cal = TradingCalendar()
        # Test with a Saturday datetime

        saturday = datetime(2026, 2, 14, 12, 0, 0)  # A Saturday

        with patch("src.calendar.trading_calendar.datetime") as mock_dt:
            mock_dt.now.return_value = saturday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            # Direct call — weekend for JP should return True
            should_close, reason = cal.should_close_for_eod("IBJP225-CFD")
            assert should_close is True
            assert "Weekend" in reason

    def test_cfd_not_exempt_from_signal_aware_check(self):
        """CFDs use is_market_open for signal-aware trailing instead of blanket True."""
        portfolio = _make_portfolio("HYBRID")
        pos = _make_position(
            symbol="IBUS500-CFD",
            entry_price=5000.0,
            current_price=4990.0,
            stop_loss=4980.0,
            trailing_stop=4980.0,
        )
        portfolio.positions["IBUS500-CFD"] = pos

        pipeline = _make_exit_pipeline(portfolios={"hybrid": portfolio})
        # Market is closed — entire exit evaluation must be deferred for CFDs
        # too (incident 2026-04-29: CFDs follow underlying exchange hours;
        # closing on a stale tick produces an IB orphan that can't execute).
        pipeline.calendar.is_market_open.return_value = False
        pipeline.calendar.should_close_for_eod.return_value = (False, "")
        pipeline.calendar.is_friday_close_window.return_value = (False, "")

        reason, price = pipeline.update_position("hybrid", "IBUS500-CFD", pos, 4975.0)

        # With market closed, exit is deferred regardless of trail-stop hit.
        # Signal-aware reset is also skipped (no reset attempt on closed market).
        # Position will be re-evaluated when the underlying market re-opens.
        assert reason is None


class TestCloseRequestsTOCTOU:
    """Verify the close-queue read+clear is atomic (now via StateStore.transact)."""

    def test_exit_pipeline_toctou_atomic(self, _isolate_close_queue, tmp_path):
        """After process_close_requests finishes, the queue is empty.

        Atomicity is now provided by StateStore.transact (single lock
        acquisition around read-modify-write) — this test verifies the
        visible invariant: processing happened, queue is empty, no TOCTOU
        gap where a concurrent write could be lost.
        """
        portfolio = _make_portfolio("SMART")
        pos = _make_position(symbol="AAPL", current_price=155.0)
        portfolio.positions["AAPL"] = pos
        portfolio.cash -= 150.0 * 10

        pipeline = _make_exit_pipeline(portfolios={"smart": portfolio})
        pipeline.scanner.get_current_price.return_value = 155.0

        _queue_paper_request(
            {
                "symbol": "AAPL",
                "portfolio": "smart",
                "requested_at": datetime.now(tz=UTC).isoformat(),
            }
        )

        pipeline.process_close_requests()

        # The position should have been closed
        assert "AAPL" not in portfolio.positions
        assert len(portfolio.trades) == 1

        # The StateStore queue should be empty (items list cleared)
        from src.utils.close_queue import drain_paper_close_requests

        assert drain_paper_close_requests() == []
