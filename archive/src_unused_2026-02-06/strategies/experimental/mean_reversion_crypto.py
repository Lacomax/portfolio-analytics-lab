"""
Mean Reversion Strategy for Crypto Markets
===========================================
Designed for 24/7 crypto trading where price tends to revert to mean.

Key differences from trend-following:
- Buys oversold conditions (low RSI, below lower BB)
- Sells overbought conditions (high RSI, above upper BB)
- Works in ranging/choppy markets
- Tighter stops, smaller targets
"""

from dataclasses import dataclass
from enum import Enum

import pandas as pd


class SignalType(Enum):
    STRONG_LONG = "STRONG_LONG"
    LONG = "LONG"
    NEUTRAL = "NEUTRAL"
    SHORT = "SHORT"
    STRONG_SHORT = "STRONG_SHORT"


@dataclass
class MeanReversionSignal:
    score: float  # -100 to +100
    signal_type: SignalType
    entry_price: float
    stop_loss: float
    target: float
    confidence: float
    rsi: float
    bb_position: float  # 0-1, where price is in BB range
    distance_from_ma: float  # % distance from 20 MA


class MeanReversionStrategy:
    """
    Mean reversion strategy optimized for crypto.

    Entry conditions for LONG:
    - RSI < 30 (oversold)
    - Price below lower Bollinger Band or near it
    - Volume spike (capitulation)

    Entry conditions for SHORT:
    - RSI > 70 (overbought)
    - Price above upper Bollinger Band
    - Volume spike (euphoria)
    """

    def __init__(
        self,
        rsi_period: int = 14,
        rsi_oversold: float = 30,
        rsi_overbought: float = 70,
        bb_period: int = 20,
        bb_std: float = 2.0,
        atr_period: int = 14,
        stop_atr_mult: float = 1.5,  # Tighter stops for mean reversion
        target_atr_mult: float = 2.0,  # Smaller targets
    ):
        self.rsi_period = rsi_period
        self.rsi_oversold = rsi_oversold
        self.rsi_overbought = rsi_overbought
        self.bb_period = bb_period
        self.bb_std = bb_std
        self.atr_period = atr_period
        self.stop_atr_mult = stop_atr_mult
        self.target_atr_mult = target_atr_mult

    def calculate_rsi(self, prices: pd.Series) -> pd.Series:
        """Calculate RSI."""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.rsi_period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def calculate_bollinger(
        self, prices: pd.Series
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate Bollinger Bands."""
        ma = prices.rolling(window=self.bb_period).mean()
        std = prices.rolling(window=self.bb_period).std()
        upper = ma + (std * self.bb_std)
        lower = ma - (std * self.bb_std)
        return ma, upper, lower

    def calculate_atr(
        self, high: pd.Series, low: pd.Series, close: pd.Series
    ) -> pd.Series:
        """Calculate ATR."""
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=self.atr_period).mean()

    def generate_signal(self, df: pd.DataFrame) -> MeanReversionSignal | None:
        """
        Generate mean reversion signal from OHLCV data.

        Args:
            df: DataFrame with columns: open, high, low, close, volume

        Returns:
            MeanReversionSignal or None
        """
        if len(df) < max(self.rsi_period, self.bb_period, self.atr_period) + 5:
            return None

        close = df["close"]
        high = df["high"]
        low = df["low"]
        volume = df["volume"]

        # Calculate indicators
        rsi = self.calculate_rsi(close)
        ma, bb_upper, bb_lower = self.calculate_bollinger(close)
        atr = self.calculate_atr(high, low, close)

        # Current values
        current_price = close.iloc[-1]
        current_rsi = rsi.iloc[-1]
        current_atr = atr.iloc[-1]
        current_ma = ma.iloc[-1]
        current_bb_upper = bb_upper.iloc[-1]
        current_bb_lower = bb_lower.iloc[-1]

        # Volume analysis - looking for spikes
        vol_ma = volume.rolling(20).mean().iloc[-1]
        current_vol = volume.iloc[-1]
        vol_ratio = current_vol / vol_ma if vol_ma > 0 else 1

        # BB position (0 = at lower band, 1 = at upper band)
        bb_range = current_bb_upper - current_bb_lower
        bb_position = (
            (current_price - current_bb_lower) / bb_range if bb_range > 0 else 0.5
        )

        # Distance from MA
        distance_from_ma = ((current_price - current_ma) / current_ma) * 100

        # Calculate score
        score = self._calculate_score(
            rsi=current_rsi,
            bb_position=bb_position,
            distance_from_ma=distance_from_ma,
            vol_ratio=vol_ratio,
        )

        # Determine signal type
        if score >= 60:
            signal_type = SignalType.STRONG_LONG
        elif score >= 30:
            signal_type = SignalType.LONG
        elif score <= -60:
            signal_type = SignalType.STRONG_SHORT
        elif score <= -30:
            signal_type = SignalType.SHORT
        else:
            signal_type = SignalType.NEUTRAL

        # Calculate stops and targets
        if score > 0:  # Long
            stop_loss = current_price - (current_atr * self.stop_atr_mult)
            target = current_price + (current_atr * self.target_atr_mult)
        else:  # Short or neutral
            stop_loss = current_price + (current_atr * self.stop_atr_mult)
            target = current_price - (current_atr * self.target_atr_mult)

        confidence = min(abs(score) / 100, 1.0)

        return MeanReversionSignal(
            score=score,
            signal_type=signal_type,
            entry_price=current_price,
            stop_loss=stop_loss,
            target=target,
            confidence=confidence,
            rsi=current_rsi,
            bb_position=bb_position,
            distance_from_ma=distance_from_ma,
        )

    def _calculate_score(
        self, rsi: float, bb_position: float, distance_from_ma: float, vol_ratio: float
    ) -> float:
        """
        Calculate mean reversion score (-100 to +100).

        Positive = oversold (buy signal)
        Negative = overbought (sell signal)
        """
        score = 0

        # RSI component (40% weight) - INVERTED from trend following
        # Low RSI = bullish for mean reversion
        if rsi < 20:
            score += 40  # Extremely oversold - strong buy
        elif rsi < 30:
            score += 30  # Oversold - buy
        elif rsi < 40:
            score += 15  # Mildly oversold
        elif rsi > 80:
            score -= 40  # Extremely overbought - strong sell
        elif rsi > 70:
            score -= 30  # Overbought - sell
        elif rsi > 60:
            score -= 15  # Mildly overbought

        # Bollinger Band position (35% weight) - INVERTED
        # Low BB position = bullish for mean reversion
        if bb_position < 0:
            score += 35  # Below lower band - strong buy
        elif bb_position < 0.2:
            score += 25  # Near lower band - buy
        elif bb_position < 0.35:
            score += 10
        elif bb_position > 1:
            score -= 35  # Above upper band - strong sell
        elif bb_position > 0.8:
            score -= 25  # Near upper band - sell
        elif bb_position > 0.65:
            score -= 10

        # Distance from MA (15% weight) - INVERTED
        # Far below MA = bullish for mean reversion
        if distance_from_ma < -3:
            score += 15
        elif distance_from_ma < -1.5:
            score += 8
        elif distance_from_ma > 3:
            score -= 15
        elif distance_from_ma > 1.5:
            score -= 8

        # Volume confirmation (10% weight)
        # High volume on extremes = better signal
        if vol_ratio > 2.0:
            score = score * 1.1  # 10% boost for volume spike
        elif vol_ratio > 1.5:
            score = score * 1.05

        return max(-100, min(100, score))


def backtest_mean_reversion(
    df: pd.DataFrame,
    strategy: MeanReversionStrategy = None,
    initial_capital: float = 100000,
    position_pct: float = 0.1,
    min_score: float = 30,
    transaction_cost_pct: float = 0.12,
) -> dict:
    """
    Backtest mean reversion strategy on historical data.

    Returns dict with performance metrics.
    """
    if strategy is None:
        strategy = MeanReversionStrategy()

    capital = initial_capital
    position = None  # {'type': 'long'/'short', 'entry': price, 'stop': price, 'target': price, 'shares': n}
    trades = []

    for i in range(50, len(df)):
        current_data = df.iloc[: i + 1]
        current_price = df["close"].iloc[i]

        # Check existing position
        if position is not None:
            pnl_pct = 0
            exit_reason = None

            if position["type"] == "long":
                if current_price <= position["stop"]:
                    exit_reason = "STOP"
                    pnl_pct = (
                        (current_price - position["entry"]) / position["entry"]
                    ) * 100
                elif current_price >= position["target"]:
                    exit_reason = "TARGET"
                    pnl_pct = (
                        (current_price - position["entry"]) / position["entry"]
                    ) * 100
            else:  # short
                if current_price >= position["stop"]:
                    exit_reason = "STOP"
                    pnl_pct = (
                        (position["entry"] - current_price) / position["entry"]
                    ) * 100
                elif current_price <= position["target"]:
                    exit_reason = "TARGET"
                    pnl_pct = (
                        (position["entry"] - current_price) / position["entry"]
                    ) * 100

            if exit_reason:
                # Apply transaction costs
                pnl_pct -= transaction_cost_pct
                pnl_dollar = position["value"] * (pnl_pct / 100)
                capital += position["value"] + pnl_dollar

                trades.append(
                    {
                        "type": position["type"],
                        "entry": position["entry"],
                        "exit": current_price,
                        "pnl_pct": pnl_pct,
                        "pnl_dollar": pnl_dollar,
                        "reason": exit_reason,
                    }
                )
                position = None

        # Generate new signal if no position
        if position is None:
            signal = strategy.generate_signal(current_data)

            if signal and abs(signal.score) >= min_score:
                position_value = capital * position_pct

                if signal.score > 0:  # Long
                    position = {
                        "type": "long",
                        "entry": current_price,
                        "stop": signal.stop_loss,
                        "target": signal.target,
                        "value": position_value,
                    }
                else:  # Short
                    position = {
                        "type": "short",
                        "entry": current_price,
                        "stop": signal.stop_loss,
                        "target": signal.target,
                        "value": position_value,
                    }

    # Calculate metrics
    if not trades:
        return {"total_trades": 0, "win_rate": 0, "profit_factor": 0, "total_return": 0}

    wins = [t for t in trades if t["pnl_pct"] > 0]
    losses = [t for t in trades if t["pnl_pct"] <= 0]

    win_rate = len(wins) / len(trades) * 100 if trades else 0

    total_profit = sum(t["pnl_dollar"] for t in wins)
    total_loss = abs(sum(t["pnl_dollar"] for t in losses))
    profit_factor = total_profit / total_loss if total_loss > 0 else 0

    total_return = ((capital - initial_capital) / initial_capital) * 100

    return {
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_return": total_return,
        "final_capital": capital,
        "trades": trades,
    }


if __name__ == "__main__":
    # Quick test
    import yfinance as yf

    print("Testing Mean Reversion Strategy on BTC-USD...")

    ticker = yf.Ticker("BTC-USD")
    df = ticker.history(period="60d", interval="5m")
    df.columns = [c.lower() for c in df.columns]

    strategy = MeanReversionStrategy()
    results = backtest_mean_reversion(df, strategy, min_score=30)

    print("\nResults:")
    print(f"  Total Trades: {results['total_trades']}")
    print(f"  Win Rate: {results['win_rate']:.1f}%")
    print(f"  Profit Factor: {results['profit_factor']:.2f}")
    print(f"  Total Return: {results['total_return']:.2f}%")
