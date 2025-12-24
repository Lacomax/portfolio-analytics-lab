"""
Reporting Engine for Generating Trading Reports.

Features:
- Multiple report formats (HTML, JSON, Markdown, Text)
- Performance reports with key metrics
- Trade analysis reports
- Risk reports
- Custom report templates
- Scheduled report generation
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Any, Callable, Union
import numpy as np
from collections import defaultdict
import json


class ReportFormat(Enum):
    """Output formats for reports."""
    JSON = "json"
    MARKDOWN = "markdown"
    TEXT = "text"
    HTML = "html"
    CSV = "csv"


@dataclass
class ReportSection:
    """A section of a report."""
    title: str
    content: Dict[str, Any]
    subsections: List["ReportSection"] = field(default_factory=list)
    charts: List[Dict] = field(default_factory=list)
    tables: List[Dict] = field(default_factory=list)
    order: int = 0

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "title": self.title,
            "content": self.content,
            "subsections": [s.to_dict() for s in self.subsections],
            "charts": self.charts,
            "tables": self.tables,
        }


@dataclass
class Report:
    """A complete report."""
    title: str
    report_type: str
    generated_at: datetime = field(default_factory=datetime.now)
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    sections: List[ReportSection] = field(default_factory=list)
    metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "title": self.title,
            "report_type": self.report_type,
            "generated_at": self.generated_at.isoformat(),
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "sections": [s.to_dict() for s in self.sections],
            "metadata": self.metadata,
        }

    def add_section(self, section: ReportSection):
        """Add a section to the report."""
        self.sections.append(section)
        self.sections.sort(key=lambda s: s.order)


@dataclass
class PerformanceReport:
    """Performance metrics report."""
    total_return: float
    total_return_pct: float
    annualized_return: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown: float
    max_drawdown_pct: float
    volatility: float
    win_rate: float
    profit_factor: float
    avg_trade_return: float
    best_month: float
    worst_month: float
    positive_months: int
    negative_months: int
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "returns": {
                "total_return": round(self.total_return, 2),
                "total_return_pct": round(self.total_return_pct, 4),
                "annualized_return": round(self.annualized_return, 4),
            },
            "risk_adjusted": {
                "sharpe_ratio": round(self.sharpe_ratio, 4),
                "sortino_ratio": round(self.sortino_ratio, 4),
                "calmar_ratio": round(self.calmar_ratio, 4),
            },
            "risk": {
                "max_drawdown": round(self.max_drawdown, 2),
                "max_drawdown_pct": round(self.max_drawdown_pct, 4),
                "volatility": round(self.volatility, 4),
            },
            "trading": {
                "win_rate": round(self.win_rate, 4),
                "profit_factor": round(self.profit_factor, 4),
                "avg_trade_return": round(self.avg_trade_return, 4),
            },
            "monthly": {
                "best_month": round(self.best_month, 4),
                "worst_month": round(self.worst_month, 4),
                "positive_months": self.positive_months,
                "negative_months": self.negative_months,
            },
        }


@dataclass
class TradeReport:
    """Trade analysis report."""
    num_trades: int
    winning_trades: int
    losing_trades: int
    avg_win: float
    avg_loss: float
    largest_win: float
    largest_loss: float
    avg_holding_time: float
    avg_bars_held: float
    trades_by_symbol: Dict[str, int]
    trades_by_side: Dict[str, int]
    trades_by_month: Dict[str, int]
    win_streak: int
    loss_streak: int
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "overview": {
                "num_trades": self.num_trades,
                "winning_trades": self.winning_trades,
                "losing_trades": self.losing_trades,
                "win_rate": round(self.winning_trades / self.num_trades, 4) if self.num_trades > 0 else 0,
            },
            "pnl": {
                "avg_win": round(self.avg_win, 2),
                "avg_loss": round(self.avg_loss, 2),
                "largest_win": round(self.largest_win, 2),
                "largest_loss": round(self.largest_loss, 2),
            },
            "timing": {
                "avg_holding_time": round(self.avg_holding_time, 2),
                "avg_bars_held": round(self.avg_bars_held, 2),
            },
            "breakdown": {
                "by_symbol": self.trades_by_symbol,
                "by_side": self.trades_by_side,
                "by_month": self.trades_by_month,
            },
            "streaks": {
                "win_streak": self.win_streak,
                "loss_streak": self.loss_streak,
            },
        }


@dataclass
class RiskReport:
    """Risk analysis report."""
    current_var: float  # Value at Risk
    current_cvar: float  # Conditional VaR
    beta: float
    correlation_to_benchmark: float
    max_position_size: float
    avg_position_size: float
    concentration: float  # HHI index
    sector_exposure: Dict[str, float]
    drawdown_periods: List[Dict]
    risk_per_trade: float
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "var_analysis": {
                "var_95": round(self.current_var, 2),
                "cvar_95": round(self.current_cvar, 2),
            },
            "market_risk": {
                "beta": round(self.beta, 4),
                "correlation": round(self.correlation_to_benchmark, 4),
            },
            "position_risk": {
                "max_position_size": round(self.max_position_size, 4),
                "avg_position_size": round(self.avg_position_size, 4),
                "concentration": round(self.concentration, 4),
            },
            "sector_exposure": self.sector_exposure,
            "drawdown_periods": self.drawdown_periods[:5],  # Top 5
            "risk_per_trade": round(self.risk_per_trade, 4),
        }


@dataclass
class ReportConfig:
    """Reporting configuration."""
    default_format: ReportFormat = ReportFormat.JSON
    include_charts: bool = True
    include_tables: bool = True
    decimal_places: int = 4
    date_format: str = "%Y-%m-%d"
    currency: str = "USD"
    benchmark: str = "SPY"


class ReportingEngine:
    """
    Reporting engine for generating trading reports.

    Generates various report types in multiple formats.
    """

    def __init__(
        self,
        config: Optional[ReportConfig] = None,
    ):
        """
        Initialize the reporting engine.

        Args:
            config: Report configuration
        """
        self._config = config or ReportConfig()
        self._report_history: List[Report] = []
        self._custom_sections: Dict[str, Callable] = {}
        self._formatters: Dict[ReportFormat, Callable] = {
            ReportFormat.JSON: self._format_json,
            ReportFormat.MARKDOWN: self._format_markdown,
            ReportFormat.TEXT: self._format_text,
            ReportFormat.HTML: self._format_html,
            ReportFormat.CSV: self._format_csv,
        }

    def register_custom_section(self, name: str, generator: Callable):
        """Register a custom section generator."""
        self._custom_sections[name] = generator

    def unregister_custom_section(self, name: str):
        """Unregister a custom section."""
        self._custom_sections.pop(name, None)

    def generate_performance_report(
        self,
        equity_curve: List[float],
        trades: List[Dict],
        period_start: Optional[datetime] = None,
        period_end: Optional[datetime] = None,
    ) -> PerformanceReport:
        """
        Generate a performance report.

        Args:
            equity_curve: List of equity values
            trades: List of trade dictionaries
            period_start: Start of period
            period_end: End of period

        Returns:
            PerformanceReport
        """
        if len(equity_curve) < 2:
            return self._empty_performance_report()

        equity = np.array(equity_curve)
        returns = np.diff(equity) / equity[:-1]

        # Calculate metrics
        total_return = equity[-1] - equity[0]
        total_return_pct = total_return / equity[0] if equity[0] > 0 else 0

        # Annualized return (assuming daily data)
        n_periods = len(returns)
        annualized_return = (1 + total_return_pct) ** (252 / n_periods) - 1 if n_periods > 0 else 0

        # Volatility
        volatility = np.std(returns) * np.sqrt(252) if len(returns) > 0 else 0

        # Sharpe ratio
        rf = 0.02 / 252  # Daily risk-free rate
        excess_returns = returns - rf
        sharpe = np.mean(excess_returns) / np.std(returns) * np.sqrt(252) if np.std(returns) > 0 else 0

        # Sortino ratio
        downside = returns[returns < 0]
        downside_std = np.std(downside) if len(downside) > 0 else 0.0001
        sortino = np.mean(excess_returns) / downside_std * np.sqrt(252) if downside_std > 0 else 0

        # Drawdown
        peak = np.maximum.accumulate(equity)
        drawdown = equity - peak
        drawdown_pct = drawdown / peak

        max_dd = np.min(drawdown)
        max_dd_pct = np.min(drawdown_pct)

        # Calmar ratio
        calmar = annualized_return / abs(max_dd_pct) if max_dd_pct != 0 else 0

        # Trade metrics
        if trades:
            winning = [t for t in trades if t.get("pnl", 0) > 0]
            losing = [t for t in trades if t.get("pnl", 0) <= 0]

            win_rate = len(winning) / len(trades) if trades else 0

            gross_profit = sum(t.get("pnl", 0) for t in winning)
            gross_loss = abs(sum(t.get("pnl", 0) for t in losing))
            profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

            avg_trade = np.mean([t.get("pnl", 0) for t in trades]) if trades else 0
        else:
            win_rate = 0
            profit_factor = 0
            avg_trade = 0

        # Monthly returns
        monthly_returns = self._calculate_monthly_returns(returns)
        positive_months = sum(1 for r in monthly_returns if r > 0)
        negative_months = sum(1 for r in monthly_returns if r <= 0)
        best_month = max(monthly_returns) if monthly_returns else 0
        worst_month = min(monthly_returns) if monthly_returns else 0

        return PerformanceReport(
            total_return=float(total_return),
            total_return_pct=float(total_return_pct),
            annualized_return=float(annualized_return),
            sharpe_ratio=float(sharpe),
            sortino_ratio=float(sortino),
            calmar_ratio=float(calmar),
            max_drawdown=float(max_dd),
            max_drawdown_pct=float(max_dd_pct),
            volatility=float(volatility),
            win_rate=float(win_rate),
            profit_factor=float(profit_factor),
            avg_trade_return=float(avg_trade),
            best_month=float(best_month),
            worst_month=float(worst_month),
            positive_months=positive_months,
            negative_months=negative_months,
        )

    def _empty_performance_report(self) -> PerformanceReport:
        """Create empty performance report."""
        return PerformanceReport(
            total_return=0,
            total_return_pct=0,
            annualized_return=0,
            sharpe_ratio=0,
            sortino_ratio=0,
            calmar_ratio=0,
            max_drawdown=0,
            max_drawdown_pct=0,
            volatility=0,
            win_rate=0,
            profit_factor=0,
            avg_trade_return=0,
            best_month=0,
            worst_month=0,
            positive_months=0,
            negative_months=0,
        )

    def _calculate_monthly_returns(self, daily_returns: np.ndarray) -> List[float]:
        """Calculate monthly returns from daily returns."""
        if len(daily_returns) < 21:
            return [float(np.prod(1 + daily_returns) - 1)] if len(daily_returns) > 0 else []

        monthly = []
        for i in range(0, len(daily_returns), 21):
            month_returns = daily_returns[i:i+21]
            if len(month_returns) > 0:
                monthly.append(float(np.prod(1 + month_returns) - 1))

        return monthly

    def generate_trade_report(
        self,
        trades: List[Dict],
    ) -> TradeReport:
        """
        Generate a trade analysis report.

        Args:
            trades: List of trade dictionaries

        Returns:
            TradeReport
        """
        if not trades:
            return self._empty_trade_report()

        winning = [t for t in trades if t.get("pnl", 0) > 0]
        losing = [t for t in trades if t.get("pnl", 0) <= 0]

        # Basic stats
        num_trades = len(trades)
        num_winning = len(winning)
        num_losing = len(losing)

        avg_win = np.mean([t.get("pnl", 0) for t in winning]) if winning else 0
        avg_loss = np.mean([t.get("pnl", 0) for t in losing]) if losing else 0
        largest_win = max([t.get("pnl", 0) for t in trades]) if trades else 0
        largest_loss = min([t.get("pnl", 0) for t in trades]) if trades else 0

        # Holding time
        holding_times = [t.get("holding_bars", 0) for t in trades]
        avg_holding = np.mean(holding_times) if holding_times else 0

        # Breakdown by symbol
        by_symbol = defaultdict(int)
        for t in trades:
            by_symbol[t.get("symbol", "unknown")] += 1

        # Breakdown by side
        by_side = defaultdict(int)
        for t in trades:
            by_side[t.get("side", "unknown")] += 1

        # Breakdown by month
        by_month = defaultdict(int)
        for t in trades:
            if "entry_time" in t:
                if isinstance(t["entry_time"], str):
                    month = t["entry_time"][:7]
                else:
                    month = t["entry_time"].strftime("%Y-%m")
                by_month[month] += 1

        # Calculate streaks
        win_streak, loss_streak = self._calculate_streaks(trades)

        return TradeReport(
            num_trades=num_trades,
            winning_trades=num_winning,
            losing_trades=num_losing,
            avg_win=float(avg_win),
            avg_loss=float(avg_loss),
            largest_win=float(largest_win),
            largest_loss=float(largest_loss),
            avg_holding_time=float(avg_holding),
            avg_bars_held=float(avg_holding),
            trades_by_symbol=dict(by_symbol),
            trades_by_side=dict(by_side),
            trades_by_month=dict(by_month),
            win_streak=win_streak,
            loss_streak=loss_streak,
        )

    def _empty_trade_report(self) -> TradeReport:
        """Create empty trade report."""
        return TradeReport(
            num_trades=0,
            winning_trades=0,
            losing_trades=0,
            avg_win=0,
            avg_loss=0,
            largest_win=0,
            largest_loss=0,
            avg_holding_time=0,
            avg_bars_held=0,
            trades_by_symbol={},
            trades_by_side={},
            trades_by_month={},
            win_streak=0,
            loss_streak=0,
        )

    def _calculate_streaks(self, trades: List[Dict]) -> tuple:
        """Calculate win and loss streaks."""
        if not trades:
            return 0, 0

        max_win_streak = 0
        max_loss_streak = 0
        current_win_streak = 0
        current_loss_streak = 0

        for t in trades:
            if t.get("pnl", 0) > 0:
                current_win_streak += 1
                current_loss_streak = 0
                max_win_streak = max(max_win_streak, current_win_streak)
            else:
                current_loss_streak += 1
                current_win_streak = 0
                max_loss_streak = max(max_loss_streak, current_loss_streak)

        return max_win_streak, max_loss_streak

    def generate_risk_report(
        self,
        returns: List[float],
        positions: List[Dict],
        benchmark_returns: Optional[List[float]] = None,
    ) -> RiskReport:
        """
        Generate a risk analysis report.

        Args:
            returns: List of portfolio returns
            positions: List of position dictionaries
            benchmark_returns: Optional benchmark returns

        Returns:
            RiskReport
        """
        if not returns:
            return self._empty_risk_report()

        returns_arr = np.array(returns)

        # VaR and CVaR at 95%
        var_95 = np.percentile(returns_arr, 5)
        cvar_95 = np.mean(returns_arr[returns_arr <= var_95]) if any(returns_arr <= var_95) else var_95

        # Beta and correlation
        if benchmark_returns and len(benchmark_returns) == len(returns):
            bench = np.array(benchmark_returns)
            cov = np.cov(returns_arr, bench)[0, 1]
            var_bench = np.var(bench)
            beta = cov / var_bench if var_bench > 0 else 0
            correlation = np.corrcoef(returns_arr, bench)[0, 1]
        else:
            beta = 1.0
            correlation = 0.0

        # Position metrics
        if positions:
            sizes = [abs(p.get("value", 0)) for p in positions]
            total_value = sum(sizes)
            if total_value > 0:
                weights = [s / total_value for s in sizes]
                max_pos = max(weights)
                avg_pos = np.mean(weights)
                concentration = sum(w ** 2 for w in weights)  # HHI
            else:
                max_pos = 0
                avg_pos = 0
                concentration = 0

            # Sector exposure
            sector_exposure = defaultdict(float)
            for p in positions:
                sector = p.get("sector", "unknown")
                weight = abs(p.get("value", 0)) / total_value if total_value > 0 else 0
                sector_exposure[sector] += weight
        else:
            max_pos = 0
            avg_pos = 0
            concentration = 0
            sector_exposure = {}

        # Drawdown periods
        equity = np.cumprod(1 + returns_arr)
        peak = np.maximum.accumulate(equity)
        drawdown = (equity - peak) / peak
        drawdown_periods = self._identify_drawdown_periods(drawdown)

        # Risk per trade
        risk_per_trade = np.std(returns_arr) if len(returns_arr) > 0 else 0

        return RiskReport(
            current_var=float(var_95),
            current_cvar=float(cvar_95),
            beta=float(beta),
            correlation_to_benchmark=float(correlation) if not np.isnan(correlation) else 0,
            max_position_size=float(max_pos),
            avg_position_size=float(avg_pos),
            concentration=float(concentration),
            sector_exposure=dict(sector_exposure),
            drawdown_periods=drawdown_periods,
            risk_per_trade=float(risk_per_trade),
        )

    def _empty_risk_report(self) -> RiskReport:
        """Create empty risk report."""
        return RiskReport(
            current_var=0,
            current_cvar=0,
            beta=1,
            correlation_to_benchmark=0,
            max_position_size=0,
            avg_position_size=0,
            concentration=0,
            sector_exposure={},
            drawdown_periods=[],
            risk_per_trade=0,
        )

    def _identify_drawdown_periods(self, drawdown: np.ndarray) -> List[Dict]:
        """Identify drawdown periods."""
        periods = []
        in_drawdown = False
        start_idx = 0
        max_dd = 0

        for i, dd in enumerate(drawdown):
            if dd < 0 and not in_drawdown:
                in_drawdown = True
                start_idx = i
                max_dd = dd
            elif dd < 0 and in_drawdown:
                max_dd = min(max_dd, dd)
            elif dd >= 0 and in_drawdown:
                in_drawdown = False
                periods.append({
                    "start": start_idx,
                    "end": i,
                    "duration": i - start_idx,
                    "max_drawdown": float(max_dd),
                })

        # Sort by severity
        periods.sort(key=lambda x: x["max_drawdown"])

        return periods

    def create_full_report(
        self,
        title: str,
        equity_curve: List[float],
        trades: List[Dict],
        returns: Optional[List[float]] = None,
        positions: Optional[List[Dict]] = None,
        period_start: Optional[datetime] = None,
        period_end: Optional[datetime] = None,
    ) -> Report:
        """
        Create a comprehensive report with all sections.

        Args:
            title: Report title
            equity_curve: List of equity values
            trades: List of trade dictionaries
            returns: Optional returns series
            positions: Optional position list
            period_start: Start of period
            period_end: End of period

        Returns:
            Complete Report object
        """
        report = Report(
            title=title,
            report_type="comprehensive",
            period_start=period_start,
            period_end=period_end,
        )

        # Performance section
        perf = self.generate_performance_report(equity_curve, trades, period_start, period_end)
        report.add_section(ReportSection(
            title="Performance Summary",
            content=perf.to_dict(),
            order=1,
        ))

        # Trade analysis section
        trade_report = self.generate_trade_report(trades)
        report.add_section(ReportSection(
            title="Trade Analysis",
            content=trade_report.to_dict(),
            order=2,
        ))

        # Risk section
        if returns is None and len(equity_curve) > 1:
            returns = [
                (equity_curve[i] - equity_curve[i-1]) / equity_curve[i-1]
                for i in range(1, len(equity_curve))
            ]

        risk_report = self.generate_risk_report(returns or [], positions or [])
        report.add_section(ReportSection(
            title="Risk Analysis",
            content=risk_report.to_dict(),
            order=3,
        ))

        # Add custom sections
        for name, generator in self._custom_sections.items():
            try:
                content = generator(equity_curve, trades, returns, positions)
                report.add_section(ReportSection(
                    title=name,
                    content=content,
                    order=100,
                ))
            except Exception:
                pass

        self._report_history.append(report)

        return report

    def format_report(
        self,
        report: Report,
        format_type: Optional[ReportFormat] = None,
    ) -> str:
        """
        Format a report to string.

        Args:
            report: Report to format
            format_type: Output format

        Returns:
            Formatted string
        """
        format_type = format_type or self._config.default_format
        formatter = self._formatters.get(format_type, self._format_json)

        return formatter(report)

    def _format_json(self, report: Report) -> str:
        """Format as JSON."""
        return json.dumps(report.to_dict(), indent=2, default=str)

    def _format_markdown(self, report: Report) -> str:
        """Format as Markdown."""
        lines = [
            f"# {report.title}",
            "",
            f"*Generated: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}*",
            "",
        ]

        if report.period_start and report.period_end:
            lines.append(f"**Period:** {report.period_start.strftime('%Y-%m-%d')} to {report.period_end.strftime('%Y-%m-%d')}")
            lines.append("")

        for section in report.sections:
            lines.append(f"## {section.title}")
            lines.append("")
            lines.extend(self._format_dict_markdown(section.content))
            lines.append("")

        return "\n".join(lines)

    def _format_dict_markdown(self, d: Dict, indent: int = 0) -> List[str]:
        """Format dictionary as markdown."""
        lines = []
        prefix = "  " * indent

        for key, value in d.items():
            if isinstance(value, dict):
                lines.append(f"{prefix}### {key.replace('_', ' ').title()}")
                lines.extend(self._format_dict_markdown(value, indent + 1))
            elif isinstance(value, list):
                lines.append(f"{prefix}- **{key.replace('_', ' ').title()}:** {len(value)} items")
            else:
                lines.append(f"{prefix}- **{key.replace('_', ' ').title()}:** {value}")

        return lines

    def _format_text(self, report: Report) -> str:
        """Format as plain text."""
        lines = [
            "=" * 60,
            report.title.center(60),
            "=" * 60,
            "",
            f"Generated: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}",
        ]

        if report.period_start and report.period_end:
            lines.append(f"Period: {report.period_start.strftime('%Y-%m-%d')} to {report.period_end.strftime('%Y-%m-%d')}")

        lines.append("")

        for section in report.sections:
            lines.append("-" * 60)
            lines.append(section.title)
            lines.append("-" * 60)
            lines.extend(self._format_dict_text(section.content))
            lines.append("")

        return "\n".join(lines)

    def _format_dict_text(self, d: Dict, indent: int = 0) -> List[str]:
        """Format dictionary as text."""
        lines = []
        prefix = "  " * indent

        for key, value in d.items():
            if isinstance(value, dict):
                lines.append(f"{prefix}{key.replace('_', ' ').title()}:")
                lines.extend(self._format_dict_text(value, indent + 1))
            elif isinstance(value, list):
                lines.append(f"{prefix}{key.replace('_', ' ').title()}: {len(value)} items")
            else:
                lines.append(f"{prefix}{key.replace('_', ' ').title()}: {value}")

        return lines

    def _format_html(self, report: Report) -> str:
        """Format as HTML."""
        html = [
            "<!DOCTYPE html>",
            "<html>",
            "<head>",
            f"<title>{report.title}</title>",
            "<style>",
            "body { font-family: Arial, sans-serif; margin: 20px; }",
            "h1 { color: #333; }",
            "h2 { color: #666; border-bottom: 1px solid #ddd; }",
            "table { border-collapse: collapse; width: 100%; margin: 10px 0; }",
            "th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }",
            "th { background-color: #f4f4f4; }",
            ".metric { display: inline-block; margin: 10px; padding: 10px; background: #f9f9f9; }",
            "</style>",
            "</head>",
            "<body>",
            f"<h1>{report.title}</h1>",
            f"<p><em>Generated: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}</em></p>",
        ]

        if report.period_start and report.period_end:
            html.append(f"<p><strong>Period:</strong> {report.period_start.strftime('%Y-%m-%d')} to {report.period_end.strftime('%Y-%m-%d')}</p>")

        for section in report.sections:
            html.append(f"<h2>{section.title}</h2>")
            html.extend(self._format_dict_html(section.content))

        html.extend(["</body>", "</html>"])

        return "\n".join(html)

    def _format_dict_html(self, d: Dict) -> List[str]:
        """Format dictionary as HTML."""
        html = ["<table>"]

        for key, value in d.items():
            if isinstance(value, dict):
                html.append(f"<tr><th colspan='2'>{key.replace('_', ' ').title()}</th></tr>")
                for k, v in value.items():
                    html.append(f"<tr><td>{k.replace('_', ' ').title()}</td><td>{v}</td></tr>")
            else:
                html.append(f"<tr><td>{key.replace('_', ' ').title()}</td><td>{value}</td></tr>")

        html.append("</table>")
        return html

    def _format_csv(self, report: Report) -> str:
        """Format as CSV."""
        rows = [["Section", "Category", "Metric", "Value"]]

        for section in report.sections:
            self._flatten_dict_csv(section.title, "", section.content, rows)

        return "\n".join([",".join(str(c) for c in row) for row in rows])

    def _flatten_dict_csv(
        self,
        section: str,
        category: str,
        d: Dict,
        rows: List[List],
    ):
        """Flatten dictionary for CSV."""
        for key, value in d.items():
            if isinstance(value, dict):
                self._flatten_dict_csv(section, key, value, rows)
            elif not isinstance(value, list):
                rows.append([section, category, key, value])

    def get_report_history(self, limit: int = 10) -> List[Report]:
        """Get recent reports."""
        return self._report_history[-limit:]

    def clear_history(self):
        """Clear report history."""
        self._report_history.clear()

    def summary(self) -> Dict:
        """Get engine summary."""
        return {
            "config": {
                "default_format": self._config.default_format.value,
                "include_charts": self._config.include_charts,
                "currency": self._config.currency,
            },
            "custom_sections": list(self._custom_sections.keys()),
            "reports_generated": len(self._report_history),
        }
