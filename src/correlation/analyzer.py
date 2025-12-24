"""
Correlation Analyzer
====================
Comprehensive correlation analysis for portfolio diversification.

Features:
- Correlation matrix calculation
- Rolling correlations
- Pair analysis
- Diversification scoring
- Clustering by correlation
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Set
import numpy as np
import pandas as pd


@dataclass
class CorrelationPair:
    """Correlation between two assets"""
    asset1: str
    asset2: str
    correlation: float
    period_days: int

    @property
    def is_highly_correlated(self) -> bool:
        """Check if correlation > 0.7"""
        return abs(self.correlation) > 0.7

    @property
    def is_negatively_correlated(self) -> bool:
        """Check if negatively correlated"""
        return self.correlation < -0.3

    @property
    def is_uncorrelated(self) -> bool:
        """Check if roughly uncorrelated"""
        return abs(self.correlation) < 0.3

    def to_dict(self) -> Dict:
        return {
            "asset1": self.asset1,
            "asset2": self.asset2,
            "correlation": round(self.correlation, 4),
            "period_days": self.period_days,
            "classification": self._classify()
        }

    def _classify(self) -> str:
        """Classify the correlation strength"""
        c = self.correlation
        if c > 0.7:
            return "strong_positive"
        elif c > 0.3:
            return "moderate_positive"
        elif c > -0.3:
            return "uncorrelated"
        elif c > -0.7:
            return "moderate_negative"
        return "strong_negative"


@dataclass
class CorrelationMatrix:
    """Full correlation matrix between assets"""
    symbols: List[str]
    matrix: np.ndarray
    period_days: int
    timestamp: datetime = field(default_factory=datetime.now)

    def get_correlation(self, symbol1: str, symbol2: str) -> float:
        """Get correlation between two symbols"""
        try:
            idx1 = self.symbols.index(symbol1)
            idx2 = self.symbols.index(symbol2)
            return float(self.matrix[idx1, idx2])
        except ValueError:
            return 0.0

    def get_pairs(self, min_correlation: float = 0.0) -> List[CorrelationPair]:
        """Get all pairs above minimum correlation"""
        pairs = []
        n = len(self.symbols)

        for i in range(n):
            for j in range(i + 1, n):
                corr = self.matrix[i, j]
                if abs(corr) >= min_correlation:
                    pairs.append(CorrelationPair(
                        asset1=self.symbols[i],
                        asset2=self.symbols[j],
                        correlation=float(corr),
                        period_days=self.period_days
                    ))

        return sorted(pairs, key=lambda p: abs(p.correlation), reverse=True)

    def get_highly_correlated(self, threshold: float = 0.7) -> List[CorrelationPair]:
        """Get highly correlated pairs"""
        return [p for p in self.get_pairs(threshold) if p.correlation > 0]

    def get_negatively_correlated(self, threshold: float = -0.3) -> List[CorrelationPair]:
        """Get negatively correlated pairs"""
        return [p for p in self.get_pairs() if p.correlation < threshold]

    def get_uncorrelated(self, threshold: float = 0.3) -> List[CorrelationPair]:
        """Get uncorrelated pairs"""
        return [p for p in self.get_pairs() if abs(p.correlation) < threshold]

    def most_correlated_with(self, symbol: str, n: int = 5) -> List[CorrelationPair]:
        """Get n most correlated assets with given symbol"""
        if symbol not in self.symbols:
            return []

        pairs = []
        idx = self.symbols.index(symbol)

        for i, sym in enumerate(self.symbols):
            if sym != symbol:
                corr = self.matrix[idx, i]
                pairs.append(CorrelationPair(
                    asset1=symbol,
                    asset2=sym,
                    correlation=float(corr),
                    period_days=self.period_days
                ))

        return sorted(pairs, key=lambda p: abs(p.correlation), reverse=True)[:n]

    def least_correlated_with(self, symbol: str, n: int = 5) -> List[CorrelationPair]:
        """Get n least correlated assets with given symbol"""
        if symbol not in self.symbols:
            return []

        pairs = []
        idx = self.symbols.index(symbol)

        for i, sym in enumerate(self.symbols):
            if sym != symbol:
                corr = self.matrix[idx, i]
                pairs.append(CorrelationPair(
                    asset1=symbol,
                    asset2=sym,
                    correlation=float(corr),
                    period_days=self.period_days
                ))

        return sorted(pairs, key=lambda p: abs(p.correlation))[:n]

    def to_dataframe(self) -> pd.DataFrame:
        """Convert to pandas DataFrame"""
        return pd.DataFrame(
            self.matrix,
            index=self.symbols,
            columns=self.symbols
        )

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        return {
            "symbols": self.symbols,
            "matrix": self.matrix.tolist(),
            "period_days": self.period_days,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class RollingCorrelation:
    """Rolling correlation between two assets"""
    asset1: str
    asset2: str
    window: int
    dates: List[datetime]
    values: List[float]

    @property
    def current(self) -> float:
        """Current correlation"""
        return self.values[-1] if self.values else 0.0

    @property
    def mean(self) -> float:
        """Mean correlation over period"""
        return float(np.mean(self.values)) if self.values else 0.0

    @property
    def std(self) -> float:
        """Standard deviation of correlation"""
        return float(np.std(self.values)) if self.values else 0.0

    @property
    def min(self) -> float:
        """Minimum correlation"""
        return float(np.min(self.values)) if self.values else 0.0

    @property
    def max(self) -> float:
        """Maximum correlation"""
        return float(np.max(self.values)) if self.values else 0.0

    @property
    def trend(self) -> str:
        """Correlation trend (increasing, decreasing, stable)"""
        if len(self.values) < 10:
            return "unknown"

        recent = np.mean(self.values[-10:])
        older = np.mean(self.values[:10])
        diff = recent - older

        if diff > 0.1:
            return "increasing"
        elif diff < -0.1:
            return "decreasing"
        return "stable"

    def to_dict(self) -> Dict:
        return {
            "asset1": self.asset1,
            "asset2": self.asset2,
            "window": self.window,
            "current": round(self.current, 4),
            "mean": round(self.mean, 4),
            "std": round(self.std, 4),
            "min": round(self.min, 4),
            "max": round(self.max, 4),
            "trend": self.trend,
            "observations": len(self.values)
        }

    def to_dataframe(self) -> pd.DataFrame:
        """Convert to DataFrame with dates"""
        return pd.DataFrame({
            "date": self.dates,
            "correlation": self.values
        })


@dataclass
class DiversificationScore:
    """Portfolio diversification metrics"""
    average_correlation: float
    max_correlation: float
    min_correlation: float
    correlation_std: float
    diversification_ratio: float  # 0-1, higher = more diversified
    cluster_count: int  # Number of distinct clusters
    symbols: List[str]

    @property
    def is_well_diversified(self) -> bool:
        """Check if portfolio is well diversified"""
        return self.diversification_ratio > 0.6

    def to_dict(self) -> Dict:
        return {
            "average_correlation": round(self.average_correlation, 4),
            "max_correlation": round(self.max_correlation, 4),
            "min_correlation": round(self.min_correlation, 4),
            "correlation_std": round(self.correlation_std, 4),
            "diversification_ratio": round(self.diversification_ratio, 4),
            "cluster_count": self.cluster_count,
            "asset_count": len(self.symbols),
            "is_well_diversified": self.is_well_diversified
        }


class CorrelationAnalyzer:
    """
    Analyzes correlations between assets for portfolio optimization.

    Features:
    - Correlation matrix calculation
    - Rolling correlations
    - Diversification scoring
    - Cluster analysis
    - Regime-based correlation
    """

    def __init__(self, default_period: int = 252):
        """
        Initialize analyzer.

        Args:
            default_period: Default lookback period in days
        """
        self.default_period = default_period

    def calculate_returns(
        self,
        prices: Dict[str, pd.Series],
        method: str = "log"
    ) -> pd.DataFrame:
        """
        Calculate returns from price series.

        Args:
            prices: Dict mapping symbol to price series
            method: 'log' or 'simple' returns

        Returns:
            DataFrame of returns
        """
        returns = {}

        for symbol, price_series in prices.items():
            if method == "log":
                returns[symbol] = np.log(price_series / price_series.shift(1))
            else:
                returns[symbol] = price_series.pct_change()

        df = pd.DataFrame(returns)
        return df.dropna()

    def correlation_matrix(
        self,
        prices: Dict[str, pd.Series],
        period: Optional[int] = None,
        method: str = "pearson"
    ) -> CorrelationMatrix:
        """
        Calculate correlation matrix.

        Args:
            prices: Dict mapping symbol to price series
            period: Lookback period (uses last n prices)
            method: Correlation method ('pearson', 'spearman', 'kendall')

        Returns:
            CorrelationMatrix
        """
        period = period or self.default_period

        # Calculate returns
        returns = self.calculate_returns(prices)

        # Limit to period
        if len(returns) > period:
            returns = returns.tail(period)

        # Calculate correlation
        corr_df = returns.corr(method=method)

        return CorrelationMatrix(
            symbols=list(corr_df.columns),
            matrix=corr_df.values,
            period_days=len(returns)
        )

    def correlation_from_returns(
        self,
        returns: pd.DataFrame,
        method: str = "pearson"
    ) -> CorrelationMatrix:
        """
        Calculate correlation from returns DataFrame.

        Args:
            returns: DataFrame of returns
            method: Correlation method

        Returns:
            CorrelationMatrix
        """
        corr_df = returns.corr(method=method)

        return CorrelationMatrix(
            symbols=list(corr_df.columns),
            matrix=corr_df.values,
            period_days=len(returns)
        )

    def rolling_correlation(
        self,
        prices: Dict[str, pd.Series],
        symbol1: str,
        symbol2: str,
        window: int = 60
    ) -> RollingCorrelation:
        """
        Calculate rolling correlation between two assets.

        Args:
            prices: Dict mapping symbol to price series
            symbol1: First symbol
            symbol2: Second symbol
            window: Rolling window size

        Returns:
            RollingCorrelation
        """
        if symbol1 not in prices or symbol2 not in prices:
            return RollingCorrelation(
                asset1=symbol1,
                asset2=symbol2,
                window=window,
                dates=[],
                values=[]
            )

        returns = self.calculate_returns({symbol1: prices[symbol1], symbol2: prices[symbol2]})

        if len(returns) < window:
            return RollingCorrelation(
                asset1=symbol1,
                asset2=symbol2,
                window=window,
                dates=[],
                values=[]
            )

        rolling = returns[symbol1].rolling(window=window).corr(returns[symbol2])
        rolling = rolling.dropna()

        dates = [d.to_pydatetime() if hasattr(d, 'to_pydatetime') else d for d in rolling.index]

        return RollingCorrelation(
            asset1=symbol1,
            asset2=symbol2,
            window=window,
            dates=dates,
            values=rolling.tolist()
        )

    def diversification_score(
        self,
        prices: Dict[str, pd.Series],
        period: Optional[int] = None
    ) -> DiversificationScore:
        """
        Calculate portfolio diversification score.

        Args:
            prices: Dict mapping symbol to price series
            period: Lookback period

        Returns:
            DiversificationScore
        """
        if len(prices) < 2:
            return DiversificationScore(
                average_correlation=0,
                max_correlation=0,
                min_correlation=0,
                correlation_std=0,
                diversification_ratio=1.0,
                cluster_count=len(prices),
                symbols=list(prices.keys())
            )

        corr_matrix = self.correlation_matrix(prices, period)

        # Get all correlation values (upper triangle, excluding diagonal)
        n = len(corr_matrix.symbols)
        corr_values = []
        for i in range(n):
            for j in range(i + 1, n):
                corr_values.append(corr_matrix.matrix[i, j])

        if not corr_values:
            return DiversificationScore(
                average_correlation=0,
                max_correlation=0,
                min_correlation=0,
                correlation_std=0,
                diversification_ratio=1.0,
                cluster_count=len(prices),
                symbols=list(prices.keys())
            )

        avg_corr = float(np.mean(corr_values))
        max_corr = float(np.max(corr_values))
        min_corr = float(np.min(corr_values))
        std_corr = float(np.std(corr_values))

        # Diversification ratio: 0 = all perfectly correlated, 1 = uncorrelated
        # Formula: 1 - avg(|correlations|)
        div_ratio = 1 - np.mean(np.abs(corr_values))

        # Count clusters using simple threshold-based approach
        clusters = self._count_clusters(corr_matrix.matrix, threshold=0.7)

        return DiversificationScore(
            average_correlation=avg_corr,
            max_correlation=max_corr,
            min_correlation=min_corr,
            correlation_std=std_corr,
            diversification_ratio=div_ratio,
            cluster_count=clusters,
            symbols=list(prices.keys())
        )

    def _count_clusters(self, corr_matrix: np.ndarray, threshold: float = 0.7) -> int:
        """Count number of distinct clusters based on correlation threshold"""
        n = len(corr_matrix)
        if n == 0:
            return 0

        visited = [False] * n
        clusters = 0

        def dfs(node: int, visited: List[bool]):
            visited[node] = True
            for i in range(n):
                if not visited[i] and corr_matrix[node, i] >= threshold:
                    dfs(i, visited)

        for i in range(n):
            if not visited[i]:
                dfs(i, visited)
                clusters += 1

        return clusters

    def find_hedge_pairs(
        self,
        prices: Dict[str, pd.Series],
        threshold: float = -0.3,
        period: Optional[int] = None
    ) -> List[CorrelationPair]:
        """
        Find pairs that could serve as hedges (negative correlation).

        Args:
            prices: Dict mapping symbol to price series
            threshold: Minimum negative correlation
            period: Lookback period

        Returns:
            List of negatively correlated pairs
        """
        corr_matrix = self.correlation_matrix(prices, period)
        return corr_matrix.get_negatively_correlated(threshold)

    def find_diversifiers(
        self,
        prices: Dict[str, pd.Series],
        target_symbol: str,
        max_correlation: float = 0.3,
        period: Optional[int] = None
    ) -> List[CorrelationPair]:
        """
        Find assets that would diversify a portfolio with the target symbol.

        Args:
            prices: Dict mapping symbol to price series
            target_symbol: Symbol to diversify from
            max_correlation: Maximum acceptable correlation
            period: Lookback period

        Returns:
            List of low-correlation pairs
        """
        corr_matrix = self.correlation_matrix(prices, period)
        least_correlated = corr_matrix.least_correlated_with(target_symbol, n=len(prices))
        return [p for p in least_correlated if abs(p.correlation) <= max_correlation]

    def correlation_change(
        self,
        prices: Dict[str, pd.Series],
        symbol1: str,
        symbol2: str,
        recent_period: int = 60,
        historical_period: int = 252
    ) -> Dict:
        """
        Analyze how correlation has changed between two periods.

        Args:
            prices: Dict mapping symbol to price series
            symbol1: First symbol
            symbol2: Second symbol
            recent_period: Recent lookback days
            historical_period: Historical lookback days

        Returns:
            Dict with correlation change analysis
        """
        recent = self.correlation_matrix(prices, recent_period)
        historical = self.correlation_matrix(prices, historical_period)

        recent_corr = recent.get_correlation(symbol1, symbol2)
        hist_corr = historical.get_correlation(symbol1, symbol2)

        change = recent_corr - hist_corr

        return {
            "asset1": symbol1,
            "asset2": symbol2,
            "recent_correlation": round(recent_corr, 4),
            "historical_correlation": round(hist_corr, 4),
            "change": round(change, 4),
            "change_direction": "increasing" if change > 0.1 else "decreasing" if change < -0.1 else "stable",
            "recent_period": recent_period,
            "historical_period": historical_period
        }

    def regime_correlations(
        self,
        prices: Dict[str, pd.Series],
        market_returns: pd.Series,
        up_threshold: float = 0.01,
        down_threshold: float = -0.01
    ) -> Dict[str, CorrelationMatrix]:
        """
        Calculate correlations in different market regimes.

        Args:
            prices: Dict mapping symbol to price series
            market_returns: Market benchmark returns (e.g., SPY)
            up_threshold: Threshold for "up" market days
            down_threshold: Threshold for "down" market days

        Returns:
            Dict with correlation matrices for each regime
        """
        returns = self.calculate_returns(prices)

        # Align returns with market returns
        aligned = returns.join(market_returns.rename('_market'), how='inner')

        up_days = aligned[aligned['_market'] > up_threshold].drop('_market', axis=1)
        down_days = aligned[aligned['_market'] < down_threshold].drop('_market', axis=1)
        flat_days = aligned[
            (aligned['_market'] >= down_threshold) &
            (aligned['_market'] <= up_threshold)
        ].drop('_market', axis=1)

        result = {}

        if len(up_days) > 10:
            result['up_market'] = self.correlation_from_returns(up_days)

        if len(down_days) > 10:
            result['down_market'] = self.correlation_from_returns(down_days)

        if len(flat_days) > 10:
            result['flat_market'] = self.correlation_from_returns(flat_days)

        return result

    def sector_correlation(
        self,
        prices: Dict[str, pd.Series],
        sector_mapping: Dict[str, str],
        period: Optional[int] = None
    ) -> Dict[str, Dict]:
        """
        Calculate average correlations within and between sectors.

        Args:
            prices: Dict mapping symbol to price series
            sector_mapping: Dict mapping symbol to sector name
            period: Lookback period

        Returns:
            Dict with sector correlation analysis
        """
        corr_matrix = self.correlation_matrix(prices, period)

        # Group by sector
        sectors: Dict[str, List[str]] = {}
        for symbol, sector in sector_mapping.items():
            if symbol in corr_matrix.symbols:
                if sector not in sectors:
                    sectors[sector] = []
                sectors[sector].append(symbol)

        # Calculate within-sector correlations
        within = {}
        for sector, symbols in sectors.items():
            if len(symbols) < 2:
                within[sector] = None
                continue

            corrs = []
            for i, s1 in enumerate(symbols):
                for s2 in symbols[i+1:]:
                    corrs.append(corr_matrix.get_correlation(s1, s2))
            within[sector] = round(float(np.mean(corrs)), 4) if corrs else None

        # Calculate between-sector correlations
        between = {}
        sector_list = list(sectors.keys())
        for i, s1 in enumerate(sector_list):
            for s2 in sector_list[i+1:]:
                key = f"{s1}_vs_{s2}"
                corrs = []
                for sym1 in sectors[s1]:
                    for sym2 in sectors[s2]:
                        corrs.append(corr_matrix.get_correlation(sym1, sym2))
                between[key] = round(float(np.mean(corrs)), 4) if corrs else None

        return {
            "within_sector": within,
            "between_sector": between,
            "sectors": {k: v for k, v in sectors.items()}
        }

    def summary(self, prices: Dict[str, pd.Series]) -> Dict:
        """
        Generate correlation summary for a set of assets.

        Args:
            prices: Dict mapping symbol to price series

        Returns:
            Summary dict
        """
        if len(prices) < 2:
            return {"error": "Need at least 2 assets"}

        corr_matrix = self.correlation_matrix(prices)
        div_score = self.diversification_score(prices)
        highly_correlated = corr_matrix.get_highly_correlated(0.7)
        negatively_correlated = corr_matrix.get_negatively_correlated(-0.3)

        return {
            "asset_count": len(prices),
            "period_days": corr_matrix.period_days,
            "average_correlation": round(div_score.average_correlation, 4),
            "max_correlation": round(div_score.max_correlation, 4),
            "min_correlation": round(div_score.min_correlation, 4),
            "diversification_ratio": round(div_score.diversification_ratio, 4),
            "is_well_diversified": div_score.is_well_diversified,
            "cluster_count": div_score.cluster_count,
            "highly_correlated_pairs": len(highly_correlated),
            "negatively_correlated_pairs": len(negatively_correlated),
            "top_correlated": [p.to_dict() for p in highly_correlated[:5]],
            "top_hedges": [p.to_dict() for p in negatively_correlated[:5]]
        }
