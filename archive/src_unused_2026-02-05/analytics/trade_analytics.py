"""
Trade Analytics - Learn from historical trades.

Provides insights into trading performance patterns including:
- Win rate by symbol, hour, exit reason, direction, quality
- Portfolio comparison with risk-adjusted metrics
- Sharpe Ratio and Sortino Ratio calculations
"""

import json
import logging
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from src.config import get_config

logger = logging.getLogger(__name__)

# Load from config.yaml (analytics section)
_cfg = get_config()
_analytics_cfg = _cfg._raw.get("analytics", {})

# Risk-free rate (annualized, e.g., 5% for US T-bills)
RISK_FREE_RATE = _analytics_cfg.get("risk_free_rate", 0.05)
DEFAULT_INITIAL_CAPITAL = _analytics_cfg.get("default_initial_capital", 10000)


class TradeAnalytics:
    """Analyze trade history for patterns and insights."""

    def __init__(self, state_file: str = "data/paper_trading_v3.json"):
        self.state_file = Path(state_file)

    def load_trades(self) -> dict[str, list[dict]]:
        """Load trades from all portfolios (PENTA: AGG/CON/HYBRID/SMART/CARVER)."""
        if not self.state_file.exists():
            return {}

        try:
            with open(self.state_file, encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.error(f"Error loading trades: {e}")
            return {}

        # 4 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22)
        return {
            "conservative": data.get("conservative", {}).get("trades_history", []),
            "hybrid": data.get("hybrid", {}).get("trades_history", []),
            "smart": data.get("smart", {}).get("trades_history", []),
            "carver": data.get("carver", {}).get("trades_history", []),
        }

    def load_portfolio_data(self) -> dict[str, dict]:
        """Load full portfolio data."""
        if not self.state_file.exists():
            return {}

        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.error(f"Error loading portfolio data: {e}")
            return {}

    def get_win_rate_by_symbol(self, portfolio: str | None = None) -> dict[str, dict]:
        """Win rate breakdown by symbol.

        Args:
            portfolio: Optional portfolio name to filter ('conservative', 'hybrid', 'smart', 'carver').
                      If None, aggregates across all portfolios.

        Returns:
            Dict mapping symbol to stats (win_rate, wins, losses, total_pnl, avg_pnl).
        """
        trades = self.load_trades()
        stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0}
        )

        portfolios = [portfolio] if portfolio else list(trades.keys())

        for p in portfolios:
            for trade in trades.get(p, []):
                symbol = trade.get("symbol", "UNKNOWN")
                pnl = float(trade.get("pnl", 0))

                if pnl >= 0:
                    stats[symbol]["wins"] += 1
                else:
                    stats[symbol]["losses"] += 1
                stats[symbol]["total_pnl"] += pnl

        # Calculate win rates
        result = {}
        for symbol, s in stats.items():
            total = s["wins"] + s["losses"]
            result[symbol] = {
                "win_rate": s["wins"] / total * 100 if total > 0 else 0,
                "wins": s["wins"],
                "losses": s["losses"],
                "total_pnl": s["total_pnl"],
                "avg_pnl": s["total_pnl"] / total if total > 0 else 0,
                "total_trades": total,
            }

        return result

    def get_win_rate_by_hour(self) -> dict[int, dict]:
        """Win rate by hour of entry.

        Returns:
            Dict mapping hour (0-23) to stats (win_rate, wins, losses).
        """
        trades = self.load_trades()
        stats: dict[int, dict[str, int]] = defaultdict(lambda: {"wins": 0, "losses": 0})

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                entry_time = trade.get("entry_time", "")
                if entry_time:
                    try:
                        # Handle both formats: with and without timezone
                        entry_time_clean = entry_time.replace("Z", "").split("+")[0]
                        hour = datetime.fromisoformat(entry_time_clean).hour
                        if trade.get("pnl", 0) >= 0:
                            stats[hour]["wins"] += 1
                        else:
                            stats[hour]["losses"] += 1
                    except (ValueError, AttributeError) as e:
                        logger.debug(f"Could not parse entry_time {entry_time}: {e}")

        result = {}
        for h, s in sorted(stats.items()):
            total = s["wins"] + s["losses"]
            result[h] = {
                "win_rate": s["wins"] / total * 100 if total > 0 else 0,
                "wins": s["wins"],
                "losses": s["losses"],
                "total_trades": total,
            }

        return result

    def get_win_rate_by_exit_reason(self) -> dict[str, dict]:
        """Win rate by exit reason.

        Returns:
            Dict mapping exit reason to stats (win_rate, wins, losses, total_pnl).
        """
        trades = self.load_trades()
        stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0}
        )

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                reason = trade.get("exit_reason", "unknown")
                # Normalize exit reason (extract main type)
                reason = self._normalize_exit_reason(reason)
                pnl = float(trade.get("pnl", 0))

                if pnl >= 0:
                    stats[reason]["wins"] += 1
                else:
                    stats[reason]["losses"] += 1
                stats[reason]["total_pnl"] += pnl

        result = {}
        for r, s in stats.items():
            total = s["wins"] + s["losses"]
            result[r] = {
                "win_rate": s["wins"] / total * 100 if total > 0 else 0,
                "wins": s["wins"],
                "losses": s["losses"],
                "total_pnl": s["total_pnl"],
                "total_trades": total,
            }

        return result

    def _normalize_exit_reason(self, reason: str) -> str:
        """Normalize exit reason to main categories."""
        reason_upper = reason.upper()
        if "TRAILING" in reason_upper:
            return "TRAILING_STOP"
        elif "STOP_LOSS" in reason_upper:
            return "STOP_LOSS"
        elif "BREAKEVEN" in reason_upper:
            return "BREAKEVEN"
        elif (
            "EOD" in reason_upper
            or "MARKET_CLOSE" in reason_upper
            or "US_MARKET" in reason_upper
        ):
            return "EOD_CLOSE"
        elif "TARGET" in reason_upper:
            return "TARGET"
        else:
            return reason[:20] if reason else "unknown"

    def get_win_rate_by_direction(self) -> dict[str, dict]:
        """Win rate by trade direction (long vs short).

        Returns:
            Dict mapping direction to stats.
        """
        trades = self.load_trades()
        stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0}
        )

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                direction = trade.get("direction", "unknown").upper()
                pnl = float(trade.get("pnl", 0))

                if pnl >= 0:
                    stats[direction]["wins"] += 1
                else:
                    stats[direction]["losses"] += 1
                stats[direction]["total_pnl"] += pnl

        result = {}
        for d, s in stats.items():
            total = s["wins"] + s["losses"]
            result[d] = {
                "win_rate": s["wins"] / total * 100 if total > 0 else 0,
                "wins": s["wins"],
                "losses": s["losses"],
                "total_pnl": s["total_pnl"],
                "total_trades": total,
            }

        return result

    def get_win_rate_by_quality(self) -> dict[str, dict]:
        """Win rate by signal quality.

        Returns:
            Dict mapping quality (EXCELLENT, GOOD, FAIR, POOR) to stats.
        """
        trades = self.load_trades()
        stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0}
        )

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                quality = trade.get("signal_quality", "UNKNOWN")
                pnl = float(trade.get("pnl", 0))

                if pnl >= 0:
                    stats[quality]["wins"] += 1
                else:
                    stats[quality]["losses"] += 1
                stats[quality]["total_pnl"] += pnl

        result = {}
        for q, s in stats.items():
            total = s["wins"] + s["losses"]
            result[q] = {
                "win_rate": s["wins"] / total * 100 if total > 0 else 0,
                "wins": s["wins"],
                "losses": s["losses"],
                "total_pnl": s["total_pnl"],
                "total_trades": total,
            }

        return result

    def get_portfolio_comparison(self) -> dict[str, dict]:
        """Compare portfolios performance (PENTA: AGG/CON/HYBRID/SMART/CARVER).

        Returns:
            Dict mapping portfolio name to comprehensive stats including
            risk-adjusted metrics (Sharpe, Sortino).
        """
        data = self.load_portfolio_data()
        initial_capital = 10000.0

        # Get risk-adjusted metrics
        sharpe_ratios = self.calculate_sharpe_ratio()
        sortino_ratios = self.calculate_sortino_ratio()

        portfolios = {}
        for name in ["conservative", "hybrid", "smart", "carver"]:
            p = data.get(name, {})
            trades = p.get("trades_history", [])
            wins = sum(1 for t in trades if float(t.get("pnl", 0)) >= 0)
            losses = len(trades) - wins

            equity = float(p.get("equity", initial_capital))
            total_pnl = equity - initial_capital
            drawdown = float(p.get("max_drawdown", 0))

            # Profit Factor
            gross_profit = sum(
                float(t.get("pnl", 0)) for t in trades if float(t.get("pnl", 0)) > 0
            )
            gross_loss = abs(
                sum(
                    float(t.get("pnl", 0)) for t in trades if float(t.get("pnl", 0)) < 0
                )
            )
            profit_factor = (
                round(gross_profit / gross_loss, 2) if gross_loss > 0 else 999.99
            )

            portfolios[name] = {
                "equity": equity,
                "pnl": total_pnl,
                "pnl_pct": (total_pnl / initial_capital) * 100,
                "trades": len(trades),
                "wins": wins,
                "losses": losses,
                "win_rate": wins / len(trades) * 100 if trades else 0,
                "avg_pnl": sum(float(t.get("pnl", 0)) for t in trades) / len(trades)
                if trades
                else 0,
                "max_drawdown": drawdown,
                "open_positions": p.get("open_positions", 0),
                "total_commissions": float(p.get("total_commissions", 0)),
                "sharpe": sharpe_ratios.get(name, 0.0),
                "sortino": sortino_ratios.get(name, 0.0),
                "profit_factor": profit_factor,
            }

        return portfolios

    def get_drawdown_status(self) -> dict[str, dict]:
        """Get current DAILY drawdown status for each portfolio (PENTA).

        Calculates drawdown from day_start_equity, not initial capital.
        This resets each trading day.

        Returns:
            Dict mapping portfolio name to drawdown info.
        """
        data = self.load_portfolio_data()
        initial_capital = 10000.0

        result = {}
        for name in ["conservative", "hybrid", "smart", "carver"]:
            p = data.get(name, {})
            equity = float(p.get("equity", initial_capital))

            # Use day_start_equity for DAILY drawdown (resets each day)
            day_start_equity = float(p.get("day_start_equity", equity))
            if day_start_equity > 0 and equity < day_start_equity:
                drawdown_pct = (day_start_equity - equity) / day_start_equity * 100
            else:
                drawdown_pct = 0

            # Total drawdown from initial capital (for reference)
            total_drawdown_pct = (
                (initial_capital - equity) / initial_capital * 100
                if equity < initial_capital
                else 0
            )

            result[name] = {
                "equity": equity,
                "drawdown_pct": drawdown_pct,  # DAILY drawdown
                "total_drawdown_pct": total_drawdown_pct,  # From initial capital
                "day_start_equity": day_start_equity,
                "max_drawdown": float(p.get("max_drawdown", 0)),
                "is_in_drawdown": drawdown_pct > 0,
            }

        return result

    def _calculate_trade_returns(self, trades: list[dict]) -> list[float]:
        """Calculate percentage returns for each trade.

        Args:
            trades: List of trade dictionaries with pnl and entry info.

        Returns:
            List of percentage returns per trade.
        """
        returns = []
        for trade in trades:
            entry_price = float(trade.get("entry_price", 0))
            pnl = float(trade.get("pnl", 0))
            shares = float(trade.get("shares", 1)) or 1

            if entry_price > 0 and shares > 0:
                position_value = entry_price * shares
                ret_pct = (pnl / position_value) * 100
                returns.append(ret_pct)

        return returns

    def calculate_sharpe_ratio(
        self,
        portfolio: str | None = None,
        risk_free_rate: float = RISK_FREE_RATE,
        annualize: bool = True,
    ) -> dict[str, float]:
        """Calculate Sharpe Ratio for portfolios.

        Sharpe Ratio = (Mean Return - Risk Free Rate) / Std Dev of Returns

        Args:
            portfolio: Optional portfolio name. If None, calculates for all.
            risk_free_rate: Annual risk-free rate (default 5%).
            annualize: If True, annualize the ratio (assumes ~252 trading days).

        Returns:
            Dict mapping portfolio name to Sharpe ratio.
        """
        trades = self.load_trades()
        portfolios = [portfolio] if portfolio else list(trades.keys())
        results = {}

        # Convert annual risk-free rate to per-trade equivalent
        # Assuming daily-equivalent trades (~252 trading days per year)
        rf_per_trade = (risk_free_rate / 100) / 252

        for p in portfolios:
            trade_list = trades.get(p, [])
            if len(trade_list) < 2:
                results[p] = 0.0
                continue

            returns = self._calculate_trade_returns(trade_list)
            if len(returns) < 2:
                results[p] = 0.0
                continue

            mean_return = np.mean(returns)
            std_return = np.std(returns, ddof=1)  # Sample std dev

            if std_return == 0:
                results[p] = 0.0
                continue

            # Basic Sharpe (per trade)
            sharpe = (mean_return - rf_per_trade) / std_return

            # Annualize: multiply by sqrt(trading_days_per_year)
            # Standard annualization factor assuming daily-equivalent trades
            if annualize:
                sharpe *= math.sqrt(252)

            results[p] = round(sharpe, 3)

        return results

    def calculate_sortino_ratio(
        self,
        portfolio: str | None = None,
        risk_free_rate: float = RISK_FREE_RATE,
        annualize: bool = True,
    ) -> dict[str, float]:
        """Calculate Sortino Ratio for portfolios.

        Sortino Ratio = (Mean Return - Risk Free Rate) / Downside Std Dev
        Only penalizes negative returns (downside risk).

        Args:
            portfolio: Optional portfolio name. If None, calculates for all.
            risk_free_rate: Annual risk-free rate (default 5%).
            annualize: If True, annualize the ratio.

        Returns:
            Dict mapping portfolio name to Sortino ratio.
        """
        trades = self.load_trades()
        portfolios = [portfolio] if portfolio else list(trades.keys())
        results = {}

        # Convert annual risk-free rate to per-trade equivalent
        # Assuming daily-equivalent trades (~252 trading days per year)
        rf_per_trade = (risk_free_rate / 100) / 252

        for p in portfolios:
            trade_list = trades.get(p, [])
            if len(trade_list) < 2:
                results[p] = 0.0
                continue

            returns = self._calculate_trade_returns(trade_list)
            if len(returns) < 2:
                results[p] = 0.0
                continue

            mean_return = np.mean(returns)

            # Calculate downside deviation properly (semi-deviation below target)
            # Downside deviation = sqrt(mean of squared negative deviations from target)
            target = rf_per_trade  # Target return is risk-free rate
            downside_deviations = [(min(r - target, 0)) ** 2 for r in returns]
            sum_downside = sum(downside_deviations)

            if sum_downside == 0:
                # No downside = excellent Sortino, cap at high value
                results[p] = 10.0
                continue

            downside_std = math.sqrt(sum_downside / len(downside_deviations))

            # Sortino (per trade)
            sortino = (mean_return - rf_per_trade) / downside_std

            # Annualize: multiply by sqrt(trading_days_per_year)
            if annualize:
                sortino *= math.sqrt(252)

            results[p] = round(sortino, 3)

        return results

    def get_risk_adjusted_metrics(self) -> dict[str, dict[str, float]]:
        """Get comprehensive risk-adjusted metrics for all portfolios.

        Returns:
            Dict mapping portfolio to metrics (sharpe, sortino, calmar, etc.)
        """
        data = self.load_portfolio_data()
        trades = self.load_trades()
        sharpe = self.calculate_sharpe_ratio()
        sortino = self.calculate_sortino_ratio()

        results = {}
        for name in ["conservative", "hybrid", "smart", "carver"]:
            p = data.get(name, {})
            trade_list = trades.get(name, [])

            # Calculate returns
            returns = self._calculate_trade_returns(trade_list)

            # Basic stats
            total_pnl = sum(float(t.get("pnl", 0)) for t in trade_list)
            max_dd = float(p.get("max_drawdown", 0))

            # Calmar Ratio = Annual Return / Max Drawdown
            calmar = 0.0
            if max_dd > 0 and len(trade_list) > 0:
                avg_return_per_trade = np.mean(returns) if returns else 0
                # Rough annualized return (assuming 100 trades/year)
                annual_return = avg_return_per_trade * min(100, len(trade_list))
                calmar = round(annual_return / max_dd, 3)

            # Profit Factor = Gross Profit / Gross Loss
            gross_profit = sum(
                float(t.get("pnl", 0)) for t in trade_list if float(t.get("pnl", 0)) > 0
            )
            gross_loss = abs(
                sum(
                    float(t.get("pnl", 0))
                    for t in trade_list
                    if float(t.get("pnl", 0)) < 0
                )
            )
            profit_factor = (
                round(gross_profit / gross_loss, 2) if gross_loss > 0 else 10.0
            )

            # Expectancy per trade
            expectancy = round(total_pnl / len(trade_list), 2) if trade_list else 0.0

            results[name] = {
                "sharpe": sharpe.get(name, 0.0),
                "sortino": sortino.get(name, 0.0),
                "calmar": calmar,
                "profit_factor": profit_factor,
                "expectancy": expectancy,
                "total_trades": len(trade_list),
                "max_drawdown": max_dd,
            }

        return results

    def format_analytics_report(self) -> str:
        """Format a complete analytics report for Telegram.

        Returns:
            HTML-formatted string for Telegram message.
        """
        by_symbol = self.get_win_rate_by_symbol()
        by_hour = self.get_win_rate_by_hour()
        by_reason = self.get_win_rate_by_exit_reason()
        by_direction = self.get_win_rate_by_direction()
        by_quality = self.get_win_rate_by_quality()

        msg = "<b>TRADE ANALYTICS</b>\n\n"

        # Top performing symbols
        msg += "<b>Best Symbols (by P&L):</b>\n"
        sorted_symbols = sorted(
            by_symbol.items(), key=lambda x: x[1]["total_pnl"], reverse=True
        )[:5]
        if sorted_symbols:
            msg += "<pre>"
            for sym, stats in sorted_symbols:
                pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                msg += f"  {sym:<10} {pnl_str}  {wr_str} WR\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        # Worst performing symbols
        msg += "\n<b>Worst Symbols:</b>\n"
        worst = sorted(by_symbol.items(), key=lambda x: x[1]["total_pnl"])[:3]
        if worst and worst[0][1]["total_pnl"] < 0:
            msg += "<pre>"
            for sym, stats in worst:
                if stats["total_pnl"] < 0:
                    pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                    wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                    msg += f"  {sym:<10} {pnl_str}  {wr_str} WR\n"
            msg += "</pre>"
        else:
            msg += "  <i>No losing symbols</i>\n"

        # Best hours
        msg += "\n<b>Best Hours (by Win Rate):</b>\n"
        if by_hour:
            best_hours = sorted(
                by_hour.items(), key=lambda x: x[1]["win_rate"], reverse=True
            )[:3]
            msg += "<pre>"
            for hour, stats in best_hours:
                if stats["total_trades"] >= 2:  # Only show hours with enough data
                    msg += f"  {hour:02d}:00 - {stats['win_rate']:.0f}% WR ({stats['total_trades']} trades)\n"
            msg += "</pre>"
        else:
            msg += "  <i>Not enough data</i>\n"

        # By exit reason
        msg += "\n<b>By Exit Reason:</b>\n"
        if by_reason:
            msg += "<pre>"
            for reason, stats in sorted(
                by_reason.items(), key=lambda x: x[1]["total_trades"], reverse=True
            ):
                wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                msg += f"  {reason:<14} {wr_str} WR {pnl_str}\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        # By direction
        msg += "\n<b>By Direction:</b>\n"
        if by_direction:
            msg += "<pre>"
            for direction, stats in by_direction.items():
                wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                msg += f"  {direction:<6} {wr_str} WR {pnl_str} ({stats['total_trades']}T)\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        # By signal quality
        msg += "\n<b>By Signal Quality:</b>\n"
        if by_quality:
            msg += "<pre>"
            quality_order = ["EXCELLENT", "GOOD", "FAIR", "POOR", "UNKNOWN"]
            for quality in quality_order:
                if quality in by_quality:
                    stats = by_quality[quality]
                    wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                    pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                    msg += f"  {quality:<10} {wr_str} WR {pnl_str}\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        return msg

    def format_comparison_report(self) -> str:
        """Format portfolio comparison report for Telegram (PENTA).

        Returns:
            HTML-formatted string for Telegram message.
        """
        portfolios = self.get_portfolio_comparison()

        if not portfolios:
            return "<b>PENTA PORTFOLIO COMPARISON</b>\n\n<i>No data available</i>"

        # Find leader by equity
        leader = max(portfolios.items(), key=lambda x: x[1]["equity"])[0]
        # Find best Sharpe
        best_sharpe = max(portfolios.items(), key=lambda x: x[1].get("sharpe", 0))[0]

        msg = "<b>PENTA PORTFOLIO COMPARISON</b>\n\n"

        for name, stats in portfolios.items():
            badges = []
            if name == leader:
                badges.append("💰")
            if name == best_sharpe and stats.get("sharpe", 0) > 0:
                badges.append("📊")
            badge_str = " ".join(badges) if badges else ""
            name_upper = name.upper()

            msg += f"<b>{name_upper}</b> {badge_str}\n"
            msg += "<pre>"
            msg += f"   Equity:    ${stats['equity']:>8,.0f} ({stats['pnl']:+,.0f})\n"
            msg += f"   Win Rate:  {stats['win_rate']:>7.0f}% ({stats['wins']}W/{stats['losses']}L)\n"
            msg += f"   Avg P&L:   ${stats['avg_pnl']:>+7.2f}\n"
            msg += f"   Drawdown:  {stats['max_drawdown']:>7.2f}%\n"
            # Risk-adjusted metrics
            sharpe = stats.get("sharpe", 0)
            sortino = stats.get("sortino", 0)
            pf = stats.get("profit_factor", 0)
            msg += f"   Sharpe:    {sharpe:>8.2f}\n"
            msg += f"   Sortino:   {sortino:>8.2f}\n"
            msg += f"   PF:        {pf:>8.2f}\n"
            msg += "</pre>\n"

        # Generate insights
        msg += "<b>INSIGHTS</b>\n"
        insights = []

        # 4 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})

        # Win rate comparison (4 portfolios)
        if smart.get("win_rate", 0) > hybrid.get("win_rate", 0):
            diff = smart["win_rate"] - hybrid["win_rate"]
            insights.append(f"  - SMART filters improve win rate by {diff:.0f}%")

        if con.get("win_rate", 0) > hybrid.get("win_rate", 0):
            diff = con["win_rate"] - hybrid["win_rate"]
            insights.append(f"  - CON filters save {diff:.0f}% vs HYBRID")

        # SMART vs CONSERVATIVE comparison
        if smart.get("win_rate", 0) > con.get("win_rate", 0):
            diff = smart["win_rate"] - con["win_rate"]
            insights.append(f"  - SMART filters improve win rate by {diff:.0f}%")

        # CARVER analysis (volatility-adjusted sizing)
        if carver.get("trades", 0) > 0:
            if carver.get("sharpe", 0) > con.get("sharpe", 0):
                insights.append("  - CARVER vol-sizing improving Sharpe")
            if carver.get("max_drawdown", 0) < con.get("max_drawdown", 0):
                insights.append("  - CARVER ATR sizing reducing drawdown")

        # Best Sharpe insight
        sharpe_values = [
            (n, p.get("sharpe", 0))
            for n, p in portfolios.items()
            if p.get("trades", 0) >= 5
        ]
        if sharpe_values:
            best_name, best_val = max(sharpe_values, key=lambda x: x[1])
            if best_val > 0.5:
                insights.append(
                    f"  - {best_name.upper()} has best Sharpe ({best_val:.2f})"
                )

        # P&L comparison
        if carver.get("pnl", 0) > con.get("pnl", 0):
            insights.append("  - CARVER outperforming CONSERVATIVE")
        elif smart.get("pnl", 0) > con.get("pnl", 0):
            insights.append("  - SMART outperforming CONSERVATIVE")
        # NOTE: AGGRESSIVE portfolio was eliminated 2026-01-22

        # HYBRID analysis
        if hybrid.get("losses", 0) > hybrid.get("wins", 0):
            insights.append("  - HYBRID losing more than winning")

        # Drawdown
        all_dd = [p.get("max_drawdown", 0) for p in portfolios.values()]
        max_dd = max(all_dd) if all_dd else 0
        if max_dd > 5:
            insights.append(f"  - Max drawdown {max_dd:.1f}% - consider risk reduction")

        if not insights:
            insights.append("  - Not enough data for insights yet")

        msg += "\n".join(insights)

        return msg
