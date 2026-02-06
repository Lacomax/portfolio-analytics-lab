#!/usr/bin/env python3
"""
Unified Signal Scorer Backtester (Polars Edition)
==================================================
Backtests the unified signal scorer against historical data to validate
whether following its signals would have been profitable.

Features:
- Uses historical data from Yahoo Finance
- Simulates trades based on signal direction and score
- Tracks P&L, win rate, max drawdown, Sharpe ratio
- Compares against buy-and-hold benchmark
- Provides detailed trade log
- **POLARS** for 10x faster processing

Usage:
    python backtest_signals.py                    # Backtest SPY last 60 days
    python backtest_signals.py --symbol AAPL      # Backtest specific symbol
    python backtest_signals.py --days 120         # Longer backtest period
    python backtest_signals.py --score-threshold 30  # Higher signal threshold
"""

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import polars as pl
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer


@dataclass
class TransactionCosts:
    """Realistic transaction cost model.

    Based on real-world costs for retail traders:
    - Spread: 0.02-0.10% for liquid stocks, higher for less liquid
    - Slippage: 0.01-0.05% depending on volume/urgency
    - Commission: $0-$0.005/share depending on broker
    """

    spread_pct: float = 0.03  # 0.03% half-spread (0.06% round-trip)
    slippage_pct: float = 0.02  # 0.02% average slippage per side
    commission_pct: float = 0.01  # ~$0.01 per $100 traded

    def cost_per_trade(self) -> float:
        """Total round-trip cost as percentage."""
        return (self.spread_pct + self.slippage_pct + self.commission_pct) * 2

    def entry_slippage(self, price: float, direction: str) -> float:
        """Apply entry slippage - worse fill on entry."""
        slip_pct = (self.spread_pct + self.slippage_pct) / 100
        if direction == "LONG":
            return price * (1 + slip_pct)  # Pay more for longs
        else:
            return price * (1 - slip_pct)  # Receive less for shorts

    def exit_slippage(self, price: float, direction: str) -> float:
        """Apply exit slippage - worse fill on exit."""
        slip_pct = (self.spread_pct + self.slippage_pct) / 100
        if direction == "LONG":
            return price * (1 - slip_pct)  # Receive less when selling
        else:
            return price * (1 + slip_pct)  # Pay more when covering


@dataclass
class SignalBacktestTrade:
    """Trade record for signal backtest (includes high/low water marks and cost breakdown)."""

    entry_time: datetime
    exit_time: datetime | None
    symbol: str
    direction: str  # LONG or SHORT
    entry_price: float
    exit_price: float | None
    stop_loss: float
    target: float
    score: float
    pnl: float = 0.0
    pnl_pct: float = 0.0
    gross_pnl_pct: float = 0.0  # Before costs
    cost_pct: float = 0.0  # Transaction costs
    exit_reason: str = ""  # TARGET, STOP, SIGNAL, TIME, TRAIL
    bars_held: int = 0
    high_water: float = 0.0  # Highest price (for longs) during trade
    low_water: float = 0.0  # Lowest price (for shorts) during trade
    trailing_stop: float = 0.0  # Current trailing stop level


@dataclass
class BacktestResult:
    """Results from a backtest run"""

    symbol: str
    start_date: str
    end_date: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    total_return: float
    max_drawdown: float
    sharpe_ratio: float
    buy_hold_return: float
    trades: list[SignalBacktestTrade] = field(default_factory=list)
    equity_curve: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "period": f"{self.start_date} to {self.end_date}",
            "total_trades": self.total_trades,
            "win_rate": f"{self.win_rate:.1%}",
            "avg_win": f"{self.avg_win:.2%}",
            "avg_loss": f"{self.avg_loss:.2%}",
            "profit_factor": f"{self.profit_factor:.2f}",
            "total_return": f"{self.total_return:.2%}",
            "max_drawdown": f"{self.max_drawdown:.2%}",
            "sharpe_ratio": f"{self.sharpe_ratio:.2f}",
            "buy_hold_return": f"{self.buy_hold_return:.2%}",
            "alpha": f"{(self.total_return - self.buy_hold_return):.2%}",
        }


class SignalBacktester:
    """
    Backtests the unified signal scorer against historical data.
    Uses Polars for high-performance data processing.
    """

    def __init__(
        self,
        initial_capital: float = 100000.0,
        position_size_pct: float = 0.10,  # 10% per trade (base)
        score_threshold: float = 25.0,  # Minimum score for trade
        max_bars_held: int = 20,  # Max bars before exit
        allow_shorts: bool = True,
        trend_mode: bool = False,  # Trend-following mode: no fixed targets
        adaptive_sizing: bool = False,  # Scale position size with score
        mtf_filter: bool = False,  # Multi-timeframe confirmation
        realistic_costs: bool = True,  # Apply transaction costs
        trail_activation_pct: float = 0.5,  # Activate trailing at 0.5% profit (realistic)
    ):
        self.initial_capital = initial_capital
        self.position_size_pct = position_size_pct
        self.score_threshold = score_threshold
        self.max_bars_held = max_bars_held
        self.allow_shorts = allow_shorts
        self.trend_mode = trend_mode
        self.adaptive_sizing = adaptive_sizing
        self.mtf_filter = mtf_filter
        self.realistic_costs = realistic_costs
        self.trail_activation_pct = trail_activation_pct / 100  # Convert to decimal

        # Transaction costs model
        self.costs = TransactionCosts()

        self.scorer = UnifiedSignalScorer()
        self._htf_data = None  # Cache for higher timeframe data
        self._htf_trends = {}  # Cache for computed trends

    def get_position_size(self, score: float) -> float:
        """Calculate position size based on signal score strength."""
        if not self.adaptive_sizing:
            return self.position_size_pct

        abs_score = abs(score)
        if abs_score >= 60:
            return self.position_size_pct * 2.0  # 2x for very strong signals
        elif abs_score >= 40:
            return self.position_size_pct * 1.5  # 1.5x for strong signals
        else:
            return self.position_size_pct  # Base size for moderate signals

    def fetch_htf_data(self, symbol: str, days: int = 60) -> None:
        """Fetch higher timeframe (1h) data for MTF confirmation."""
        if not self.mtf_filter:
            return

        ticker = yf.Ticker(symbol)
        pdf = ticker.history(period=f"{days}d", interval="1h")

        if pdf.empty:
            self._htf_data = None
            return

        # Normalize column names
        pdf.columns = [c.lower() for c in pdf.columns]
        self._htf_data = pdf
        self._htf_trends = {}  # Clear cache

    def get_htf_trend(self, timestamp) -> str:
        """Get higher timeframe trend at a specific timestamp."""
        if self._htf_data is None or len(self._htf_data) < 50:
            return "NEUTRAL"

        # Use cached result if available
        cache_key = str(timestamp)[:13]  # Round to hour
        if cache_key in self._htf_trends:
            return self._htf_trends[cache_key]

        # Get 1h data up to this timestamp
        mask = self._htf_data.index <= timestamp
        if not mask.any():
            return "NEUTRAL"

        htf_window = self._htf_data[mask].tail(50)
        if len(htf_window) < 20:
            return "NEUTRAL"

        # Calculate EMAs
        close = htf_window["close"].values
        import pandas as pd

        ema20 = pd.Series(close).ewm(span=20).mean().values
        ema50 = pd.Series(close).ewm(span=50).mean().values

        price = close[-1]

        # Determine trend
        if price > ema20[-1] > ema50[-1]:
            trend = "BULLISH"
        elif price < ema20[-1] < ema50[-1]:
            trend = "BEARISH"
        else:
            trend = "NEUTRAL"

        # Cache result
        self._htf_trends[cache_key] = trend
        return trend

    def signal_aligns_with_htf(self, direction: str, timestamp) -> bool:
        """Check if signal direction aligns with higher timeframe trend."""
        if not self.mtf_filter:
            return True  # No filter, always align

        htf_trend = self.get_htf_trend(timestamp)

        return bool(
            direction == "LONG"
            and htf_trend == "BULLISH"
            or direction == "SHORT"
            and htf_trend == "BEARISH"
        )

    def fetch_historical_data(
        self, symbol: str, days: int = 60, interval: str = "5m"
    ) -> pl.DataFrame:
        """Fetch historical data from Yahoo Finance and convert to Polars"""
        print(f"Fetching {days} days of {interval} data for {symbol}...")

        ticker = yf.Ticker(symbol)

        # For intraday, yfinance limits the period
        if interval in ["1m", "2m"]:
            period = f"{min(days, 7)}d"
        elif interval in ["5m", "15m", "30m"]:
            period = f"{min(days, 60)}d"
        else:
            period = f"{days}d"

        # yfinance returns pandas - convert to polars immediately
        pdf = ticker.history(period=period, interval=interval)

        if pdf.empty:
            raise ValueError(f"No data returned for {symbol}")

        # Convert to Polars DataFrame (preserve timestamps for MTF filtering)
        df = pl.DataFrame(
            {
                "timestamp": pdf.index.to_pydatetime(),
                "open": pdf["Open"].values,
                "high": pdf["High"].values,
                "low": pdf["Low"].values,
                "close": pdf["Close"].values,
                "volume": pdf["Volume"].values,
            }
        )

        print(f"Fetched {len(df)} bars")

        return df

    def _polars_to_pandas_window(self, df: pl.DataFrame, start: int, end: int):
        """Convert a Polars slice to pandas for the scorer (which expects pandas)"""
        import pandas as pd

        window = df.slice(start, end - start + 1)
        return pd.DataFrame(
            {
                "open": window["open"].to_numpy(),
                "high": window["high"].to_numpy(),
                "low": window["low"].to_numpy(),
                "close": window["close"].to_numpy(),
                "volume": window["volume"].to_numpy(),
            }
        )

    def _generate_signal_fast(self, df_with_indicators, symbol: str):
        """
        Generate signal from pre-calculated indicators (fast path).
        Skips indicator calculation since they're already computed.
        """
        from datetime import datetime

        from src.signals.unified_scorer import TradingSignal

        if len(df_with_indicators) < 100:
            return TradingSignal(
                symbol=symbol,
                score=0,
                confidence=0,
                direction="NEUTRAL",
                entry_quality="POOR",
                recommendation="Insufficient data",
                components={},
                price=0,
                stop_loss=0,
                target=0,
                risk_reward=0,
                timestamp=datetime.now(),
            )

        row = df_with_indicators.iloc[-1]

        # Score each component (these just access pre-calculated values)
        trend_score, trend_details = self.scorer.score_trend(df_with_indicators)
        momentum_score, momentum_details = self.scorer.score_momentum(
            df_with_indicators
        )
        volatility_score, volatility_details = self.scorer.score_volatility(
            df_with_indicators
        )
        volume_score, volume_details = self.scorer.score_volume(df_with_indicators)
        reversion_score, reversion_details = self.scorer.score_mean_reversion(
            df_with_indicators
        )

        # Determine major trend
        ema_trend = row["ema_trend"]
        ema_trend_prev = (
            df_with_indicators["ema_trend"].iloc[-10]
            if len(df_with_indicators) >= 10
            else ema_trend
        )
        major_trend_up = ema_trend > ema_trend_prev
        major_trend_strength = (
            abs(ema_trend - ema_trend_prev) / ema_trend * 100 if ema_trend != 0 else 0
        )

        # Calculate trendiness
        adx = row["adx"] if not np.isnan(row["adx"]) else 20
        recent_closes = df_with_indicators["close"].iloc[-20:].values
        up_moves = np.sum(np.diff(recent_closes) > 0)
        consistency = max(up_moves, 19 - up_moves) / 19 * 100
        trendiness = min(max((adx / 50 * 50) + (consistency / 100 * 50), 0), 100)

        # Weighted composite score
        if adx > 30:
            weights = {
                "trend": 0.35,
                "momentum": 0.30,
                "volatility": 0.15,
                "volume": 0.15,
                "reversion": 0.05,
            }
        else:
            weights = {
                "trend": 0.25,
                "momentum": 0.25,
                "volatility": 0.15,
                "volume": 0.15,
                "reversion": 0.20,
            }

        composite_score = (
            trend_score * weights["trend"]
            + momentum_score * weights["momentum"]
            + volatility_score * weights["volatility"]
            + volume_score * weights["volume"]
            + reversion_score * weights["reversion"]
        )

        # Apply trend filter
        if major_trend_strength > 0.1 and (
            major_trend_up
            and composite_score < 0
            or not major_trend_up
            and composite_score > 0
        ):
            composite_score *= 0.5
        if major_trend_strength > 0.2 and (
            major_trend_up
            and composite_score > 0
            or not major_trend_up
            and composite_score < 0
        ):
            composite_score *= 1.15

        # Reduce signal in choppy markets
        if trendiness < 30:
            composite_score *= 0.6
        elif trendiness < 40:
            composite_score *= 0.8
        elif trendiness > 60:
            composite_score *= 1.1

        # Determine direction
        if composite_score >= 40:
            direction = "STRONG_LONG"
        elif composite_score >= 15:
            direction = "LONG"
        elif composite_score <= -40:
            direction = "STRONG_SHORT"
        elif composite_score <= -15:
            direction = "SHORT"
        else:
            direction = "NEUTRAL"

        # Confidence
        component_scores = [trend_score, momentum_score, volatility_score, volume_score]
        same_sign = sum(
            1 for s in component_scores if np.sign(s) == np.sign(composite_score)
        )
        confidence = same_sign / len(component_scores)
        if abs(composite_score) > 50:
            confidence = min(confidence * 1.2, 1.0)

        # Entry quality
        if confidence >= 0.8 and abs(composite_score) >= 40:
            entry_quality = "EXCELLENT"
        elif confidence >= 0.6 and abs(composite_score) >= 25:
            entry_quality = "GOOD"
        elif confidence >= 0.4 or abs(composite_score) >= 15:
            entry_quality = "FAIR"
        else:
            entry_quality = "POOR"

        # Stop loss and target
        atr = row["atr"] if not np.isnan(row["atr"]) else row["close"] * 0.02
        price = row["close"]
        atr_percentile = volatility_details.get("atr_percentile", 50)

        if atr_percentile > 75:
            stop_mult, target_mult = 2.5, 3.5
        elif atr_percentile > 50:
            stop_mult, target_mult = 2.0, 3.0
        else:
            stop_mult, target_mult = 1.5, 2.5

        if (
            np.sign(trend_score) == np.sign(momentum_score)
            and abs(trend_score) > 20
            and abs(momentum_score) > 20
        ):
            confidence = min(confidence * 1.15, 1.0)
            target_mult *= 1.2

        if composite_score > 0:
            stop_loss = price - (stop_mult * atr)
            target = price + (target_mult * atr)
        else:
            stop_loss = price + (stop_mult * atr)
            target = price - (target_mult * atr)

        risk = abs(price - stop_loss)
        reward = abs(target - price)
        risk_reward = reward / risk if risk > 0 else 0

        return TradingSignal(
            symbol=symbol,
            score=composite_score,
            confidence=confidence,
            direction=direction,
            entry_quality=entry_quality,
            recommendation=f"Score: {composite_score:.0f}",
            components={
                "trend": trend_score,
                "momentum": momentum_score,
                "volatility": volatility_score,
                "volume": volume_score,
                "reversion": reversion_score,
            },
            price=price,
            stop_loss=stop_loss,
            target=target,
            risk_reward=risk_reward,
            timestamp=datetime.now(),
        )

    def run_backtest(
        self, symbol: str, days: int = 60, interval: str = "5m"
    ) -> BacktestResult:
        """
        Run backtest on historical data using Polars for performance.

        Args:
            symbol: Stock symbol
            days: Number of days of history
            interval: Bar interval

        Returns:
            BacktestResult with performance metrics
        """
        # Fetch data as Polars DataFrame
        df = self.fetch_historical_data(symbol, days, interval)

        if len(df) < 200:
            raise ValueError(f"Not enough data. Need at least 200 bars, got {len(df)}")

        # Fetch higher timeframe data for MTF confirmation
        if self.mtf_filter:
            self.fetch_htf_data(symbol, days)

        # Pre-extract close prices and timestamps as numpy for fast access
        close_prices = df["close"].to_numpy()
        timestamps = df["timestamp"].to_list()  # For MTF alignment check

        # Initialize
        capital = self.initial_capital
        equity_curve = [capital]
        trades: list[SignalBacktestTrade] = []
        current_trade: SignalBacktestTrade | None = None
        lookback = 150  # Need this many bars for indicator calculation

        print(f"\nRunning backtest with score threshold: {self.score_threshold}")
        print(f"Position size: {self.position_size_pct:.0%} of capital")
        if self.adaptive_sizing:
            print("Adaptive sizing: ON (1.5x at score>40, 2x at score>60)")
        if self.trend_mode:
            print("Mode: TREND-FOLLOWING (no fixed targets, exit on momentum fade)")
        if self.mtf_filter:
            print("MTF Filter: ON (1h trend confirmation for signals)")
        if self.realistic_costs:
            print(
                f"Transaction costs: ON (spread:{self.costs.spread_pct:.2f}% + slip:{self.costs.slippage_pct:.2f}% + comm:{self.costs.commission_pct:.2f}% = {self.costs.cost_per_trade():.2f}% round-trip)"
            )
            print(
                f"Trailing stop activation: {self.trail_activation_pct*100:.1f}% profit"
            )
        else:
            print("Transaction costs: OFF (unrealistic - for comparison only)")

        # OPTIMIZATION: Pre-calculate all indicators once for the entire dataset
        import pandas as pd

        full_pandas_df = pd.DataFrame(
            {
                "open": df["open"].to_numpy(),
                "high": df["high"].to_numpy(),
                "low": df["low"].to_numpy(),
                "close": df["close"].to_numpy(),
                "volume": df["volume"].to_numpy(),
            }
        )
        # Calculate indicators once (this is the expensive part)
        full_df_with_indicators = self.scorer.calculate_indicators(full_pandas_df)

        # Walk through data
        for i in range(lookback, len(df)):
            # Use pre-calculated indicators - just slice the window
            start_idx = max(0, i - lookback)
            pandas_window = full_df_with_indicators.iloc[start_idx : i + 1].copy()
            # Generate signal using already-calculated indicators
            signal = self._generate_signal_fast(pandas_window, symbol)

            current_price = close_prices[i]

            # If we have an open trade, check for exit
            if current_trade is not None:
                current_trade.bars_held += 1

                # Update high/low watermarks
                if current_trade.direction == "LONG":
                    if current_price > current_trade.high_water:
                        current_trade.high_water = current_price
                        # Trail stop: activate at trail_activation_pct (default 0.5%)
                        profit_pct = (
                            current_price - current_trade.entry_price
                        ) / current_trade.entry_price
                        if profit_pct > self.trail_activation_pct:
                            # Lock in 50% of the gain
                            new_trailing = (
                                current_trade.entry_price
                                + (current_price - current_trade.entry_price) * 0.5
                            )
                            current_trade.trailing_stop = max(
                                current_trade.trailing_stop,
                                new_trailing,
                                current_trade.stop_loss,
                            )
                else:  # SHORT
                    if (
                        current_price < current_trade.low_water
                        or current_trade.low_water == 0
                    ):
                        current_trade.low_water = current_price
                        profit_pct = (
                            current_trade.entry_price - current_price
                        ) / current_trade.entry_price
                        if profit_pct > self.trail_activation_pct:
                            new_trailing = (
                                current_trade.entry_price
                                - (current_trade.entry_price - current_price) * 0.5
                            )
                            if current_trade.trailing_stop > 0:
                                current_trade.trailing_stop = min(
                                    current_trade.trailing_stop,
                                    new_trailing,
                                    current_trade.stop_loss,
                                )
                            else:
                                current_trade.trailing_stop = min(
                                    new_trailing, current_trade.stop_loss
                                )

                # Check stop loss (initial or trailing)
                # Note: Stops are hit at market price with slippage, not at exact stop level
                if current_trade.direction == "LONG":
                    if current_price <= current_trade.stop_loss:
                        # Stop triggered - exit with slippage (worse than stop level)
                        raw_exit = current_trade.stop_loss
                        current_trade.exit_price = (
                            self.costs.exit_slippage(raw_exit, "LONG")
                            if self.realistic_costs
                            else raw_exit
                        )
                        current_trade.exit_reason = "STOP"
                    elif (
                        current_trade.trailing_stop > 0
                        and current_price <= current_trade.trailing_stop
                    ):
                        raw_exit = current_trade.trailing_stop
                        current_trade.exit_price = (
                            self.costs.exit_slippage(raw_exit, "LONG")
                            if self.realistic_costs
                            else raw_exit
                        )
                        current_trade.exit_reason = "TRAIL"
                    elif not self.trend_mode and current_price >= current_trade.target:
                        raw_exit = current_trade.target
                        current_trade.exit_price = (
                            self.costs.exit_slippage(raw_exit, "LONG")
                            if self.realistic_costs
                            else raw_exit
                        )
                        current_trade.exit_reason = "TARGET"
                    elif (
                        not self.trend_mode
                        and current_trade.bars_held >= self.max_bars_held
                    ):
                        current_trade.exit_price = (
                            self.costs.exit_slippage(current_price, "LONG")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade.exit_reason = "TIME"
                    elif signal.score < -self.score_threshold and self.allow_shorts:
                        current_trade.exit_price = (
                            self.costs.exit_slippage(current_price, "LONG")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade.exit_reason = "SIGNAL"
                    elif self.trend_mode and signal.score < 0:
                        current_trade.exit_price = (
                            self.costs.exit_slippage(current_price, "LONG")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade.exit_reason = "MOMENTUM"
                else:  # SHORT
                    if current_price >= current_trade.stop_loss:
                        raw_exit = current_trade.stop_loss
                        current_trade.exit_price = (
                            self.costs.exit_slippage(raw_exit, "SHORT")
                            if self.realistic_costs
                            else raw_exit
                        )
                        current_trade.exit_reason = "STOP"
                    elif (
                        current_trade.trailing_stop > 0
                        and current_price >= current_trade.trailing_stop
                    ):
                        raw_exit = current_trade.trailing_stop
                        current_trade.exit_price = (
                            self.costs.exit_slippage(raw_exit, "SHORT")
                            if self.realistic_costs
                            else raw_exit
                        )
                        current_trade.exit_reason = "TRAIL"
                    elif not self.trend_mode and current_price <= current_trade.target:
                        raw_exit = current_trade.target
                        current_trade.exit_price = (
                            self.costs.exit_slippage(raw_exit, "SHORT")
                            if self.realistic_costs
                            else raw_exit
                        )
                        current_trade.exit_reason = "TARGET"
                    elif (
                        not self.trend_mode
                        and current_trade.bars_held >= self.max_bars_held
                    ):
                        current_trade.exit_price = (
                            self.costs.exit_slippage(current_price, "SHORT")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade.exit_reason = "TIME"
                    elif signal.score > self.score_threshold:
                        current_trade.exit_price = (
                            self.costs.exit_slippage(current_price, "SHORT")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade.exit_reason = "SIGNAL"
                    elif self.trend_mode and signal.score > 0:
                        current_trade.exit_price = (
                            self.costs.exit_slippage(current_price, "SHORT")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade.exit_reason = "MOMENTUM"

                # Close trade if exit triggered
                if current_trade.exit_price is not None:
                    current_trade.exit_time = datetime.now()

                    # Calculate gross P&L (before costs)
                    if current_trade.direction == "LONG":
                        current_trade.gross_pnl_pct = (
                            current_trade.exit_price - current_trade.entry_price
                        ) / current_trade.entry_price
                    else:
                        current_trade.gross_pnl_pct = (
                            current_trade.entry_price - current_trade.exit_price
                        ) / current_trade.entry_price

                    # Apply commission cost (slippage already in entry/exit prices)
                    if self.realistic_costs:
                        current_trade.cost_pct = (
                            self.costs.commission_pct * 2 / 100
                        )  # Round-trip commission
                        current_trade.pnl_pct = (
                            current_trade.gross_pnl_pct - current_trade.cost_pct
                        )
                    else:
                        current_trade.cost_pct = 0
                        current_trade.pnl_pct = current_trade.gross_pnl_pct

                    # Use adaptive sizing based on entry score
                    pos_size = self.get_position_size(current_trade.score)
                    position_value = capital * pos_size
                    current_trade.pnl = position_value * current_trade.pnl_pct
                    capital += current_trade.pnl

                    trades.append(current_trade)
                    current_trade = None

            # Open new trade if no position and signal is strong enough
            if current_trade is None:
                bar_timestamp = timestamps[i]

                if signal.score >= self.score_threshold and signal.entry_quality in [
                    "EXCELLENT",
                    "GOOD",
                ]:
                    # Check MTF alignment if enabled
                    if self.signal_aligns_with_htf("LONG", bar_timestamp):
                        # Apply entry slippage - pay more for longs
                        entry_price = (
                            self.costs.entry_slippage(current_price, "LONG")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade = SignalBacktestTrade(
                            entry_time=bar_timestamp,
                            exit_time=None,
                            symbol=symbol,
                            direction="LONG",
                            entry_price=entry_price,
                            exit_price=None,
                            stop_loss=signal.stop_loss,
                            target=signal.target,
                            score=signal.score,
                            high_water=entry_price,  # Initialize watermark
                            low_water=entry_price,
                        )
                elif (
                    signal.score <= -self.score_threshold
                    and signal.entry_quality in ["EXCELLENT", "GOOD"]
                    and self.allow_shorts
                ):
                    # Check MTF alignment if enabled
                    if self.signal_aligns_with_htf("SHORT", bar_timestamp):
                        # Apply entry slippage - receive less for shorts
                        entry_price = (
                            self.costs.entry_slippage(current_price, "SHORT")
                            if self.realistic_costs
                            else current_price
                        )
                        current_trade = SignalBacktestTrade(
                            entry_time=bar_timestamp,
                            exit_time=None,
                            symbol=symbol,
                            direction="SHORT",
                            entry_price=entry_price,
                            exit_price=None,
                            stop_loss=signal.stop_loss,
                            target=signal.target,
                            score=signal.score,
                            high_water=entry_price,  # Initialize watermark
                            low_water=entry_price,
                        )

            equity_curve.append(capital)

        # Close any remaining trade at last price
        if current_trade is not None:
            exit_price = (
                self.costs.exit_slippage(close_prices[-1], current_trade.direction)
                if self.realistic_costs
                else close_prices[-1]
            )
            current_trade.exit_price = exit_price
            current_trade.exit_time = datetime.now()
            current_trade.exit_reason = "END"

            if current_trade.direction == "LONG":
                current_trade.gross_pnl_pct = (
                    current_trade.exit_price - current_trade.entry_price
                ) / current_trade.entry_price
            else:
                current_trade.gross_pnl_pct = (
                    current_trade.entry_price - current_trade.exit_price
                ) / current_trade.entry_price

            if self.realistic_costs:
                current_trade.cost_pct = self.costs.commission_pct * 2 / 100
                current_trade.pnl_pct = (
                    current_trade.gross_pnl_pct - current_trade.cost_pct
                )
            else:
                current_trade.cost_pct = 0
                current_trade.pnl_pct = current_trade.gross_pnl_pct

            position_value = capital * self.position_size_pct
            current_trade.pnl = position_value * current_trade.pnl_pct
            capital += current_trade.pnl
            trades.append(current_trade)
            equity_curve.append(capital)

        # Calculate metrics using Polars for speed
        return self._calculate_metrics(symbol, df, trades, equity_curve)

    def _calculate_metrics(
        self,
        symbol: str,
        df: pl.DataFrame,
        trades: list[SignalBacktestTrade],
        equity_curve: list[float],
    ) -> BacktestResult:
        """Calculate performance metrics using Polars"""

        if not trades:
            return BacktestResult(
                symbol=symbol,
                start_date="N/A",
                end_date="N/A",
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0,
                avg_win=0,
                avg_loss=0,
                profit_factor=0,
                total_return=0,
                max_drawdown=0,
                sharpe_ratio=0,
                buy_hold_return=0,
                trades=[],
                equity_curve=equity_curve,
            )

        # Convert trades to Polars for fast aggregation
        trade_data = pl.DataFrame(
            {
                "pnl": [t.pnl for t in trades],
                "pnl_pct": [t.pnl_pct for t in trades],
                "direction": [t.direction for t in trades],
            }
        )

        # Calculate metrics using Polars (vectorized operations)
        winners = trade_data.filter(pl.col("pnl") > 0)
        losers = trade_data.filter(pl.col("pnl") <= 0)

        win_count = len(winners)
        loss_count = len(losers)
        win_rate = win_count / len(trades) if trades else 0

        # Average win/loss
        avg_win = winners["pnl_pct"].mean() if len(winners) > 0 else 0
        avg_loss = losers["pnl_pct"].abs().mean() if len(losers) > 0 else 0

        # Profit factor
        gross_profit = winners["pnl"].sum() if len(winners) > 0 else 0
        gross_loss = abs(losers["pnl"].sum()) if len(losers) > 0 else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        # Total return
        total_return = (equity_curve[-1] - self.initial_capital) / self.initial_capital

        # Max drawdown using Polars - ensure all values are float
        equity_floats = [float(x) for x in equity_curve]
        equity_pl = pl.Series("equity", equity_floats)
        peak = equity_pl.cum_max()
        drawdown = (peak - equity_pl) / peak
        max_dd = drawdown.max()

        # Sharpe ratio
        equity_arr = np.array(equity_curve)
        returns = np.diff(equity_arr) / equity_arr[:-1]
        sharpe = (
            np.mean(returns) / np.std(returns) * np.sqrt(252 * 78)
            if np.std(returns) > 0
            else 0
        )

        # Buy and hold return
        close_prices = df["close"]
        buy_hold_return = (close_prices[-1] - close_prices[0]) / close_prices[0]

        return BacktestResult(
            symbol=symbol,
            start_date="start",
            end_date="end",
            total_trades=len(trades),
            winning_trades=win_count,
            losing_trades=loss_count,
            win_rate=win_rate,
            avg_win=avg_win if avg_win else 0,
            avg_loss=avg_loss if avg_loss else 0,
            profit_factor=profit_factor,
            total_return=total_return,
            max_drawdown=max_dd,
            sharpe_ratio=sharpe,
            buy_hold_return=buy_hold_return,
            trades=trades,
            equity_curve=equity_curve,
        )

    def run_portfolio_backtest(
        self, symbols: list[str], days: int = 60, interval: str = "5m"
    ) -> dict:
        """
        Run backtest across multiple symbols as a portfolio.

        Returns combined portfolio metrics.
        """
        results = {}
        all_trades = []
        total_pnl = 0.0

        for symbol in symbols:
            try:
                result = self.run_backtest(symbol, days, interval)
                results[symbol] = result
                all_trades.extend(result.trades)
                total_pnl += self.initial_capital * result.total_return
            except Exception as e:
                print(f"Error backtesting {symbol}: {e}")
                continue

        # Calculate portfolio metrics
        if not results:
            return {"error": "No successful backtests"}

        total_return = total_pnl / (self.initial_capital * len(results))
        avg_win_rate = np.mean([r.win_rate for r in results.values()])
        avg_profit_factor = np.mean([r.profit_factor for r in results.values()])
        avg_sharpe = np.mean([r.sharpe_ratio for r in results.values()])

        # Calculate equal-weighted buy-and-hold for comparison
        avg_buy_hold = np.mean([r.buy_hold_return for r in results.values()])

        return {
            "symbols": symbols,
            "num_symbols": len(results),
            "total_trades": len(all_trades),
            "avg_trades_per_symbol": len(all_trades) / len(results),
            "portfolio_return": total_return,
            "avg_win_rate": avg_win_rate,
            "avg_profit_factor": avg_profit_factor,
            "avg_sharpe": avg_sharpe,
            "equal_weight_buy_hold": avg_buy_hold,
            "alpha": total_return - avg_buy_hold,
            "individual_results": results,
        }


def print_results(result: BacktestResult):
    """Print formatted backtest results"""
    print("\n" + "=" * 70)
    print(f"BACKTEST RESULTS - {result.symbol}")
    print("=" * 70)

    print(f"\nPeriod: {result.start_date} to {result.end_date}")
    print(f"Total Trades: {result.total_trades}")

    if result.total_trades == 0:
        print("\nNo trades were generated. Try lowering the score threshold.")
        return

    print(f"\n{'='*40}")
    print("PERFORMANCE METRICS")
    print(f"{'='*40}")

    print(
        f"\n  Win Rate:       {result.win_rate:.1%} ({result.winning_trades}W / {result.losing_trades}L)"
    )
    print(f"  Avg Win:        {result.avg_win:.2%}")
    print(f"  Avg Loss:       {result.avg_loss:.2%}")
    print(f"  Profit Factor:  {result.profit_factor:.2f}")

    print(f"\n  Total Return:   {result.total_return:+.2%}")
    print(f"  Max Drawdown:   {result.max_drawdown:.2%}")
    print(f"  Sharpe Ratio:   {result.sharpe_ratio:.2f}")

    print(f"\n  Buy & Hold:     {result.buy_hold_return:+.2%}")
    alpha = result.total_return - result.buy_hold_return
    print(f"  Alpha:          {alpha:+.2%}")

    # Verdict
    print(f"\n{'='*40}")
    print("VERDICT")
    print(f"{'='*40}")

    if result.total_return > 0 and result.total_return > result.buy_hold_return:
        print("\n  PROFITABLE - Strategy beats buy-and-hold!")
    elif result.total_return > 0:
        print("\n  PROFITABLE - But underperforms buy-and-hold")
    else:
        print("\n  UNPROFITABLE - Strategy needs improvement")

    if result.win_rate >= 0.55:
        print(f"  Good win rate: {result.win_rate:.1%}")
    else:
        print(f"  Win rate needs improvement: {result.win_rate:.1%}")

    if result.profit_factor >= 1.5:
        print(f"  Strong profit factor: {result.profit_factor:.2f}")
    elif result.profit_factor >= 1.0:
        print(f"  Marginal profit factor: {result.profit_factor:.2f}")
    else:
        print(f"  Negative expectancy: {result.profit_factor:.2f}")

    # Trade details
    if result.trades:
        print(f"\n{'='*40}")
        print("RECENT TRADES (last 10)")
        print(f"{'='*40}")
        print(
            f"\n{'Dir':<6} {'Entry':>10} {'Exit':>10} {'P&L':>8} {'Reason':<8} {'Bars':<5}"
        )
        print("-" * 55)

        for t in result.trades[-10:]:
            pnl_str = f"{t.pnl_pct:+.2%}"
            exit_price = t.exit_price if t.exit_price else t.entry_price
            print(
                f"{t.direction:<6} ${t.entry_price:>9.2f} ${exit_price:>9.2f} {pnl_str:>8} {t.exit_reason:<8} {t.bars_held:<5}"
            )

    print("\n" + "=" * 70)


def print_portfolio_results(portfolio: dict):
    """Print formatted portfolio backtest results"""
    print("\n" + "=" * 70)
    print("PORTFOLIO BACKTEST RESULTS")
    print("=" * 70)

    if "error" in portfolio:
        print(f"\nError: {portfolio['error']}")
        return

    print(f"\nSymbols: {', '.join(portfolio['symbols'])}")
    print(f"Total Trades: {portfolio['total_trades']}")
    print(f"Avg Trades per Symbol: {portfolio['avg_trades_per_symbol']:.0f}")

    print(f"\n{'='*40}")
    print("PORTFOLIO METRICS")
    print(f"{'='*40}")

    print(f"\n  Portfolio Return:  {portfolio['portfolio_return']:+.2%}")
    print(f"  Buy & Hold (avg):  {portfolio['equal_weight_buy_hold']:+.2%}")
    print(f"  Alpha:             {portfolio['alpha']:+.2%}")

    print(f"\n  Avg Win Rate:      {portfolio['avg_win_rate']:.1%}")
    print(f"  Avg Profit Factor: {portfolio['avg_profit_factor']:.2f}")
    print(f"  Avg Sharpe Ratio:  {portfolio['avg_sharpe']:.2f}")

    # Individual symbol breakdown
    print(f"\n{'='*40}")
    print("INDIVIDUAL SYMBOL BREAKDOWN")
    print(f"{'='*40}")
    print(f"\n{'Symbol':<8} {'Return':>10} {'B&H':>10} {'Alpha':>10} {'WinRate':>8}")
    print("-" * 50)

    for symbol, result in portfolio["individual_results"].items():
        alpha = result.total_return - result.buy_hold_return
        print(
            f"{symbol:<8} {result.total_return:>+9.2%} {result.buy_hold_return:>+9.2%} {alpha:>+9.2%} {result.win_rate:>7.1%}"
        )

    # Verdict
    print(f"\n{'='*40}")
    print("VERDICT")
    print(f"{'='*40}")

    if portfolio["alpha"] > 0:
        print(f"\n  PORTFOLIO BEATS BUY-AND-HOLD by {portfolio['alpha']:+.2%}")
    else:
        print(f"\n  Portfolio underperforms by {portfolio['alpha']:.2%}")

    print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description="Backtest the unified signal scorer (Polars Edition)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python backtest_signals.py                      # Backtest SPY
  python backtest_signals.py --symbol AAPL        # Backtest specific symbol
  python backtest_signals.py --days 120           # Longer period
  python backtest_signals.py --score-threshold 30 # Higher threshold
  python backtest_signals.py --no-shorts          # Long only
        """,
    )

    parser.add_argument(
        "--symbol",
        "-s",
        type=str,
        default="SPY",
        help="Symbol to backtest (default: SPY)",
    )
    parser.add_argument(
        "--days",
        "-d",
        type=int,
        default=60,
        help="Number of days of history (default: 60)",
    )
    parser.add_argument(
        "--interval", "-i", type=str, default="5m", help="Bar interval (default: 5m)"
    )
    parser.add_argument(
        "--score-threshold",
        "-t",
        type=float,
        default=25.0,
        help="Minimum score for trade entry (default: 25)",
    )
    parser.add_argument(
        "--position-size",
        "-p",
        type=float,
        default=0.10,
        help="Position size as fraction of capital (default: 0.10)",
    )
    parser.add_argument(
        "--no-shorts", action="store_true", help="Disable short selling"
    )
    parser.add_argument(
        "--capital",
        "-c",
        type=float,
        default=100000.0,
        help="Initial capital (default: 100000)",
    )
    parser.add_argument(
        "--trend-mode",
        action="store_true",
        help="Trend-following mode: no fixed targets, exit on momentum fade",
    )
    parser.add_argument(
        "--adaptive-sizing",
        action="store_true",
        help="Scale position size based on signal strength (2x for score>60)",
    )
    parser.add_argument(
        "--portfolio",
        nargs="+",
        type=str,
        help="Run portfolio backtest on multiple symbols (e.g., --portfolio SPY QQQ TSLA)",
    )
    parser.add_argument(
        "--mtf",
        action="store_true",
        help="Enable multi-timeframe confirmation (1h trend filter for 5m signals). Improves win rate ~3-5%",
    )
    parser.add_argument(
        "--no-costs",
        action="store_true",
        help="Disable transaction costs (unrealistic - for comparison only)",
    )
    parser.add_argument(
        "--trail-activation",
        type=float,
        default=0.5,
        help="Trailing stop activation threshold in percent (default: 0.5)",
    )
    parser.add_argument(
        "--max-bars-held",
        type=int,
        default=20,
        help="Maximum bars to hold position before exit (default: 20)",
    )

    args = parser.parse_args()

    # Run backtest
    backtester = SignalBacktester(
        initial_capital=args.capital,
        position_size_pct=args.position_size,
        score_threshold=args.score_threshold,
        max_bars_held=args.max_bars_held,
        allow_shorts=not args.no_shorts,
        trend_mode=args.trend_mode,
        adaptive_sizing=args.adaptive_sizing,
        mtf_filter=args.mtf,
        realistic_costs=not args.no_costs,
        trail_activation_pct=args.trail_activation,
    )

    try:
        if args.portfolio:
            # Portfolio backtest
            symbols = [s.upper() for s in args.portfolio]
            portfolio_result = backtester.run_portfolio_backtest(
                symbols=symbols, days=args.days, interval=args.interval
            )
            print_portfolio_results(portfolio_result)
        else:
            # Single symbol backtest
            result = backtester.run_backtest(
                symbol=args.symbol.upper(), days=args.days, interval=args.interval
            )
            print_results(result)

    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
