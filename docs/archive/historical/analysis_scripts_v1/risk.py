#!/usr/bin/env python3
"""
Unified Risk Analysis Command
==============================
All risk analysis in one command.

Usage:
    python analysis/risk.py AAPL 150 145 160        # Calculate trade risk (default)
    python analysis/risk.py portfolio               # Portfolio risk summary
    python analysis/risk.py simulate                # Monte Carlo simulation
    python analysis/risk.py sizing                  # Find optimal position size
    python analysis/risk.py AAPL --auto             # Auto from signal
    python analysis/risk.py --max-loss 500 150 145  # Size for max $500 loss
"""

import argparse
import json
import random
import sqlite3
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import yfinance as yf

    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class TradeRisk:
    """Risk analysis for a single trade."""

    symbol: str
    direction: str
    entry_price: float
    stop_price: float
    target_price: float
    risk_per_share: float
    reward_per_share: float
    risk_reward_ratio: float
    shares: int
    position_value: float
    dollar_risk: float
    dollar_reward: float
    portfolio_risk_pct: float
    portfolio_exposure_pct: float
    breakeven_winrate: float


@dataclass
class PortfolioRisk:
    """Risk analysis for entire portfolio."""

    total_equity: float
    total_exposure: float
    exposure_pct: float
    cash: float
    total_risk_at_stops: float
    risk_pct_at_stops: float
    max_daily_loss: float
    positions: List[Dict]
    is_overexposed: bool
    is_concentrated: bool
    warning_messages: List[str]


@dataclass
class SimulationResult:
    """Result of a single Monte Carlo simulation run."""

    final_equity: float
    max_drawdown: float
    max_runup: float
    hit_target: bool
    hit_ruin: bool
    peak_equity: float
    lowest_equity: float
    num_trades: int


@dataclass
class MonteCarloAnalysis:
    """Complete Monte Carlo analysis results."""

    num_simulations: int
    trades_per_sim: int
    starting_capital: float
    target_pct: float
    ruin_pct: float
    historical_trades: int
    historical_win_rate: float
    historical_avg_win: float
    historical_avg_loss: float
    historical_expectancy: float
    prob_profit: float
    prob_target: float
    prob_ruin: float
    median_return: float
    mean_return: float
    std_return: float
    percentile_5: float
    percentile_25: float
    percentile_75: float
    percentile_95: float
    worst_case: float
    best_case: float
    avg_max_drawdown: float
    worst_drawdown: float
    max_consecutive_losses: int
    recommendations: List[str]


# =============================================================================
# SHARED UTILITIES
# =============================================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"
PAPER_DB = DATA_DIR / "paper_trading.db"
SIGNALS_DB = DATA_DIR / "signals.db"

# Risk parameters
MAX_PORTFOLIO_RISK_PCT = 2.0
MAX_POSITION_PCT = 20.0
MAX_TOTAL_EXPOSURE_PCT = 80.0
MAX_DAILY_LOSS_PCT = 5.0


def get_portfolio_value() -> float:
    """Load portfolio value from paper trading database."""
    if not PAPER_DB.exists():
        return 10000.0

    try:
        with sqlite3.connect(PAPER_DB) as conn:
            row = conn.execute(
                "SELECT equity FROM portfolio_state WHERE id = 1"
            ).fetchone()
            if row:
                return row[0]
    except Exception:
        pass

    return 10000.0


def get_current_price(symbol: str) -> Optional[float]:
    """Get current price for symbol."""
    if not YFINANCE_AVAILABLE:
        return None

    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period="1d")
        if not data.empty:
            return data["Close"].iloc[-1]
    except Exception:
        pass

    return None


def get_historical_trades() -> List[Dict]:
    """Get historical trade data from paper trading."""
    trades = []

    if not PAPER_DB.exists():
        return trades

    try:
        with sqlite3.connect(PAPER_DB) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM positions
                WHERE status != 'open'
                ORDER BY exit_time
            """).fetchall()
            trades = [dict(row) for row in rows]
    except Exception:
        pass

    return trades


def calculate_trade_returns(trades: List[Dict]) -> List[float]:
    """Calculate percentage returns for each trade."""
    returns = []

    for trade in trades:
        entry = trade.get("entry_price", 0) or 0
        exit_price = trade.get("exit_price", 0)
        direction = trade.get("direction", "long")

        if not exit_price:
            pnl = trade.get("pnl", 0) or 0
            shares = trade.get("shares", 1) or 1
            if entry > 0:
                # For shorts, profit means price went DOWN, so exit = entry - (pnl/shares)
                # For longs, profit means price went UP, so exit = entry + (pnl/shares)
                if direction == "short":
                    exit_price = entry - (pnl / shares)
                else:
                    exit_price = entry + (pnl / shares)
            else:
                continue

        if entry > 0:
            if direction == "long":
                ret = (exit_price - entry) / entry * 100
            else:
                ret = (entry - exit_price) / entry * 100
            returns.append(ret)

    return returns


# =============================================================================
# TRADE RISK CALCULATOR
# =============================================================================


def calculate_trade_risk(
    symbol: str,
    entry_price: float,
    stop_price: float,
    target_price: float,
    direction: str = "long",
    risk_pct: float = None,
    portfolio_value: float = None,
) -> TradeRisk:
    """Calculate complete risk analysis for a trade."""

    if portfolio_value is None:
        portfolio_value = get_portfolio_value()

    if risk_pct is None:
        risk_pct = MAX_PORTFOLIO_RISK_PCT

    # Calculate risk per share
    if direction == "long":
        risk_per_share = entry_price - stop_price
        reward_per_share = target_price - entry_price
    else:
        risk_per_share = stop_price - entry_price
        reward_per_share = entry_price - target_price

    if risk_per_share <= 0:
        raise ValueError("Stop price must create positive risk")
    if reward_per_share <= 0:
        raise ValueError("Target price must create positive reward")

    risk_reward_ratio = reward_per_share / risk_per_share

    # Position sizing based on risk
    max_dollar_risk = portfolio_value * (risk_pct / 100)
    shares = int(max_dollar_risk / risk_per_share)

    # Ensure position doesn't exceed max position size
    max_position_value = portfolio_value * (MAX_POSITION_PCT / 100)
    max_shares_by_position = int(max_position_value / entry_price)
    shares = min(shares, max_shares_by_position)
    shares = max(1, shares)

    position_value = shares * entry_price
    dollar_risk = shares * risk_per_share
    dollar_reward = shares * reward_per_share

    portfolio_risk_pct = (dollar_risk / portfolio_value) * 100
    portfolio_exposure_pct = (position_value / portfolio_value) * 100
    breakeven_winrate = (1 / (1 + risk_reward_ratio)) * 100

    return TradeRisk(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        stop_price=stop_price,
        target_price=target_price,
        risk_per_share=risk_per_share,
        reward_per_share=reward_per_share,
        risk_reward_ratio=risk_reward_ratio,
        shares=shares,
        position_value=position_value,
        dollar_risk=dollar_risk,
        dollar_reward=dollar_reward,
        portfolio_risk_pct=portfolio_risk_pct,
        portfolio_exposure_pct=portfolio_exposure_pct,
        breakeven_winrate=breakeven_winrate,
    )


def calculate_shares_for_max_loss(
    entry_price: float, stop_price: float, max_loss: float, direction: str = "long"
) -> Tuple[int, float]:
    """Calculate shares to buy for a specific max loss."""
    if direction == "long":
        risk_per_share = entry_price - stop_price
    else:
        risk_per_share = stop_price - entry_price

    if risk_per_share <= 0:
        return 0, 0

    shares = int(max_loss / risk_per_share)
    position_value = shares * entry_price

    return shares, position_value


def get_auto_trade_params(symbol: str) -> Optional[Dict]:
    """Get trade parameters from recent signal."""
    if not SIGNALS_DB.exists():
        return None

    try:
        with sqlite3.connect(SIGNALS_DB) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT * FROM signals
                WHERE symbol = ?
                ORDER BY timestamp DESC
                LIMIT 1
            """,
                (symbol,),
            ).fetchone()

            if row:
                return dict(row)
    except Exception:
        pass

    return None


def show_trade_risk(
    risk: TradeRisk, portfolio_value: float, as_json: bool = False
) -> Dict:
    """Display trade risk analysis."""
    result = {
        "symbol": risk.symbol,
        "direction": risk.direction,
        "entry": risk.entry_price,
        "stop": risk.stop_price,
        "target": risk.target_price,
        "risk_per_share": risk.risk_per_share,
        "reward_per_share": risk.reward_per_share,
        "risk_reward": risk.risk_reward_ratio,
        "shares": risk.shares,
        "position_value": risk.position_value,
        "dollar_risk": risk.dollar_risk,
        "dollar_reward": risk.dollar_reward,
        "portfolio_risk_pct": risk.portfolio_risk_pct,
        "portfolio_exposure_pct": risk.portfolio_exposure_pct,
        "breakeven_winrate": risk.breakeven_winrate,
    }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 60)
    print(f"TRADE RISK: {risk.symbol}")
    print("=" * 60)

    print(f"\n  Direction:     {risk.direction.upper()}")
    print(f"  Entry Price:   ${risk.entry_price:.2f}")
    print(f"  Stop Loss:     ${risk.stop_price:.2f}")
    print(f"  Target:        ${risk.target_price:.2f}")

    print("\nRISK/REWARD:")
    print("-" * 60)
    print(f"  Risk per Share:   ${risk.risk_per_share:.2f}")
    print(f"  Reward per Share: ${risk.reward_per_share:.2f}")
    print(f"  R:R Ratio:        1:{risk.risk_reward_ratio:.2f}")

    print("\nPOSITION SIZING:")
    print("-" * 60)
    print(f"  Shares:         {risk.shares}")
    print(f"  Position Value: ${risk.position_value:,.2f}")
    print(f"  Dollar Risk:    ${risk.dollar_risk:.2f}")
    print(f"  Dollar Reward:  ${risk.dollar_reward:.2f}")

    print("\nPORTFOLIO IMPACT:")
    print("-" * 60)
    print(f"  Portfolio:      ${portfolio_value:,.2f}")
    print(f"  Risk %:         {risk.portfolio_risk_pct:.2f}%")
    print(f"  Exposure %:     {risk.portfolio_exposure_pct:.1f}%")
    print(f"  Breakeven WR:   {risk.breakeven_winrate:.1f}%")

    print("\nASSESSMENT:")
    print("-" * 60)

    if risk.risk_reward_ratio >= 2:
        print("  [OK] Excellent R:R (2:1+)")
    elif risk.risk_reward_ratio >= 1.5:
        print("  [OK] Good R:R (1.5:1+)")
    else:
        print("  [!!] Marginal R:R (aim for 1.5:1+)")

    if risk.portfolio_risk_pct <= 2:
        print("  [OK] Conservative size")
    else:
        print("  [!!] Consider smaller size")

    print("=" * 60)
    return result


# =============================================================================
# PORTFOLIO RISK
# =============================================================================


def analyze_portfolio_risk(portfolio_value: float = None) -> PortfolioRisk:
    """Analyze risk of current portfolio."""
    if portfolio_value is None:
        portfolio_value = get_portfolio_value()

    positions = []
    total_exposure = 0
    total_risk_at_stops = 0
    warnings = []
    cash = portfolio_value

    if PAPER_DB.exists():
        try:
            with sqlite3.connect(PAPER_DB) as conn:
                conn.row_factory = sqlite3.Row

                state = conn.execute(
                    "SELECT * FROM portfolio_state WHERE id = 1"
                ).fetchone()

                if state:
                    portfolio_value = state["equity"]
                    cash = state["cash"]

                rows = conn.execute(
                    "SELECT * FROM positions WHERE status = 'open'"
                ).fetchall()

                for row in rows:
                    pos = dict(row)
                    symbol = pos["symbol"]
                    shares = pos.get("shares", 0) or 0
                    entry = pos.get("entry_price", 0) or 0
                    stop = pos.get("stop_loss", 0) or 0
                    direction = pos.get("direction", "long")

                    current = get_current_price(symbol) or entry
                    position_value = shares * current
                    total_exposure += position_value

                    if direction == "long" and stop > 0:
                        risk = (current - stop) * shares
                    elif direction == "short" and stop > 0:
                        risk = (stop - current) * shares
                    else:
                        risk = position_value * 0.08

                    total_risk_at_stops += risk

                    positions.append(
                        {
                            "symbol": symbol,
                            "direction": direction,
                            "shares": shares,
                            "entry": entry,
                            "current": current,
                            "value": position_value,
                            "risk_to_stop": risk,
                            "pnl": (current - entry) * shares
                            if direction == "long"
                            else (entry - current) * shares,
                        }
                    )
        except Exception as e:
            warnings.append(f"Error reading portfolio: {e}")

    exposure_pct = (
        (total_exposure / portfolio_value * 100) if portfolio_value > 0 else 0
    )
    risk_pct_at_stops = (
        (total_risk_at_stops / portfolio_value * 100) if portfolio_value > 0 else 0
    )
    max_daily_loss = portfolio_value * (MAX_DAILY_LOSS_PCT / 100)

    is_overexposed = exposure_pct > MAX_TOTAL_EXPOSURE_PCT
    is_concentrated = False

    for pos in positions:
        pos_pct = (pos["value"] / portfolio_value * 100) if portfolio_value > 0 else 0
        if pos_pct > MAX_POSITION_PCT:
            is_concentrated = True
            warnings.append(
                f"{pos['symbol']} is {pos_pct:.1f}% (max {MAX_POSITION_PCT}%)"
            )

    if is_overexposed:
        warnings.append(
            f"Exposure {exposure_pct:.1f}% > {MAX_TOTAL_EXPOSURE_PCT}% limit"
        )

    if risk_pct_at_stops > MAX_DAILY_LOSS_PCT:
        warnings.append(
            f"Risk at stops {risk_pct_at_stops:.1f}% > {MAX_DAILY_LOSS_PCT}% limit"
        )

    return PortfolioRisk(
        total_equity=portfolio_value,
        total_exposure=total_exposure,
        exposure_pct=exposure_pct,
        cash=cash,
        total_risk_at_stops=total_risk_at_stops,
        risk_pct_at_stops=risk_pct_at_stops,
        max_daily_loss=max_daily_loss,
        positions=positions,
        is_overexposed=is_overexposed,
        is_concentrated=is_concentrated,
        warning_messages=warnings,
    )


def show_portfolio_risk(risk: PortfolioRisk, as_json: bool = False) -> Dict:
    """Display portfolio risk analysis."""
    result = {
        "equity": risk.total_equity,
        "exposure": risk.total_exposure,
        "exposure_pct": risk.exposure_pct,
        "cash": risk.cash,
        "risk_at_stops": risk.total_risk_at_stops,
        "risk_pct": risk.risk_pct_at_stops,
        "positions": risk.positions,
        "warnings": risk.warning_messages,
    }

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print("PORTFOLIO RISK")
    print("=" * 60)

    print(f"\n  Equity:     ${risk.total_equity:,.2f}")
    print(f"  Cash:       ${risk.cash:,.2f}")
    print(f"  Exposure:   ${risk.total_exposure:,.2f} ({risk.exposure_pct:.1f}%)")

    print("\nRISK METRICS:")
    print("-" * 60)
    print(
        f"  Risk at Stops:   ${risk.total_risk_at_stops:,.2f} ({risk.risk_pct_at_stops:.1f}%)"
    )
    print(f"  Max Daily Loss:  ${risk.max_daily_loss:,.2f} ({MAX_DAILY_LOSS_PCT}%)")

    if risk.positions:
        print(f"\nPOSITIONS ({len(risk.positions)}):")
        print("-" * 60)
        for pos in risk.positions:
            pnl = pos["pnl"]
            print(
                f"  {pos['symbol']:<8} {pos['direction']:>5} ${pos['value']:>9,.2f} risk ${pos['risk_to_stop']:>7,.2f} P&L ${pnl:>+8,.2f}"
            )
    else:
        print("\n  No open positions")

    if risk.warning_messages:
        print("\nWARNINGS:")
        print("-" * 60)
        for w in risk.warning_messages:
            print(f"  [!] {w}")
    else:
        print("\n  [OK] Portfolio risk within limits")

    print("=" * 60)
    return result


# =============================================================================
# MONTE CARLO SIMULATION
# =============================================================================


def run_single_simulation(
    returns: List[float],
    num_trades: int,
    starting_capital: float,
    target_pct: float,
    ruin_pct: float,
) -> SimulationResult:
    """Run a single simulation with randomized trade order."""
    equity = starting_capital
    peak_equity = starting_capital
    lowest_equity = starting_capital
    max_drawdown = 0
    max_runup = 0

    target_equity = starting_capital * (1 + target_pct / 100)
    ruin_equity = starting_capital * (1 - ruin_pct / 100)

    hit_target = False
    hit_ruin = False

    for _ in range(num_trades):
        ret = random.choice(returns)
        equity = equity * (1 + ret / 100)

        if equity > peak_equity:
            peak_equity = equity
        if equity < lowest_equity:
            lowest_equity = equity

        drawdown = (peak_equity - equity) / peak_equity * 100
        if drawdown > max_drawdown:
            max_drawdown = drawdown

        runup = (
            (equity - lowest_equity) / lowest_equity * 100 if lowest_equity > 0 else 0
        )
        if runup > max_runup:
            max_runup = runup

        if equity >= target_equity:
            hit_target = True
        if equity <= ruin_equity:
            hit_ruin = True
            break

    return SimulationResult(
        final_equity=equity,
        max_drawdown=max_drawdown,
        max_runup=max_runup,
        hit_target=hit_target,
        hit_ruin=hit_ruin,
        peak_equity=peak_equity,
        lowest_equity=lowest_equity,
        num_trades=num_trades,
    )


def run_monte_carlo(
    num_simulations: int = 5000,
    trades_per_sim: int = 100,
    starting_capital: float = 10000,
    target_pct: float = 50.0,
    ruin_pct: float = 20.0,
    as_json: bool = False,
) -> Optional[MonteCarloAnalysis]:
    """Run full Monte Carlo simulation."""

    trades = get_historical_trades()

    if len(trades) < 10:
        print(f"Need at least 10 trades (have {len(trades)})")
        print("Run paper trading first: python paper_trader.py --auto")
        return None

    returns = calculate_trade_returns(trades)

    if len(returns) < 10:
        print("Not enough valid trade data")
        return None

    # Historical statistics
    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r <= 0]

    win_rate = len(wins) / len(returns) * 100 if returns else 0
    avg_win = statistics.mean(wins) if wins else 0
    avg_loss = abs(statistics.mean(losses)) if losses else 0
    expectancy = (win_rate / 100 * avg_win) - ((100 - win_rate) / 100 * avg_loss)

    print(f"\nRunning {num_simulations:,} simulations...")
    print(f"Based on {len(returns)} trades, projecting {trades_per_sim} each\n")

    results: List[SimulationResult] = []

    for i in range(num_simulations):
        if (i + 1) % 1000 == 0:
            print(f"  Progress: {i + 1:,}/{num_simulations:,}")

        result = run_single_simulation(
            returns, trades_per_sim, starting_capital, target_pct, ruin_pct
        )
        results.append(result)

    # Analyze
    final_equities = [r.final_equity for r in results]
    final_returns = [
        (e - starting_capital) / starting_capital * 100 for e in final_equities
    ]
    max_drawdowns = [r.max_drawdown for r in results]

    prob_profit = (
        len([e for e in final_equities if e > starting_capital]) / len(results) * 100
    )
    prob_target = len([r for r in results if r.hit_target]) / len(results) * 100
    prob_ruin = len([r for r in results if r.hit_ruin]) / len(results) * 100

    sorted_returns = sorted(final_returns)
    n = len(sorted_returns)

    # Consecutive losses
    max_consecutive = 0
    current_streak = 0
    for r in returns:
        if r <= 0:
            current_streak += 1
            max_consecutive = max(max_consecutive, current_streak)
        else:
            current_streak = 0

    # Recommendations
    recommendations = []

    if prob_ruin > 25:
        recommendations.append("DANGER: >25% ruin probability - NOT ready for live")
    elif prob_ruin > 10:
        recommendations.append(
            f"HIGH RISK: {prob_ruin:.1f}% ruin probability - reduce size"
        )

    if prob_target > 50:
        recommendations.append(
            f"GOOD: {prob_target:.1f}% chance of {target_pct}% target"
        )

    if expectancy <= 0:
        recommendations.append("WARNING: Negative expectancy - strategy loses money")
    elif expectancy < 0.5:
        recommendations.append(
            f"MARGINAL: {expectancy:.2f}% expectancy - aim for 0.5%+"
        )
    else:
        recommendations.append(f"SOLID: {expectancy:.2f}% expectancy per trade")

    if max_consecutive >= 5:
        recommendations.append(f"PSYCHOLOGY: {max_consecutive} consecutive losses seen")

    analysis = MonteCarloAnalysis(
        num_simulations=num_simulations,
        trades_per_sim=trades_per_sim,
        starting_capital=starting_capital,
        target_pct=target_pct,
        ruin_pct=ruin_pct,
        historical_trades=len(returns),
        historical_win_rate=win_rate,
        historical_avg_win=avg_win,
        historical_avg_loss=avg_loss,
        historical_expectancy=expectancy,
        prob_profit=prob_profit,
        prob_target=prob_target,
        prob_ruin=prob_ruin,
        median_return=sorted_returns[n // 2],
        mean_return=statistics.mean(final_returns),
        std_return=statistics.stdev(final_returns),
        percentile_5=sorted_returns[int(n * 0.05)],
        percentile_25=sorted_returns[int(n * 0.25)],
        percentile_75=sorted_returns[int(n * 0.75)],
        percentile_95=sorted_returns[int(n * 0.95)],
        worst_case=min(final_returns),
        best_case=max(final_returns),
        avg_max_drawdown=statistics.mean(max_drawdowns),
        worst_drawdown=max(max_drawdowns),
        max_consecutive_losses=max_consecutive,
        recommendations=recommendations,
    )

    if as_json:
        print(
            json.dumps(
                {
                    "parameters": {
                        "simulations": analysis.num_simulations,
                        "trades_per_sim": analysis.trades_per_sim,
                        "capital": analysis.starting_capital,
                        "target_pct": analysis.target_pct,
                        "ruin_pct": analysis.ruin_pct,
                    },
                    "historical": {
                        "trades": analysis.historical_trades,
                        "win_rate": analysis.historical_win_rate,
                        "avg_win": analysis.historical_avg_win,
                        "avg_loss": analysis.historical_avg_loss,
                        "expectancy": analysis.historical_expectancy,
                    },
                    "probabilities": {
                        "profit": analysis.prob_profit,
                        "target": analysis.prob_target,
                        "ruin": analysis.prob_ruin,
                    },
                    "distribution": {
                        "median": analysis.median_return,
                        "mean": analysis.mean_return,
                        "std": analysis.std_return,
                        "p5": analysis.percentile_5,
                        "p95": analysis.percentile_95,
                    },
                    "recommendations": analysis.recommendations,
                },
                indent=2,
            )
        )
    else:
        show_monte_carlo(analysis)

    return analysis


def show_monte_carlo(analysis: MonteCarloAnalysis):
    """Display Monte Carlo results."""
    print("=" * 70)
    print("MONTE CARLO SIMULATION")
    print("=" * 70)

    print("\nPARAMETERS:")
    print(f"  Simulations:    {analysis.num_simulations:,}")
    print(f"  Trades/Sim:     {analysis.trades_per_sim}")
    print(f"  Capital:        ${analysis.starting_capital:,.2f}")
    print(f"  Target:         +{analysis.target_pct:.0f}%")
    print(f"  Ruin:           -{analysis.ruin_pct:.0f}%")

    print(f"\nHISTORICAL ({analysis.historical_trades} trades):")
    print("-" * 70)
    print(f"  Win Rate:       {analysis.historical_win_rate:.1f}%")
    print(f"  Avg Win:        +{analysis.historical_avg_win:.2f}%")
    print(f"  Avg Loss:       -{analysis.historical_avg_loss:.2f}%")
    print(f"  Expectancy:     {analysis.historical_expectancy:+.2f}%/trade")

    print("\nPROBABILITIES:")
    print("-" * 70)

    def bar(pct, w=30):
        return "[" + "#" * int(pct / 100 * w) + " " * (w - int(pct / 100 * w)) + "]"

    print(f"  P(Profit):      {analysis.prob_profit:5.1f}% {bar(analysis.prob_profit)}")
    print(f"  P(Target):      {analysis.prob_target:5.1f}% {bar(analysis.prob_target)}")
    print(f"  P(Ruin):        {analysis.prob_ruin:5.1f}% {bar(analysis.prob_ruin)}")

    print("\nRETURN DISTRIBUTION:")
    print("-" * 70)
    print(f"  Worst:          {analysis.worst_case:+.1f}%")
    print(f"  5th %ile:       {analysis.percentile_5:+.1f}%")
    print(f"  Median:         {analysis.median_return:+.1f}%")
    print(f"  95th %ile:      {analysis.percentile_95:+.1f}%")
    print(f"  Best:           {analysis.best_case:+.1f}%")

    print("\nDRAWDOWN:")
    print("-" * 70)
    print(f"  Avg Max DD:     {analysis.avg_max_drawdown:.1f}%")
    print(f"  Worst DD:       {analysis.worst_drawdown:.1f}%")

    print("\nRECOMMENDATIONS:")
    print("-" * 70)
    for i, rec in enumerate(analysis.recommendations, 1):
        print(f"  {i}. {rec}")

    print("\nASSESSMENT:")
    print("-" * 70)
    if analysis.prob_ruin > 25:
        print("  [XX] HIGH RISK - Not ready for live")
    elif analysis.prob_ruin > 10:
        print("  [!!] MODERATE RISK - Reduce sizes")
    elif analysis.prob_ruin > 5:
        print("  [~~] ACCEPTABLE - Proceed carefully")
    else:
        print("  [OK] LOW RISK - Strategy robust")

    print("=" * 70)


# =============================================================================
# OPTIMAL SIZING
# =============================================================================


def find_optimal_sizing(
    num_simulations: int = 2000,
    trades_per_sim: int = 100,
    starting_capital: float = 10000,
    ruin_pct: float = 20.0,
    as_json: bool = False,
) -> Dict:
    """Find optimal position size by testing different risk levels."""

    trades = get_historical_trades()
    if len(trades) < 10:
        print("Need at least 10 trades")
        return {}

    base_returns = calculate_trade_returns(trades)
    if len(base_returns) < 10:
        return {}

    print("\nFinding optimal position size...")
    print("Testing different multipliers...\n")

    size_multipliers = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
    results = []

    for mult in size_multipliers:
        scaled_returns = [r * mult for r in base_returns]

        sim_results = []
        for _ in range(num_simulations):
            result = run_single_simulation(
                scaled_returns, trades_per_sim, starting_capital, 50.0, ruin_pct
            )
            sim_results.append(result)

        final_returns = [
            (r.final_equity - starting_capital) / starting_capital * 100
            for r in sim_results
        ]

        prob_ruin = len([r for r in sim_results if r.hit_ruin]) / len(sim_results) * 100
        mean_return = statistics.mean(final_returns)
        sharpe = (
            mean_return / statistics.stdev(final_returns)
            if statistics.stdev(final_returns) > 0
            else 0
        )

        if prob_ruin > 25:
            score = -999
        else:
            score = mean_return * (1 - prob_ruin / 100) * (1 + sharpe)

        results.append(
            {
                "multiplier": mult,
                "mean_return": mean_return,
                "prob_ruin": prob_ruin,
                "sharpe": sharpe,
                "score": score,
            }
        )

        print(
            f"  {mult:.2f}x: Return {mean_return:+.1f}%, Ruin {prob_ruin:.1f}%, Score {score:.1f}"
        )

    best = max(results, key=lambda x: x["score"])

    output = {
        "optimal_multiplier": best["multiplier"],
        "expected_return": best["mean_return"],
        "ruin_probability": best["prob_ruin"],
        "all_results": results,
        "recommendation": f"Use {best['multiplier']:.0%} of current position size",
    }

    if as_json:
        print(json.dumps(output, indent=2))
    else:
        print("\n" + "=" * 60)
        print("OPTIMAL SIZING")
        print("=" * 60)
        print(f"\n  {output['recommendation']}")
        print(f"  Expected Return: {output['expected_return']:+.1f}%")
        print(f"  Ruin Probability: {output['ruin_probability']:.1f}%")
        print("=" * 60)

    return output


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified risk analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Calculate trade risk
  portfolio     Portfolio risk summary
  simulate      Monte Carlo simulation
  sizing        Find optimal position size

Examples:
  python analysis/risk.py AAPL 150 145 160    # Trade risk
  python analysis/risk.py portfolio           # Portfolio risk
  python analysis/risk.py simulate            # Monte Carlo
  python analysis/risk.py sizing              # Optimal size
  python analysis/risk.py AAPL --auto         # Auto from signal
  python analysis/risk.py --max-loss 500 150 145  # Size for max loss
        """,
    )

    parser.add_argument("arg1", nargs="?", help="Mode, symbol, or entry price")
    parser.add_argument("arg2", nargs="?", help="Entry or stop price")
    parser.add_argument("arg3", nargs="?", help="Stop or target price")
    parser.add_argument("arg4", nargs="?", help="Target price")
    parser.add_argument("--direction", "-d", choices=["long", "short"], default="long")
    parser.add_argument("--auto", "-a", action="store_true", help="Auto from signal")
    parser.add_argument("--max-loss", "-m", type=float, help="Size for max dollar loss")
    parser.add_argument("--capital", "-c", type=float, default=10000)
    parser.add_argument("--risk-pct", "-r", type=float, default=2.0)
    parser.add_argument("--simulations", "-s", type=int, default=5000)
    parser.add_argument("--trades", "-t", type=int, default=100)
    parser.add_argument("--target", type=float, default=50, help="Target %% for MC")
    parser.add_argument("--ruin", type=float, default=20, help="Ruin %% for MC")
    parser.add_argument("--json", "-j", action="store_true")

    args = parser.parse_args()

    portfolio_value = args.capital
    actual_pv = get_portfolio_value()
    if actual_pv != 10000.0:
        portfolio_value = actual_pv

    # Detect mode
    mode = None
    if args.arg1 in ["portfolio", "simulate", "sizing"]:
        mode = args.arg1

    if mode == "portfolio":
        risk = analyze_portfolio_risk(portfolio_value)
        show_portfolio_risk(risk, args.json)
        return

    if mode == "simulate":
        run_monte_carlo(
            args.simulations,
            args.trades,
            portfolio_value,
            args.target,
            args.ruin,
            args.json,
        )
        return

    if mode == "sizing":
        find_optimal_sizing(
            args.simulations, args.trades, portfolio_value, args.ruin, args.json
        )
        return

    # Trade risk mode
    symbol = args.arg1

    if not symbol:
        risk = analyze_portfolio_risk(portfolio_value)
        show_portfolio_risk(risk, args.json)
        return

    if args.auto:
        signal = get_auto_trade_params(symbol)
        if signal:
            entry = signal.get("entry_price", 0)
            stop = signal.get("stop_loss", 0)
            target = signal.get("target", 0)
            direction = "long" if signal.get("score", 0) > 0 else "short"

            if entry and stop and target:
                risk = calculate_trade_risk(
                    symbol,
                    entry,
                    stop,
                    target,
                    direction,
                    args.risk_pct,
                    portfolio_value,
                )
                show_trade_risk(risk, portfolio_value, args.json)
            else:
                print("Signal missing price data")
        else:
            print(f"No signal for {symbol}")
        return

    if args.max_loss and args.arg2 and args.arg3:
        entry = float(args.arg2)
        stop = float(args.arg3)
        shares, value = calculate_shares_for_max_loss(
            entry, stop, args.max_loss, args.direction
        )
        print(f"\nFor max loss ${args.max_loss:.2f}:")
        print(f"  Shares: {shares}")
        print(f"  Value:  ${value:,.2f}")
        print(f"  Entry:  ${entry:.2f}")
        print(f"  Stop:   ${stop:.2f}")
        return

    # Full trade risk calculation
    if args.arg2 and args.arg3 and args.arg4:
        try:
            entry = float(args.arg2)
            stop = float(args.arg3)
            target = float(args.arg4)
            risk = calculate_trade_risk(
                symbol,
                entry,
                stop,
                target,
                args.direction,
                args.risk_pct,
                portfolio_value,
            )
            show_trade_risk(risk, portfolio_value, args.json)
        except ValueError as e:
            print(f"Error: {e}")
    else:
        price = get_current_price(symbol)
        if price:
            print(f"\n{symbol}: ${price:.2f}")
            print(f"\nUsage: python analysis/risk.py {symbol} <entry> <stop> <target>")
            print(
                f"Ex long:  python analysis/risk.py {symbol} {price:.2f} {price*0.95:.2f} {price*1.10:.2f}"
            )
            print(
                f"Ex short: python analysis/risk.py {symbol} {price:.2f} {price*1.05:.2f} {price*0.90:.2f} -d short"
            )
        else:
            print(f"Usage: python analysis/risk.py {symbol} <entry> <stop> <target>")


if __name__ == "__main__":
    main()
