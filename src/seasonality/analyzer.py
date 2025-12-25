"""
Seasonality Analyzer
====================
Comprehensive seasonal pattern detection for trading.

Features:
- Day-of-week analysis
- Month-of-year analysis
- Intraday patterns
- Holiday and special date effects
- Statistical significance testing
"""

from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd
from scipy import stats


class DayOfWeek(Enum):
    """Days of the week."""
    MONDAY = 0
    TUESDAY = 1
    WEDNESDAY = 2
    THURSDAY = 3
    FRIDAY = 4
    SATURDAY = 5
    SUNDAY = 6


class Month(Enum):
    """Months of the year."""
    JANUARY = 1
    FEBRUARY = 2
    MARCH = 3
    APRIL = 4
    MAY = 5
    JUNE = 6
    JULY = 7
    AUGUST = 8
    SEPTEMBER = 9
    OCTOBER = 10
    NOVEMBER = 11
    DECEMBER = 12


@dataclass
class DayOfWeekPattern:
    """Day-of-week return pattern."""
    day: DayOfWeek
    mean_return: float
    std_return: float
    win_rate: float
    sample_size: int
    t_statistic: float
    p_value: float
    is_significant: bool

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'day': self.day.name,
            'mean_return': round(self.mean_return * 100, 4),
            'std_return': round(self.std_return * 100, 4),
            'win_rate': round(self.win_rate * 100, 2),
            'sample_size': self.sample_size,
            't_statistic': round(self.t_statistic, 4),
            'p_value': round(self.p_value, 4),
            'is_significant': self.is_significant,
        }


@dataclass
class MonthOfYearPattern:
    """Month-of-year return pattern."""
    month: Month
    mean_return: float
    std_return: float
    win_rate: float
    sample_size: int
    t_statistic: float
    p_value: float
    is_significant: bool

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'month': self.month.name,
            'mean_return': round(self.mean_return * 100, 4),
            'std_return': round(self.std_return * 100, 4),
            'win_rate': round(self.win_rate * 100, 2),
            'sample_size': self.sample_size,
            't_statistic': round(self.t_statistic, 4),
            'p_value': round(self.p_value, 4),
            'is_significant': self.is_significant,
        }


@dataclass
class IntradayPattern:
    """Intraday time-of-day pattern."""
    hour: int
    mean_return: float
    std_return: float
    win_rate: float
    sample_size: int
    relative_volume: float  # Relative to average
    volatility_ratio: float  # Relative to average

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'hour': self.hour,
            'mean_return': round(self.mean_return * 100, 6),
            'std_return': round(self.std_return * 100, 4),
            'win_rate': round(self.win_rate * 100, 2),
            'sample_size': self.sample_size,
            'relative_volume': round(self.relative_volume, 2),
            'volatility_ratio': round(self.volatility_ratio, 2),
        }


@dataclass
class HolidayEffect:
    """Effect around holidays."""
    holiday_name: str
    pre_holiday_return: float
    post_holiday_return: float
    pre_sample_size: int
    post_sample_size: int
    pre_significant: bool
    post_significant: bool

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'holiday': self.holiday_name,
            'pre_holiday_return': round(self.pre_holiday_return * 100, 4),
            'post_holiday_return': round(self.post_holiday_return * 100, 4),
            'pre_sample_size': self.pre_sample_size,
            'post_sample_size': self.post_sample_size,
            'pre_significant': self.pre_significant,
            'post_significant': self.post_significant,
        }


@dataclass
class TurnOfMonthEffect:
    """Turn-of-month effect analysis."""
    last_n_days_return: float
    first_n_days_return: float
    mid_month_return: float
    last_days_sample: int
    first_days_sample: int
    is_significant: bool
    optimal_window: int  # Best number of days around turn

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'last_n_days_return': round(self.last_n_days_return * 100, 4),
            'first_n_days_return': round(self.first_n_days_return * 100, 4),
            'mid_month_return': round(self.mid_month_return * 100, 4),
            'combined_tom_return': round((self.last_n_days_return + self.first_n_days_return) * 100, 4),
            'is_significant': self.is_significant,
            'optimal_window': self.optimal_window,
        }


@dataclass
class SeasonalStrategy:
    """Seasonal trading strategy based on detected patterns."""
    name: str
    description: str
    expected_return: float
    win_rate: float
    trades_per_year: int
    active_days: List[str]  # Which days/months to trade
    signal_type: str  # 'long', 'short', 'both'

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'name': self.name,
            'description': self.description,
            'expected_return': round(self.expected_return * 100, 2),
            'win_rate': round(self.win_rate * 100, 2),
            'trades_per_year': self.trades_per_year,
            'active_days': self.active_days,
            'signal_type': self.signal_type,
        }


@dataclass
class SeasonalityReport:
    """Complete seasonality analysis report."""
    symbol: str
    analysis_period: Tuple[datetime, datetime]
    day_of_week_patterns: List[DayOfWeekPattern]
    month_of_year_patterns: List[MonthOfYearPattern]
    intraday_patterns: List[IntradayPattern]
    holiday_effects: List[HolidayEffect]
    turn_of_month: Optional[TurnOfMonthEffect]
    strategies: List[SeasonalStrategy]
    strongest_patterns: List[str]

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            'symbol': self.symbol,
            'analysis_start': self.analysis_period[0].isoformat(),
            'analysis_end': self.analysis_period[1].isoformat(),
            'day_of_week': [p.to_dict() for p in self.day_of_week_patterns],
            'month_of_year': [p.to_dict() for p in self.month_of_year_patterns],
            'intraday': [p.to_dict() for p in self.intraday_patterns],
            'holidays': [h.to_dict() for h in self.holiday_effects],
            'turn_of_month': self.turn_of_month.to_dict() if self.turn_of_month else None,
            'strategies': [s.to_dict() for s in self.strategies],
            'strongest_patterns': self.strongest_patterns,
        }


class SeasonalityAnalyzer:
    """
    Analyze seasonal patterns in financial data.

    Detects:
    - Day-of-week effects (Monday effect, Friday effect)
    - Month-of-year effects (January effect, Sell in May)
    - Intraday patterns (opening hour, closing hour)
    - Holiday effects (pre/post holiday returns)
    - Turn-of-month effects
    """

    # US Market Holidays (fixed dates and typical market closures)
    US_HOLIDAYS = {
        'New Year': (1, 1),
        'MLK Day': (1, 15),  # 3rd Monday approx
        'Presidents Day': (2, 15),  # 3rd Monday approx
        'Memorial Day': (5, 25),  # Last Monday approx
        'Independence Day': (7, 4),
        'Labor Day': (9, 1),  # 1st Monday approx
        'Thanksgiving': (11, 25),  # 4th Thursday approx
        'Christmas': (12, 25),
    }

    def __init__(self, significance_level: float = 0.05):
        """
        Initialize analyzer.

        Args:
            significance_level: P-value threshold for significance
        """
        self.significance_level = significance_level

    def calculate_returns(
        self,
        prices: pd.Series,
        method: str = "log"
    ) -> pd.Series:
        """Calculate returns from price series."""
        if method == "log":
            returns = np.log(prices / prices.shift(1))
        else:
            returns = prices.pct_change()
        return returns.dropna()

    def analyze_day_of_week(
        self,
        returns: pd.Series
    ) -> List[DayOfWeekPattern]:
        """
        Analyze day-of-week patterns.

        Args:
            returns: Series of returns with DatetimeIndex

        Returns:
            List of DayOfWeekPattern for each day
        """
        if not isinstance(returns.index, pd.DatetimeIndex):
            returns.index = pd.to_datetime(returns.index)

        patterns = []
        overall_mean = returns.mean()
        overall_std = returns.std()

        for day in DayOfWeek:
            if day.value >= 5:  # Skip weekend
                continue

            day_returns = returns[returns.index.dayofweek == day.value]

            if len(day_returns) < 10:
                continue

            mean_ret = day_returns.mean()
            std_ret = day_returns.std()
            win_rate = (day_returns > 0).mean()

            # T-test against zero
            t_stat, p_val = stats.ttest_1samp(day_returns, 0)

            patterns.append(DayOfWeekPattern(
                day=day,
                mean_return=float(mean_ret),
                std_return=float(std_ret),
                win_rate=float(win_rate),
                sample_size=len(day_returns),
                t_statistic=float(t_stat),
                p_value=float(p_val),
                is_significant=p_val < self.significance_level,
            ))

        return patterns

    def analyze_month_of_year(
        self,
        returns: pd.Series
    ) -> List[MonthOfYearPattern]:
        """
        Analyze month-of-year patterns.

        Args:
            returns: Series of returns with DatetimeIndex

        Returns:
            List of MonthOfYearPattern for each month
        """
        if not isinstance(returns.index, pd.DatetimeIndex):
            returns.index = pd.to_datetime(returns.index)

        # Aggregate to monthly returns
        monthly_returns = returns.resample('ME').sum()

        patterns = []

        for month in Month:
            month_data = monthly_returns[monthly_returns.index.month == month.value]

            if len(month_data) < 3:  # Need at least 3 samples for meaningful statistics
                continue

            mean_ret = month_data.mean()
            std_ret = month_data.std()
            win_rate = (month_data > 0).mean()

            # T-test against zero
            t_stat, p_val = stats.ttest_1samp(month_data, 0)

            patterns.append(MonthOfYearPattern(
                month=month,
                mean_return=float(mean_ret),
                std_return=float(std_ret),
                win_rate=float(win_rate),
                sample_size=len(month_data),
                t_statistic=float(t_stat),
                p_value=float(p_val),
                is_significant=p_val < self.significance_level,
            ))

        return patterns

    def analyze_intraday(
        self,
        returns: pd.Series,
        volume: Optional[pd.Series] = None
    ) -> List[IntradayPattern]:
        """
        Analyze intraday patterns by hour.

        Args:
            returns: Series of returns with DatetimeIndex (intraday)
            volume: Optional volume series

        Returns:
            List of IntradayPattern for each hour
        """
        if not isinstance(returns.index, pd.DatetimeIndex):
            returns.index = pd.to_datetime(returns.index)

        patterns = []
        avg_volatility = returns.std()
        avg_volume = volume.mean() if volume is not None else 1.0

        for hour in range(24):
            hour_returns = returns[returns.index.hour == hour]

            if len(hour_returns) < 10:
                continue

            mean_ret = hour_returns.mean()
            std_ret = hour_returns.std()
            win_rate = (hour_returns > 0).mean()

            # Relative volume
            if volume is not None:
                hour_volume = volume[volume.index.hour == hour]
                rel_volume = hour_volume.mean() / avg_volume if avg_volume > 0 else 1.0
            else:
                rel_volume = 1.0

            # Volatility ratio
            vol_ratio = std_ret / avg_volatility if avg_volatility > 0 else 1.0

            patterns.append(IntradayPattern(
                hour=hour,
                mean_return=float(mean_ret),
                std_return=float(std_ret),
                win_rate=float(win_rate),
                sample_size=len(hour_returns),
                relative_volume=float(rel_volume),
                volatility_ratio=float(vol_ratio),
            ))

        return patterns

    def analyze_holidays(
        self,
        returns: pd.Series,
        holidays: Optional[Dict[str, Tuple[int, int]]] = None
    ) -> List[HolidayEffect]:
        """
        Analyze pre/post holiday effects.

        Args:
            returns: Series of returns with DatetimeIndex
            holidays: Dict of holiday name to (month, day) tuples

        Returns:
            List of HolidayEffect
        """
        if not isinstance(returns.index, pd.DatetimeIndex):
            returns.index = pd.to_datetime(returns.index)

        holidays = holidays or self.US_HOLIDAYS
        effects = []

        for holiday_name, (month, day) in holidays.items():
            pre_returns = []
            post_returns = []

            # Find all instances of this holiday in the data
            for year in returns.index.year.unique():
                try:
                    holiday_date = datetime(year, month, day)

                    # Get trading day before holiday
                    pre_dates = returns.index[returns.index < holiday_date]
                    if len(pre_dates) > 0:
                        pre_date = pre_dates[-1]
                        if (holiday_date - pre_date).days <= 5:
                            pre_returns.append(returns.loc[pre_date])

                    # Get trading day after holiday
                    post_dates = returns.index[returns.index > holiday_date]
                    if len(post_dates) > 0:
                        post_date = post_dates[0]
                        if (post_date - holiday_date).days <= 5:
                            post_returns.append(returns.loc[post_date])
                except (ValueError, KeyError):
                    continue

            if len(pre_returns) < 3 or len(post_returns) < 3:
                continue

            pre_arr = np.array(pre_returns)
            post_arr = np.array(post_returns)

            _, pre_p = stats.ttest_1samp(pre_arr, 0)
            _, post_p = stats.ttest_1samp(post_arr, 0)

            effects.append(HolidayEffect(
                holiday_name=holiday_name,
                pre_holiday_return=float(np.mean(pre_arr)),
                post_holiday_return=float(np.mean(post_arr)),
                pre_sample_size=len(pre_arr),
                post_sample_size=len(post_arr),
                pre_significant=pre_p < self.significance_level,
                post_significant=post_p < self.significance_level,
            ))

        return effects

    def _calculate_tom_returns(
        self,
        returns: pd.Series,
        window: int
    ) -> Tuple[List[float], List[float], List[float]]:
        """Calculate turn-of-month returns for a given window."""
        last_days_returns = []
        first_days_returns = []
        mid_month_returns = []

        for year in returns.index.year.unique():
            for month in range(1, 13):
                # Get returns for this month
                mask = (returns.index.year == year) & (returns.index.month == month)
                month_returns = returns.loc[mask]

                if len(month_returns) < 10:
                    continue

                # Last N days of month
                last_n = month_returns.iloc[-window:]
                last_days_returns.extend(last_n.tolist())

                # First N days of month
                first_n = month_returns.iloc[:window]
                first_days_returns.extend(first_n.tolist())

                # Middle of month
                if len(month_returns) > 2 * window:
                    mid = month_returns.iloc[window:-window]
                    mid_month_returns.extend(mid.tolist())

        return last_days_returns, first_days_returns, mid_month_returns

    def analyze_turn_of_month(
        self,
        returns: pd.Series,
        window: int = 3
    ) -> TurnOfMonthEffect:
        """
        Analyze turn-of-month effect.

        Args:
            returns: Series of returns with DatetimeIndex
            window: Number of days around month turn to analyze

        Returns:
            TurnOfMonthEffect
        """
        if not isinstance(returns.index, pd.DatetimeIndex):
            returns.index = pd.to_datetime(returns.index)

        last_days_returns, first_days_returns, mid_month_returns = \
            self._calculate_tom_returns(returns, window)

        if not last_days_returns or not first_days_returns:
            return TurnOfMonthEffect(
                last_n_days_return=0,
                first_n_days_return=0,
                mid_month_return=0,
                last_days_sample=0,
                first_days_sample=0,
                is_significant=False,
                optimal_window=window,
            )

        last_arr = np.array(last_days_returns)
        first_arr = np.array(first_days_returns)
        mid_arr = np.array(mid_month_returns) if mid_month_returns else np.array([0])

        # Test if turn-of-month returns are different from mid-month
        tom_returns = np.concatenate([last_arr, first_arr])
        _, p_val = stats.ttest_ind(tom_returns, mid_arr)

        # Find optimal window (without recursion)
        best_window = window
        best_tom_return = np.mean(last_arr) + np.mean(first_arr)

        for w in [1, 2, 3, 4, 5]:
            if w == window:
                continue
            last_w, first_w, _ = self._calculate_tom_returns(returns, w)
            if last_w and first_w:
                combined = np.mean(last_w) + np.mean(first_w)
                if combined > best_tom_return:
                    best_tom_return = combined
                    best_window = w

        return TurnOfMonthEffect(
            last_n_days_return=float(np.mean(last_arr)),
            first_n_days_return=float(np.mean(first_arr)),
            mid_month_return=float(np.mean(mid_arr)),
            last_days_sample=len(last_arr),
            first_days_sample=len(first_arr),
            is_significant=p_val < self.significance_level,
            optimal_window=best_window,
        )

    def generate_strategies(
        self,
        day_patterns: List[DayOfWeekPattern],
        month_patterns: List[MonthOfYearPattern],
        tom_effect: Optional[TurnOfMonthEffect] = None
    ) -> List[SeasonalStrategy]:
        """
        Generate trading strategies from detected patterns.

        Args:
            day_patterns: Day-of-week patterns
            month_patterns: Month-of-year patterns
            tom_effect: Turn-of-month effect

        Returns:
            List of potential strategies
        """
        strategies = []

        # Day-of-week strategies
        best_days = [p for p in day_patterns if p.is_significant and p.mean_return > 0]
        worst_days = [p for p in day_patterns if p.is_significant and p.mean_return < 0]

        if best_days:
            best = max(best_days, key=lambda x: x.mean_return)
            strategies.append(SeasonalStrategy(
                name=f"Best Day: {best.day.name}",
                description=f"Go long on {best.day.name}s based on historical outperformance",
                expected_return=best.mean_return,
                win_rate=best.win_rate,
                trades_per_year=52,
                active_days=[best.day.name],
                signal_type="long",
            ))

        if worst_days:
            worst = min(worst_days, key=lambda x: x.mean_return)
            strategies.append(SeasonalStrategy(
                name=f"Avoid: {worst.day.name}",
                description=f"Short or avoid {worst.day.name}s based on historical underperformance",
                expected_return=-worst.mean_return,
                win_rate=1 - worst.win_rate,
                trades_per_year=52,
                active_days=[worst.day.name],
                signal_type="short",
            ))

        # Month-of-year strategies
        best_months = [p for p in month_patterns if p.is_significant and p.mean_return > 0]
        worst_months = [p for p in month_patterns if p.is_significant and p.mean_return < 0]

        if best_months:
            month_names = [m.month.name for m in best_months]
            avg_return = np.mean([m.mean_return for m in best_months])
            avg_win = np.mean([m.win_rate for m in best_months])

            strategies.append(SeasonalStrategy(
                name="Best Months Strategy",
                description=f"Long during historically strong months: {', '.join(month_names)}",
                expected_return=avg_return,
                win_rate=avg_win,
                trades_per_year=len(best_months),
                active_days=month_names,
                signal_type="long",
            ))

        if worst_months:
            month_names = [m.month.name for m in worst_months]
            avg_return = np.mean([m.mean_return for m in worst_months])

            strategies.append(SeasonalStrategy(
                name="Sell in Weak Months",
                description=f"Short/hedge during historically weak months: {', '.join(month_names)}",
                expected_return=-avg_return,
                win_rate=0.5,
                trades_per_year=len(worst_months),
                active_days=month_names,
                signal_type="short",
            ))

        # Turn-of-month strategy
        if tom_effect and tom_effect.is_significant:
            tom_return = tom_effect.last_n_days_return + tom_effect.first_n_days_return
            if tom_return > 0:
                strategies.append(SeasonalStrategy(
                    name="Turn of Month",
                    description=f"Long during last {tom_effect.optimal_window} and first {tom_effect.optimal_window} days of month",
                    expected_return=tom_return,
                    win_rate=0.55,
                    trades_per_year=24,
                    active_days=["Last days", "First days"],
                    signal_type="long",
                ))

        return strategies

    def full_analysis(
        self,
        prices: pd.Series,
        symbol: str = "UNKNOWN",
        volume: Optional[pd.Series] = None,
    ) -> SeasonalityReport:
        """
        Run complete seasonality analysis.

        Args:
            prices: Price series with DatetimeIndex
            symbol: Symbol name
            volume: Optional volume series

        Returns:
            Complete SeasonalityReport
        """
        returns = self.calculate_returns(prices)

        # Run all analyses
        day_patterns = self.analyze_day_of_week(returns)
        month_patterns = self.analyze_month_of_year(returns)
        intraday_patterns = self.analyze_intraday(returns, volume) if self._has_intraday(returns) else []
        holiday_effects = self.analyze_holidays(returns)
        tom_effect = self.analyze_turn_of_month(returns)

        # Generate strategies
        strategies = self.generate_strategies(day_patterns, month_patterns, tom_effect)

        # Identify strongest patterns
        strongest = []

        for p in day_patterns:
            if p.is_significant:
                strongest.append(f"{p.day.name}: {p.mean_return*100:.2f}% avg return")

        for p in month_patterns:
            if p.is_significant:
                strongest.append(f"{p.month.name}: {p.mean_return*100:.2f}% avg return")

        if tom_effect and tom_effect.is_significant:
            strongest.append(f"Turn of Month: {(tom_effect.last_n_days_return + tom_effect.first_n_days_return)*100:.2f}%")

        return SeasonalityReport(
            symbol=symbol,
            analysis_period=(returns.index.min().to_pydatetime(), returns.index.max().to_pydatetime()),
            day_of_week_patterns=day_patterns,
            month_of_year_patterns=month_patterns,
            intraday_patterns=intraday_patterns,
            holiday_effects=holiday_effects,
            turn_of_month=tom_effect,
            strategies=strategies,
            strongest_patterns=strongest,
        )

    def _has_intraday(self, returns: pd.Series) -> bool:
        """Check if data is intraday (multiple observations per day)."""
        if len(returns) < 2:
            return False

        try:
            date_counts = returns.groupby(returns.index.date).size()
            return float(date_counts.mean()) > 1.5
        except Exception:
            return False

    def compare_periods(
        self,
        returns: pd.Series,
        period1_start: datetime,
        period1_end: datetime,
        period2_start: datetime,
        period2_end: datetime,
    ) -> Dict[str, Any]:
        """
        Compare seasonality patterns between two periods.

        Args:
            returns: Full returns series
            period1_start, period1_end: First period
            period2_start, period2_end: Second period

        Returns:
            Comparison dictionary
        """
        period1 = returns[(returns.index >= period1_start) & (returns.index <= period1_end)]
        period2 = returns[(returns.index >= period2_start) & (returns.index <= period2_end)]

        day_p1 = self.analyze_day_of_week(period1)
        day_p2 = self.analyze_day_of_week(period2)

        month_p1 = self.analyze_month_of_year(period1)
        month_p2 = self.analyze_month_of_year(period2)

        # Compare patterns
        day_comparison = {}
        for d1 in day_p1:
            for d2 in day_p2:
                if d1.day == d2.day:
                    day_comparison[d1.day.name] = {
                        'period1_return': d1.mean_return,
                        'period2_return': d2.mean_return,
                        'change': d2.mean_return - d1.mean_return,
                        'consistent': (d1.mean_return > 0) == (d2.mean_return > 0),
                    }

        month_comparison = {}
        for m1 in month_p1:
            for m2 in month_p2:
                if m1.month == m2.month:
                    month_comparison[m1.month.name] = {
                        'period1_return': m1.mean_return,
                        'period2_return': m2.mean_return,
                        'change': m2.mean_return - m1.mean_return,
                        'consistent': (m1.mean_return > 0) == (m2.mean_return > 0),
                    }

        return {
            'day_of_week': day_comparison,
            'month_of_year': month_comparison,
            'day_consistency': sum(1 for d in day_comparison.values() if d['consistent']) / len(day_comparison) if day_comparison else 0,
            'month_consistency': sum(1 for m in month_comparison.values() if m['consistent']) / len(month_comparison) if month_comparison else 0,
        }

    def find_anomaly_days(
        self,
        returns: pd.Series,
        threshold_std: float = 2.0
    ) -> pd.DataFrame:
        """
        Find days with anomalously high/low returns.

        Args:
            returns: Returns series
            threshold_std: Number of standard deviations for anomaly

        Returns:
            DataFrame of anomaly days
        """
        mean = returns.mean()
        std = returns.std()

        upper = mean + threshold_std * std
        lower = mean - threshold_std * std

        anomalies = returns[(returns > upper) | (returns < lower)]

        df = pd.DataFrame({
            'date': anomalies.index,
            'return': anomalies.values,
            'day_of_week': [d.strftime('%A') for d in anomalies.index],
            'month': [d.strftime('%B') for d in anomalies.index],
            'z_score': (anomalies.values - mean) / std,
        })

        return df

    def seasonality_score(
        self,
        day_patterns: List[DayOfWeekPattern],
        month_patterns: List[MonthOfYearPattern]
    ) -> float:
        """
        Calculate overall seasonality score (0-100).

        Higher score = more exploitable seasonal patterns.

        Args:
            day_patterns: Day-of-week patterns
            month_patterns: Month-of-year patterns

        Returns:
            Score from 0-100
        """
        score = 0

        # Score for significant day patterns
        sig_days = [p for p in day_patterns if p.is_significant]
        if sig_days:
            avg_t = np.mean([abs(p.t_statistic) for p in sig_days])
            score += min(30, avg_t * 5)

        # Score for significant month patterns
        sig_months = [p for p in month_patterns if p.is_significant]
        if sig_months:
            avg_t = np.mean([abs(p.t_statistic) for p in sig_months])
            score += min(30, avg_t * 5)

        # Score for pattern spread (more patterns = higher score)
        pattern_count = len(sig_days) + len(sig_months)
        score += min(20, pattern_count * 4)

        # Score for win rate consistency
        if day_patterns:
            day_win_std = np.std([p.win_rate for p in day_patterns])
            score += min(20, (1 - day_win_std) * 20)

        return min(100, score)
