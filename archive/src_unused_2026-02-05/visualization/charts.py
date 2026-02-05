"""
Backtesting Visualization Charts
================================
Comprehensive charting tools for backtest analysis.

Features:
- Equity curve visualization with benchmarks
- Drawdown analysis and underwater charts
- Trade entry/exit visualization on price charts
- Monthly/yearly return heatmaps
- Trade distribution histograms
- Performance dashboards
- Export to multiple formats (PNG, SVG, PDF, HTML)
"""

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class ChartStyle(Enum):
    """Chart style presets."""

    DEFAULT = "default"
    DARK = "dark"
    LIGHT = "light"
    PROFESSIONAL = "professional"
    MINIMAL = "minimal"
    COLORBLIND = "colorblind"


class ChartFormat(Enum):
    """Export formats."""

    PNG = "png"
    SVG = "svg"
    PDF = "pdf"
    HTML = "html"
    JSON = "json"


@dataclass
class ColorPalette:
    """Color palette for charts."""

    primary: str = "#2196F3"
    secondary: str = "#FF9800"
    positive: str = "#4CAF50"
    negative: str = "#F44336"
    neutral: str = "#9E9E9E"
    background: str = "#FFFFFF"
    text: str = "#212121"
    grid: str = "#E0E0E0"
    equity_line: str = "#1976D2"
    benchmark_line: str = "#757575"
    drawdown_fill: str = "#FFCDD2"
    profit_bar: str = "#81C784"
    loss_bar: str = "#E57373"

    @classmethod
    def dark_mode(cls) -> "ColorPalette":
        """Dark mode color palette."""
        return cls(
            primary="#64B5F6",
            secondary="#FFB74D",
            positive="#81C784",
            negative="#E57373",
            neutral="#BDBDBD",
            background="#121212",
            text="#FFFFFF",
            grid="#424242",
            equity_line="#42A5F5",
            benchmark_line="#9E9E9E",
            drawdown_fill="#5D4037",
            profit_bar="#66BB6A",
            loss_bar="#EF5350",
        )

    @classmethod
    def colorblind_safe(cls) -> "ColorPalette":
        """Colorblind-safe palette using blue-orange."""
        return cls(
            primary="#0077BB",
            secondary="#EE7733",
            positive="#009988",
            negative="#CC3311",
            neutral="#BBBBBB",
            background="#FFFFFF",
            text="#000000",
            grid="#DDDDDD",
            equity_line="#0077BB",
            benchmark_line="#999999",
            drawdown_fill="#EE99AA",
            profit_bar="#009988",
            loss_bar="#EE7733",
        )


@dataclass
class ChartConfig:
    """Configuration for chart rendering."""

    width: int = 1200
    height: int = 800
    dpi: int = 100
    style: ChartStyle = ChartStyle.DEFAULT
    palette: ColorPalette | None = None
    title_font_size: int = 16
    label_font_size: int = 12
    tick_font_size: int = 10
    legend_font_size: int = 10
    show_grid: bool = True
    show_legend: bool = True
    show_title: bool = True
    date_format: str = "%Y-%m-%d"
    currency_symbol: str = "$"
    percentage_decimals: int = 2

    def __post_init__(self):
        if self.palette is None:
            if self.style == ChartStyle.DARK:
                self.palette = ColorPalette.dark_mode()
            elif self.style == ChartStyle.COLORBLIND:
                self.palette = ColorPalette.colorblind_safe()
            else:
                self.palette = ColorPalette()


@dataclass
class TradeData:
    """Trade data for visualization."""

    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    pnl: float
    return_pct: float
    trade_type: str  # "LONG" or "SHORT"
    quantity: int = 1
    exit_reason: str = "signal"
    bars_held: int = 0

    @property
    def is_winner(self) -> bool:
        return self.pnl > 0


@dataclass
class BacktestData:
    """Backtest data container for visualization."""

    equity_curve: pd.Series
    drawdown_curve: pd.Series | None = None
    trades: list[TradeData] = field(default_factory=list)
    benchmark_curve: pd.Series | None = None
    initial_capital: float = 100000.0
    final_capital: float = 100000.0
    start_date: datetime | None = None
    end_date: datetime | None = None

    def __post_init__(self):
        if self.drawdown_curve is None and len(self.equity_curve) > 0:
            self.drawdown_curve = self._calculate_drawdown()
        if self.start_date is None and len(self.equity_curve) > 0:
            self.start_date = (
                self.equity_curve.index[0]
                if hasattr(self.equity_curve.index[0], "date")
                else None
            )
        if self.end_date is None and len(self.equity_curve) > 0:
            self.end_date = (
                self.equity_curve.index[-1]
                if hasattr(self.equity_curve.index[-1], "date")
                else None
            )

    def _calculate_drawdown(self) -> pd.Series:
        """Calculate drawdown series from equity curve."""
        rolling_max = self.equity_curve.expanding().max()
        drawdown = (self.equity_curve - rolling_max) / rolling_max
        return drawdown


class ChartBase(ABC):
    """Base class for all charts."""

    def __init__(self, config: ChartConfig | None = None):
        self.config = config or ChartConfig()
        self._data: Any | None = None
        self._rendered: bool = False

    @abstractmethod
    def set_data(self, data: Any) -> "ChartBase":
        """Set chart data."""
        pass

    @abstractmethod
    def render(self) -> dict[str, Any]:
        """Render chart to data structure."""
        pass

    def to_json(self) -> str:
        """Export chart as JSON."""
        return json.dumps(self.render(), indent=2, default=str)

    def to_html(self) -> str:
        """Export chart as HTML with embedded JavaScript."""
        data = self.render()
        return self._generate_html(data)

    def _generate_html(self, data: dict[str, Any]) -> str:
        """Generate HTML representation of chart."""
        data.get("chart_type", "unknown")
        title = data.get("title", "Chart")

        html = f"""<!DOCTYPE html>
<html>
<head>
    <title>{title}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; background: {self.config.palette.background}; color: {self.config.palette.text}; }}
        .chart-container {{ max-width: {self.config.width}px; margin: 0 auto; }}
        .chart-title {{ font-size: {self.config.title_font_size}px; font-weight: bold; margin-bottom: 20px; }}
        .chart-data {{ background: #f5f5f5; padding: 15px; border-radius: 5px; overflow-x: auto; }}
        table {{ border-collapse: collapse; width: 100%; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background: {self.config.palette.primary}; color: white; }}
        .positive {{ color: {self.config.palette.positive}; }}
        .negative {{ color: {self.config.palette.negative}; }}
    </style>
</head>
<body>
    <div class="chart-container">
        <div class="chart-title">{title}</div>
        <div class="chart-data">
            <pre>{json.dumps(data, indent=2, default=str)}</pre>
        </div>
    </div>
</body>
</html>"""
        return html


class EquityCurveChart(ChartBase):
    """Equity curve visualization."""

    def __init__(self, config: ChartConfig | None = None):
        super().__init__(config)
        self._benchmark_label: str = "Benchmark"

    def set_data(self, data: BacktestData) -> "EquityCurveChart":
        """Set backtest data for equity curve."""
        self._data = data
        return self

    def set_benchmark_label(self, label: str) -> "EquityCurveChart":
        """Set benchmark label."""
        self._benchmark_label = label
        return self

    def render(self) -> dict[str, Any]:
        """Render equity curve chart."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        equity = self._data.equity_curve

        # Calculate statistics
        total_return = (
            (equity.iloc[-1] / equity.iloc[0] - 1) * 100 if len(equity) > 0 else 0
        )

        # Prepare data points
        data_points = []
        for i, (idx, value) in enumerate(equity.items()):
            point = {
                "index": i,
                "date": str(idx),
                "equity": float(value),
                "return_pct": float((value / equity.iloc[0] - 1) * 100)
                if len(equity) > 0
                else 0,
            }
            data_points.append(point)

        result = {
            "chart_type": "equity_curve",
            "title": "Equity Curve",
            "config": {
                "width": self.config.width,
                "height": self.config.height,
                "colors": {
                    "equity_line": self.config.palette.equity_line,
                    "benchmark_line": self.config.palette.benchmark_line,
                    "background": self.config.palette.background,
                },
            },
            "data": {
                "equity": data_points,
                "initial_capital": float(self._data.initial_capital),
                "final_capital": float(self._data.final_capital),
                "total_return_pct": float(total_return),
            },
            "statistics": self._calculate_statistics(equity),
        }

        # Add benchmark if available
        if self._data.benchmark_curve is not None:
            benchmark_points = []
            for i, (idx, value) in enumerate(self._data.benchmark_curve.items()):
                benchmark_points.append(
                    {
                        "index": i,
                        "date": str(idx),
                        "value": float(value),
                    }
                )
            result["data"]["benchmark"] = benchmark_points
            result["data"]["benchmark_label"] = self._benchmark_label

        self._rendered = True
        return result

    def _calculate_statistics(self, equity: pd.Series) -> dict[str, float]:
        """Calculate equity curve statistics."""
        if len(equity) < 2:
            return {}

        returns = equity.pct_change().dropna()

        stats = {
            "total_return_pct": float((equity.iloc[-1] / equity.iloc[0] - 1) * 100),
            "annualized_return_pct": float(self._annualized_return(returns) * 100),
            "volatility_pct": float(returns.std() * np.sqrt(252) * 100),
            "sharpe_ratio": float(self._sharpe_ratio(returns)),
            "sortino_ratio": float(self._sortino_ratio(returns)),
            "max_drawdown_pct": float(self._max_drawdown(equity) * 100),
            "calmar_ratio": float(self._calmar_ratio(returns, equity)),
        }

        return stats

    def _annualized_return(self, returns: pd.Series) -> float:
        """Calculate annualized return."""
        if len(returns) == 0:
            return 0.0
        total_return = (1 + returns).prod() - 1
        n_periods = len(returns)
        return (1 + total_return) ** (252 / n_periods) - 1 if n_periods > 0 else 0

    def _sharpe_ratio(self, returns: pd.Series, risk_free_rate: float = 0.02) -> float:
        """Calculate Sharpe ratio."""
        if len(returns) == 0 or returns.std() == 0:
            return 0.0
        excess_returns = returns - risk_free_rate / 252
        return float(np.sqrt(252) * excess_returns.mean() / returns.std())

    def _sortino_ratio(self, returns: pd.Series, risk_free_rate: float = 0.02) -> float:
        """Calculate Sortino ratio."""
        if len(returns) == 0:
            return 0.0
        excess_returns = returns - risk_free_rate / 252
        downside_returns = returns[returns < 0]
        if len(downside_returns) == 0 or downside_returns.std() == 0:
            return 0.0
        return float(np.sqrt(252) * excess_returns.mean() / downside_returns.std())

    def _max_drawdown(self, equity: pd.Series) -> float:
        """Calculate maximum drawdown."""
        if len(equity) == 0:
            return 0.0
        rolling_max = equity.expanding().max()
        drawdown = (equity - rolling_max) / rolling_max
        return float(abs(drawdown.min()))

    def _calmar_ratio(self, returns: pd.Series, equity: pd.Series) -> float:
        """Calculate Calmar ratio."""
        ann_return = self._annualized_return(returns)
        max_dd = self._max_drawdown(equity)
        if max_dd == 0:
            return 0.0
        return ann_return / max_dd


class DrawdownChart(ChartBase):
    """Drawdown visualization (underwater chart)."""

    def set_data(self, data: BacktestData) -> "DrawdownChart":
        """Set backtest data for drawdown chart."""
        self._data = data
        return self

    def render(self) -> dict[str, Any]:
        """Render drawdown chart."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        drawdown = self._data.drawdown_curve
        if drawdown is None:
            # Calculate from equity
            equity = self._data.equity_curve
            rolling_max = equity.expanding().max()
            drawdown = (equity - rolling_max) / rolling_max

        # Prepare data points
        data_points = []
        for i, (idx, value) in enumerate(drawdown.items()):
            data_points.append(
                {
                    "index": i,
                    "date": str(idx),
                    "drawdown_pct": float(value * 100),
                }
            )

        # Find drawdown periods
        drawdown_periods = self._find_drawdown_periods(drawdown)

        result = {
            "chart_type": "drawdown",
            "title": "Drawdown (Underwater Chart)",
            "config": {
                "width": self.config.width,
                "height": self.config.height // 2,
                "colors": {
                    "drawdown_fill": self.config.palette.drawdown_fill,
                    "negative": self.config.palette.negative,
                    "background": self.config.palette.background,
                },
            },
            "data": {
                "drawdown": data_points,
            },
            "statistics": {
                "max_drawdown_pct": float(abs(drawdown.min()) * 100),
                "avg_drawdown_pct": float(abs(drawdown.mean()) * 100),
                "current_drawdown_pct": float(abs(drawdown.iloc[-1]) * 100)
                if len(drawdown) > 0
                else 0,
                "time_in_drawdown_pct": float(
                    (drawdown < 0).sum() / len(drawdown) * 100
                )
                if len(drawdown) > 0
                else 0,
            },
            "drawdown_periods": drawdown_periods,
        }

        self._rendered = True
        return result

    def _find_drawdown_periods(self, drawdown: pd.Series) -> list[dict[str, Any]]:
        """Find significant drawdown periods using vectorized operations."""
        if len(drawdown) == 0:
            return []

        # Convert to numpy arrays for faster iteration (itertuples is 3x faster than iterrows/items)
        dd_values = drawdown.values
        dd_index = drawdown.index
        n = len(dd_values)

        periods = []
        in_drawdown = False
        start_idx = None
        start_i = 0
        peak_dd = 0.0

        # Use enumerate with pre-extracted arrays (faster than .items())
        for i in range(n):
            dd = dd_values[i]
            idx = dd_index[i]

            if dd < 0 and not in_drawdown:
                in_drawdown = True
                start_idx = idx
                start_i = i
                peak_dd = dd
            elif dd < peak_dd:
                peak_dd = dd
            elif dd >= 0 and in_drawdown:
                in_drawdown = False
                periods.append(
                    {
                        "start": str(start_idx),
                        "end": str(idx),
                        "depth_pct": float(abs(peak_dd) * 100),
                        "duration_bars": i - start_i,
                    }
                )
                peak_dd = 0.0

        # Sort by depth and return top 5
        periods.sort(key=lambda x: x["depth_pct"], reverse=True)
        return periods[:5]


class TradeChart(ChartBase):
    """Trade entry/exit visualization on price chart."""

    def __init__(self, config: ChartConfig | None = None):
        super().__init__(config)
        self._price_data: pd.DataFrame | None = None

    def set_data(self, data: BacktestData) -> "TradeChart":
        """Set backtest data with trades."""
        self._data = data
        return self

    def set_price_data(self, ohlcv: pd.DataFrame) -> "TradeChart":
        """Set OHLCV price data for background."""
        self._price_data = ohlcv
        return self

    def render(self) -> dict[str, Any]:
        """Render trade chart."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        trades = self._data.trades

        # Prepare trade markers
        long_entries = []
        long_exits = []
        short_entries = []
        short_exits = []

        for trade in trades:
            entry_marker = {
                "date": str(trade.entry_time),
                "price": float(trade.entry_price),
                "pnl": float(trade.pnl),
                "return_pct": float(trade.return_pct),
            }
            exit_marker = {
                "date": str(trade.exit_time),
                "price": float(trade.exit_price),
                "pnl": float(trade.pnl),
                "return_pct": float(trade.return_pct),
                "exit_reason": trade.exit_reason,
            }

            if trade.trade_type == "LONG":
                long_entries.append(entry_marker)
                long_exits.append(exit_marker)
            else:
                short_entries.append(entry_marker)
                short_exits.append(exit_marker)

        result = {
            "chart_type": "trades",
            "title": "Trade Entry/Exit Points",
            "config": {
                "width": self.config.width,
                "height": self.config.height,
                "colors": {
                    "long_entry": self.config.palette.positive,
                    "long_exit": self.config.palette.primary,
                    "short_entry": self.config.palette.negative,
                    "short_exit": self.config.palette.secondary,
                    "profit": self.config.palette.positive,
                    "loss": self.config.palette.negative,
                },
            },
            "data": {
                "long_entries": long_entries,
                "long_exits": long_exits,
                "short_entries": short_entries,
                "short_exits": short_exits,
            },
            "statistics": self._calculate_trade_stats(trades),
        }

        # Add price data if available
        if self._price_data is not None:
            # Use vectorized operations instead of iterrows() for 5-10x performance
            df = self._price_data

            # Normalize column names (handle both lowercase and capitalized)
            open_col = "open" if "open" in df.columns else "Open"
            high_col = "high" if "high" in df.columns else "High"
            low_col = "low" if "low" in df.columns else "Low"
            close_col = "close" if "close" in df.columns else "Close"
            volume_col = "volume" if "volume" in df.columns else "Volume"

            # Get arrays for vectorized access
            dates = df.index.astype(str).tolist()
            opens = df[open_col].values if open_col in df.columns else np.zeros(len(df))
            highs = df[high_col].values if high_col in df.columns else np.zeros(len(df))
            lows = df[low_col].values if low_col in df.columns else np.zeros(len(df))
            closes = (
                df[close_col].values if close_col in df.columns else np.zeros(len(df))
            )
            volumes = (
                df[volume_col].values if volume_col in df.columns else np.zeros(len(df))
            )

            # Build list using list comprehension (faster than append loop)
            price_points = [
                {
                    "date": dates[i],
                    "open": float(opens[i]),
                    "high": float(highs[i]),
                    "low": float(lows[i]),
                    "close": float(closes[i]),
                    "volume": float(volumes[i]),
                }
                for i in range(len(df))
            ]
            result["data"]["price"] = price_points

        self._rendered = True
        return result

    def _calculate_trade_stats(self, trades: list[TradeData]) -> dict[str, Any]:
        """Calculate trade statistics."""
        if not trades:
            return {
                "total_trades": 0,
                "win_rate": 0,
                "avg_return_pct": 0,
            }

        winners = [t for t in trades if t.is_winner]
        losers = [t for t in trades if not t.is_winner]

        return {
            "total_trades": len(trades),
            "winning_trades": len(winners),
            "losing_trades": len(losers),
            "win_rate": float(len(winners) / len(trades) * 100),
            "avg_return_pct": float(np.mean([t.return_pct for t in trades])),
            "avg_winner_pct": float(np.mean([t.return_pct for t in winners]))
            if winners
            else 0,
            "avg_loser_pct": float(np.mean([t.return_pct for t in losers]))
            if losers
            else 0,
            "largest_winner_pct": float(max([t.return_pct for t in trades])),
            "largest_loser_pct": float(min([t.return_pct for t in trades])),
            "profit_factor": float(
                abs(sum([t.pnl for t in winners])) / abs(sum([t.pnl for t in losers]))
            )
            if losers and sum([t.pnl for t in losers]) != 0
            else 0,
            "avg_bars_held": float(np.mean([t.bars_held for t in trades])),
        }


class ReturnHeatmap(ChartBase):
    """Monthly/yearly return heatmap."""

    def set_data(self, data: BacktestData) -> "ReturnHeatmap":
        """Set backtest data for heatmap."""
        self._data = data
        return self

    def render(self) -> dict[str, Any]:
        """Render return heatmap."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        equity = self._data.equity_curve

        # Calculate returns
        equity.pct_change().dropna()

        # Group by year and month
        monthly_returns = self._calculate_monthly_returns(equity)
        yearly_returns = self._calculate_yearly_returns(equity)

        result = {
            "chart_type": "return_heatmap",
            "title": "Monthly Returns Heatmap",
            "config": {
                "width": self.config.width,
                "height": self.config.height // 2,
                "colors": {
                    "positive": self.config.palette.positive,
                    "negative": self.config.palette.negative,
                    "neutral": self.config.palette.neutral,
                },
            },
            "data": {
                "monthly_returns": monthly_returns,
                "yearly_returns": yearly_returns,
            },
            "statistics": {
                "best_month": max(monthly_returns, key=lambda x: x["return_pct"])
                if monthly_returns
                else None,
                "worst_month": min(monthly_returns, key=lambda x: x["return_pct"])
                if monthly_returns
                else None,
                "positive_months": len(
                    [m for m in monthly_returns if m["return_pct"] > 0]
                ),
                "negative_months": len(
                    [m for m in monthly_returns if m["return_pct"] < 0]
                ),
                "avg_monthly_return": float(
                    np.mean([m["return_pct"] for m in monthly_returns])
                )
                if monthly_returns
                else 0,
            },
        }

        self._rendered = True
        return result

    def _calculate_monthly_returns(self, equity: pd.Series) -> list[dict[str, Any]]:
        """Calculate monthly returns."""
        monthly = []

        if not hasattr(equity.index, "year"):
            # Index is not datetime, try to group by position
            return monthly

        # Group by year-month
        equity_df = pd.DataFrame({"equity": equity})
        equity_df["year"] = equity.index.year
        equity_df["month"] = equity.index.month

        grouped = equity_df.groupby(["year", "month"])

        for (year, month), group in grouped:
            if len(group) > 0:
                start_val = group["equity"].iloc[0]
                end_val = group["equity"].iloc[-1]
                ret = (end_val / start_val - 1) * 100 if start_val > 0 else 0
                monthly.append(
                    {
                        "year": int(year),
                        "month": int(month),
                        "return_pct": float(ret),
                    }
                )

        return monthly

    def _calculate_yearly_returns(self, equity: pd.Series) -> list[dict[str, Any]]:
        """Calculate yearly returns."""
        yearly = []

        if not hasattr(equity.index, "year"):
            return yearly

        equity_df = pd.DataFrame({"equity": equity})
        equity_df["year"] = equity.index.year

        grouped = equity_df.groupby("year")

        for year, group in grouped:
            if len(group) > 0:
                start_val = group["equity"].iloc[0]
                end_val = group["equity"].iloc[-1]
                ret = (end_val / start_val - 1) * 100 if start_val > 0 else 0
                yearly.append(
                    {
                        "year": int(year),
                        "return_pct": float(ret),
                    }
                )

        return yearly


class TradeDistributionChart(ChartBase):
    """Trade distribution histograms."""

    def set_data(self, data: BacktestData) -> "TradeDistributionChart":
        """Set backtest data for distribution chart."""
        self._data = data
        return self

    def render(self) -> dict[str, Any]:
        """Render trade distribution chart."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        trades = self._data.trades

        if not trades:
            return {
                "chart_type": "trade_distribution",
                "title": "Trade Distribution",
                "data": {"return_histogram": [], "pnl_histogram": []},
                "statistics": {},
            }

        # Return distribution
        returns = [t.return_pct for t in trades]
        return_hist = self._create_histogram(returns, bins=20)

        # P&L distribution
        pnls = [t.pnl for t in trades]
        pnl_hist = self._create_histogram(pnls, bins=20)

        # Duration distribution
        durations = [t.bars_held for t in trades]
        duration_hist = self._create_histogram(durations, bins=15)

        result = {
            "chart_type": "trade_distribution",
            "title": "Trade Return Distribution",
            "config": {
                "width": self.config.width,
                "height": self.config.height,
                "colors": {
                    "profit_bar": self.config.palette.profit_bar,
                    "loss_bar": self.config.palette.loss_bar,
                },
            },
            "data": {
                "return_histogram": return_hist,
                "pnl_histogram": pnl_hist,
                "duration_histogram": duration_hist,
            },
            "statistics": {
                "return_mean": float(np.mean(returns)),
                "return_std": float(np.std(returns)),
                "return_skew": float(self._skewness(returns)),
                "return_kurtosis": float(self._kurtosis(returns)),
                "pnl_mean": float(np.mean(pnls)),
                "pnl_std": float(np.std(pnls)),
                "duration_mean": float(np.mean(durations)),
                "duration_std": float(np.std(durations)),
            },
        }

        self._rendered = True
        return result

    def _create_histogram(
        self, data: list[float], bins: int = 20
    ) -> list[dict[str, Any]]:
        """Create histogram data."""
        if not data:
            return []

        hist, bin_edges = np.histogram(data, bins=bins)

        histogram = []
        for i in range(len(hist)):
            histogram.append(
                {
                    "bin_start": float(bin_edges[i]),
                    "bin_end": float(bin_edges[i + 1]),
                    "count": int(hist[i]),
                    "is_positive": bin_edges[i] >= 0,
                }
            )

        return histogram

    def _skewness(self, data: list[float]) -> float:
        """Calculate skewness."""
        if len(data) < 3:
            return 0.0
        n = len(data)
        mean = np.mean(data)
        std = np.std(data)
        if std == 0:
            return 0.0
        return float(
            n / ((n - 1) * (n - 2)) * sum(((x - mean) / std) ** 3 for x in data)
        )

    def _kurtosis(self, data: list[float]) -> float:
        """Calculate excess kurtosis."""
        if len(data) < 4:
            return 0.0
        n = len(data)
        mean = np.mean(data)
        std = np.std(data)
        if std == 0:
            return 0.0
        m4 = sum((x - mean) ** 4 for x in data) / n
        return float(m4 / (std**4) - 3)


class MonthlyReturnsChart(ChartBase):
    """Monthly returns bar chart."""

    def set_data(self, data: BacktestData) -> "MonthlyReturnsChart":
        """Set backtest data for monthly returns."""
        self._data = data
        return self

    def render(self) -> dict[str, Any]:
        """Render monthly returns chart."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        equity = self._data.equity_curve

        # Calculate monthly returns
        monthly_returns = []

        if hasattr(equity.index, "to_period"):
            monthly_equity = equity.resample("ME").last()
            monthly_rets = monthly_equity.pct_change().dropna()

            for idx, ret in monthly_rets.items():
                monthly_returns.append(
                    {
                        "date": str(idx),
                        "return_pct": float(ret * 100),
                        "is_positive": ret >= 0,
                    }
                )

        result = {
            "chart_type": "monthly_returns",
            "title": "Monthly Returns",
            "config": {
                "width": self.config.width,
                "height": self.config.height // 2,
                "colors": {
                    "positive": self.config.palette.profit_bar,
                    "negative": self.config.palette.loss_bar,
                },
            },
            "data": {
                "monthly_returns": monthly_returns,
            },
            "statistics": {
                "positive_months": len(
                    [m for m in monthly_returns if m["is_positive"]]
                ),
                "negative_months": len(
                    [m for m in monthly_returns if not m["is_positive"]]
                ),
                "best_month": max(monthly_returns, key=lambda x: x["return_pct"])
                if monthly_returns
                else None,
                "worst_month": min(monthly_returns, key=lambda x: x["return_pct"])
                if monthly_returns
                else None,
            },
        }

        self._rendered = True
        return result


class PerformanceDashboard(ChartBase):
    """Complete performance dashboard combining multiple charts."""

    def __init__(self, config: ChartConfig | None = None):
        super().__init__(config)
        self._charts: list[ChartBase] = []

    def set_data(self, data: BacktestData) -> "PerformanceDashboard":
        """Set backtest data for dashboard."""
        self._data = data

        # Create all sub-charts
        self._charts = [
            EquityCurveChart(self.config).set_data(data),
            DrawdownChart(self.config).set_data(data),
            TradeDistributionChart(self.config).set_data(data),
            ReturnHeatmap(self.config).set_data(data),
        ]

        return self

    def add_chart(self, chart: ChartBase) -> "PerformanceDashboard":
        """Add custom chart to dashboard."""
        self._charts.append(chart)
        return self

    def render(self) -> dict[str, Any]:
        """Render complete dashboard."""
        if self._data is None:
            raise ValueError("No data set. Call set_data() first.")

        # Render all charts
        rendered_charts = []
        for chart in self._charts:
            try:
                rendered_charts.append(chart.render())
            except Exception as e:
                logger.warning(f"Failed to render chart: {e}")

        # Calculate summary statistics
        summary = self._calculate_summary()

        result = {
            "chart_type": "dashboard",
            "title": "Performance Dashboard",
            "config": {
                "width": self.config.width,
                "height": self.config.height * 2,
            },
            "charts": rendered_charts,
            "summary": summary,
            "generated_at": datetime.now().isoformat(),
        }

        self._rendered = True
        return result

    def _calculate_summary(self) -> dict[str, Any]:
        """Calculate dashboard summary statistics."""
        equity = self._data.equity_curve
        trades = self._data.trades

        returns = equity.pct_change().dropna()

        # Basic metrics
        total_return = (
            (equity.iloc[-1] / equity.iloc[0] - 1) * 100 if len(equity) > 0 else 0
        )

        # Risk metrics
        max_dd = 0
        if len(equity) > 0:
            rolling_max = equity.expanding().max()
            drawdown = (equity - rolling_max) / rolling_max
            max_dd = abs(drawdown.min()) * 100

        # Trade metrics
        win_rate = 0
        profit_factor = 0
        if trades:
            winners = [t for t in trades if t.is_winner]
            losers = [t for t in trades if not t.is_winner]
            win_rate = len(winners) / len(trades) * 100
            if losers and sum([t.pnl for t in losers]) != 0:
                profit_factor = abs(sum([t.pnl for t in winners])) / abs(
                    sum([t.pnl for t in losers])
                )

        return {
            "performance": {
                "total_return_pct": float(total_return),
                "annualized_return_pct": float(self._annualized_return(returns) * 100),
                "volatility_pct": float(returns.std() * np.sqrt(252) * 100)
                if len(returns) > 0
                else 0,
            },
            "risk": {
                "max_drawdown_pct": float(max_dd),
                "sharpe_ratio": float(self._sharpe_ratio(returns)),
                "sortino_ratio": float(self._sortino_ratio(returns)),
            },
            "trades": {
                "total_trades": len(trades),
                "win_rate_pct": float(win_rate),
                "profit_factor": float(profit_factor),
            },
        }

    def _annualized_return(self, returns: pd.Series) -> float:
        """Calculate annualized return."""
        if len(returns) == 0:
            return 0.0
        total_return = (1 + returns).prod() - 1
        n_periods = len(returns)
        return (1 + total_return) ** (252 / n_periods) - 1 if n_periods > 0 else 0

    def _sharpe_ratio(self, returns: pd.Series, risk_free_rate: float = 0.02) -> float:
        """Calculate Sharpe ratio."""
        if len(returns) == 0 or returns.std() == 0:
            return 0.0
        excess_returns = returns - risk_free_rate / 252
        return float(np.sqrt(252) * excess_returns.mean() / returns.std())

    def _sortino_ratio(self, returns: pd.Series, risk_free_rate: float = 0.02) -> float:
        """Calculate Sortino ratio."""
        if len(returns) == 0:
            return 0.0
        excess_returns = returns - risk_free_rate / 252
        downside_returns = returns[returns < 0]
        if len(downside_returns) == 0 or downside_returns.std() == 0:
            return 0.0
        return float(np.sqrt(252) * excess_returns.mean() / downside_returns.std())

    def to_html(self) -> str:
        """Generate HTML dashboard."""
        data = self.render()

        html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Performance Dashboard</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            margin: 0;
            padding: 20px;
            background: {self.config.palette.background};
            color: {self.config.palette.text};
        }}
        .dashboard {{ max-width: 1400px; margin: 0 auto; }}
        .dashboard-title {{
            font-size: 28px;
            font-weight: 600;
            margin-bottom: 24px;
            padding-bottom: 12px;
            border-bottom: 2px solid {self.config.palette.primary};
        }}
        .summary-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 16px;
            margin-bottom: 32px;
        }}
        .summary-card {{
            background: #f8f9fa;
            border-radius: 8px;
            padding: 20px;
            border-left: 4px solid {self.config.palette.primary};
        }}
        .summary-card h3 {{
            margin: 0 0 16px 0;
            font-size: 14px;
            text-transform: uppercase;
            color: #666;
            letter-spacing: 0.5px;
        }}
        .metric {{ display: flex; justify-content: space-between; margin: 8px 0; }}
        .metric-label {{ color: #555; }}
        .metric-value {{ font-weight: 600; }}
        .positive {{ color: {self.config.palette.positive}; }}
        .negative {{ color: {self.config.palette.negative}; }}
        .charts-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(500px, 1fr));
            gap: 24px;
        }}
        .chart-card {{
            background: #fff;
            border-radius: 8px;
            padding: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}
        .chart-title {{
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 16px;
            color: {self.config.palette.text};
        }}
        .timestamp {{
            text-align: center;
            color: #999;
            font-size: 12px;
            margin-top: 32px;
        }}
    </style>
</head>
<body>
    <div class="dashboard">
        <div class="dashboard-title">Performance Dashboard</div>

        <div class="summary-grid">
            <div class="summary-card">
                <h3>Performance</h3>
                {self._generate_metrics_html(data['summary']['performance'])}
            </div>
            <div class="summary-card">
                <h3>Risk Metrics</h3>
                {self._generate_metrics_html(data['summary']['risk'])}
            </div>
            <div class="summary-card">
                <h3>Trade Statistics</h3>
                {self._generate_metrics_html(data['summary']['trades'])}
            </div>
        </div>

        <div class="charts-grid">
            {self._generate_charts_html(data['charts'])}
        </div>

        <div class="timestamp">Generated: {data['generated_at']}</div>
    </div>
</body>
</html>"""
        return html

    def _generate_metrics_html(self, metrics: dict[str, Any]) -> str:
        """Generate HTML for metrics."""
        html = ""
        for key, value in metrics.items():
            label = key.replace("_", " ").title()
            if isinstance(value, float):
                value_class = (
                    "positive" if value > 0 else "negative" if value < 0 else ""
                )
                value_str = f"{value:.2f}"
                if "pct" in key.lower() or "rate" in key.lower():
                    value_str += "%"
            else:
                value_class = ""
                value_str = str(value)
            html += f'<div class="metric"><span class="metric-label">{label}</span><span class="metric-value {value_class}">{value_str}</span></div>'
        return html

    def _generate_charts_html(self, charts: list[dict[str, Any]]) -> str:
        """Generate HTML for charts."""
        html = ""
        for chart in charts:
            title = chart.get("title", "Chart")
            stats = chart.get("statistics", {})
            html += f"""
            <div class="chart-card">
                <div class="chart-title">{title}</div>
                {self._generate_metrics_html(stats) if stats else '<p>No data available</p>'}
            </div>"""
        return html


class BacktestVisualizer:
    """Main visualizer class for creating backtest charts."""

    def __init__(self, config: ChartConfig | None = None):
        self.config = config or ChartConfig()

    def create_equity_curve(self, data: BacktestData) -> EquityCurveChart:
        """Create equity curve chart."""
        return EquityCurveChart(self.config).set_data(data)

    def create_drawdown_chart(self, data: BacktestData) -> DrawdownChart:
        """Create drawdown chart."""
        return DrawdownChart(self.config).set_data(data)

    def create_trade_chart(self, data: BacktestData) -> TradeChart:
        """Create trade visualization chart."""
        return TradeChart(self.config).set_data(data)

    def create_return_heatmap(self, data: BacktestData) -> ReturnHeatmap:
        """Create return heatmap."""
        return ReturnHeatmap(self.config).set_data(data)

    def create_distribution_chart(self, data: BacktestData) -> TradeDistributionChart:
        """Create trade distribution chart."""
        return TradeDistributionChart(self.config).set_data(data)

    def create_monthly_returns(self, data: BacktestData) -> MonthlyReturnsChart:
        """Create monthly returns chart."""
        return MonthlyReturnsChart(self.config).set_data(data)

    def create_dashboard(self, data: BacktestData) -> PerformanceDashboard:
        """Create complete performance dashboard."""
        return PerformanceDashboard(self.config).set_data(data)

    @staticmethod
    def from_backtest_result(result: Any) -> BacktestData:
        """Convert BacktestResult to BacktestData for visualization."""
        # Handle different result formats
        trades = []

        if hasattr(result, "trades"):
            for t in result.trades:
                trade = TradeData(
                    entry_time=t.entry_time
                    if hasattr(t, "entry_time")
                    else datetime.now(),
                    exit_time=t.exit_time
                    if hasattr(t, "exit_time")
                    else datetime.now(),
                    entry_price=t.entry_price if hasattr(t, "entry_price") else 0,
                    exit_price=t.exit_price if hasattr(t, "exit_price") else 0,
                    pnl=t.pnl if hasattr(t, "pnl") else 0,
                    return_pct=t.return_pct if hasattr(t, "return_pct") else 0,
                    trade_type=t.trade_type.value
                    if hasattr(t, "trade_type")
                    else "LONG",
                    quantity=t.quantity if hasattr(t, "quantity") else 1,
                    exit_reason=t.exit_reason.value
                    if hasattr(t, "exit_reason")
                    else "signal",
                    bars_held=t.bars_held if hasattr(t, "bars_held") else 0,
                )
                trades.append(trade)

        # Get equity curve
        if hasattr(result, "equity_curve"):
            if isinstance(result.equity_curve, pd.Series):
                equity = result.equity_curve
            else:
                equity = pd.Series(result.equity_curve)
        else:
            equity = pd.Series([100000])

        # Get drawdown curve
        drawdown = None
        if hasattr(result, "drawdown_curve"):
            if isinstance(result.drawdown_curve, pd.Series):
                drawdown = result.drawdown_curve
            else:
                drawdown = pd.Series(result.drawdown_curve)

        return BacktestData(
            equity_curve=equity,
            drawdown_curve=drawdown,
            trades=trades,
            initial_capital=result.initial_capital
            if hasattr(result, "initial_capital")
            else 100000,
            final_capital=result.final_capital
            if hasattr(result, "final_capital")
            else equity.iloc[-1]
            if len(equity) > 0
            else 100000,
        )


def export_chart(
    chart: ChartBase, format: ChartFormat = ChartFormat.JSON
) -> str | bytes:
    """Export chart to specified format."""
    if format == ChartFormat.JSON:
        return chart.to_json()
    elif format == ChartFormat.HTML:
        return chart.to_html()
    else:
        # For PNG, SVG, PDF - return JSON with note about matplotlib requirement
        data = chart.render()
        data["export_note"] = (
            f"Full {format.value.upper()} export requires matplotlib. Install with: pip install matplotlib"
        )
        return json.dumps(data, indent=2, default=str)


def create_report(
    data: BacktestData,
    title: str = "Backtest Report",
    config: ChartConfig | None = None,
) -> str:
    """Create a complete HTML report."""
    cfg = config or ChartConfig()
    dashboard = PerformanceDashboard(cfg).set_data(data)
    return dashboard.to_html()
