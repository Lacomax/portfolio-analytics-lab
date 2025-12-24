"""
Data Quality Checker
====================
Validates and cleans OHLCV market data.

Features:
- Gap detection
- Outlier identification
- OHLCV relationship validation
- Duplicate detection
- Data quality scoring
- Auto-fix capabilities
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


class IssueType(Enum):
    """Type of data quality issue"""
    MISSING_DATA = "missing_data"
    GAP = "gap"
    DUPLICATE = "duplicate"
    OUTLIER = "outlier"
    INVALID_OHLC = "invalid_ohlc"
    ZERO_VOLUME = "zero_volume"
    NEGATIVE_VALUE = "negative_value"
    FLAT_PERIOD = "flat_period"
    FUTURE_DATE = "future_date"
    INVALID_SEQUENCE = "invalid_sequence"


class IssueSeverity(Enum):
    """Severity of data issue"""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class DataIssue:
    """Individual data quality issue"""
    issue_type: IssueType
    severity: IssueSeverity
    index: int  # Row index where issue was found
    column: Optional[str] = None
    value: Optional[float] = None
    expected: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict:
        return {
            "type": self.issue_type.value,
            "severity": self.severity.value,
            "index": self.index,
            "column": self.column,
            "value": self.value,
            "expected": self.expected,
            "message": self.message
        }


@dataclass
class QualityReport:
    """Complete data quality report"""
    symbol: str
    rows_total: int
    rows_valid: int
    issues: List[DataIssue]
    quality_score: float  # 0-100
    checked_at: datetime = field(default_factory=datetime.now)

    # Statistics
    gaps_count: int = 0
    duplicates_count: int = 0
    outliers_count: int = 0
    invalid_ohlc_count: int = 0

    @property
    def is_clean(self) -> bool:
        """Check if data has no issues"""
        return len(self.issues) == 0

    @property
    def has_critical_issues(self) -> bool:
        """Check if data has critical issues"""
        return any(i.severity == IssueSeverity.CRITICAL for i in self.issues)

    @property
    def error_count(self) -> int:
        """Count errors and critical issues"""
        return sum(1 for i in self.issues if i.severity in [IssueSeverity.ERROR, IssueSeverity.CRITICAL])

    def get_issues_by_type(self, issue_type: IssueType) -> List[DataIssue]:
        """Get issues of specific type"""
        return [i for i in self.issues if i.issue_type == issue_type]

    def get_issues_by_severity(self, severity: IssueSeverity) -> List[DataIssue]:
        """Get issues of specific severity"""
        return [i for i in self.issues if i.severity == severity]

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "rows_total": self.rows_total,
            "rows_valid": self.rows_valid,
            "quality_score": round(self.quality_score, 2),
            "is_clean": self.is_clean,
            "has_critical_issues": self.has_critical_issues,
            "issues_count": len(self.issues),
            "error_count": self.error_count,
            "gaps_count": self.gaps_count,
            "duplicates_count": self.duplicates_count,
            "outliers_count": self.outliers_count,
            "invalid_ohlc_count": self.invalid_ohlc_count,
            "checked_at": self.checked_at.isoformat(),
            "issues": [i.to_dict() for i in self.issues[:100]]  # Limit to 100
        }

    def summary(self) -> str:
        """Generate text summary"""
        lines = [
            f"Data Quality Report: {self.symbol}",
            f"{'='*40}",
            f"Total Rows: {self.rows_total}",
            f"Valid Rows: {self.rows_valid}",
            f"Quality Score: {self.quality_score:.1f}/100",
            f"",
            f"Issues Found: {len(self.issues)}",
            f"  - Gaps: {self.gaps_count}",
            f"  - Duplicates: {self.duplicates_count}",
            f"  - Outliers: {self.outliers_count}",
            f"  - Invalid OHLC: {self.invalid_ohlc_count}",
        ]
        return "\n".join(lines)


class DataQualityChecker:
    """
    Checks and validates OHLCV market data.

    Features:
    - Comprehensive quality checks
    - Configurable thresholds
    - Quality scoring
    - Data cleaning utilities
    """

    def __init__(
        self,
        outlier_std: float = 4.0,
        max_gap_minutes: int = 30,
        min_volume: int = 0,
        flat_period_threshold: int = 10
    ):
        """
        Initialize checker.

        Args:
            outlier_std: Standard deviations for outlier detection
            max_gap_minutes: Maximum allowed gap between bars
            min_volume: Minimum valid volume
            flat_period_threshold: Bars for flat period detection
        """
        self.outlier_std = outlier_std
        self.max_gap_minutes = max_gap_minutes
        self.min_volume = min_volume
        self.flat_period_threshold = flat_period_threshold

    def check(self, df: pd.DataFrame, symbol: str = "UNKNOWN") -> QualityReport:
        """
        Run all quality checks on data.

        Args:
            df: DataFrame with OHLCV data
            symbol: Symbol name for report

        Returns:
            QualityReport
        """
        issues: List[DataIssue] = []

        if df.empty:
            return QualityReport(
                symbol=symbol,
                rows_total=0,
                rows_valid=0,
                issues=[DataIssue(
                    issue_type=IssueType.MISSING_DATA,
                    severity=IssueSeverity.CRITICAL,
                    index=0,
                    message="DataFrame is empty"
                )],
                quality_score=0
            )

        # Run all checks
        issues.extend(self._check_missing_values(df))
        issues.extend(self._check_negative_values(df))
        issues.extend(self._check_ohlc_relationships(df))
        issues.extend(self._check_duplicates(df))
        issues.extend(self._check_outliers(df))
        issues.extend(self._check_volume(df))
        issues.extend(self._check_gaps(df))
        issues.extend(self._check_flat_periods(df))
        issues.extend(self._check_future_dates(df))
        issues.extend(self._check_sequence(df))

        # Calculate statistics
        gaps_count = sum(1 for i in issues if i.issue_type == IssueType.GAP)
        duplicates_count = sum(1 for i in issues if i.issue_type == IssueType.DUPLICATE)
        outliers_count = sum(1 for i in issues if i.issue_type == IssueType.OUTLIER)
        invalid_ohlc_count = sum(1 for i in issues if i.issue_type == IssueType.INVALID_OHLC)

        # Calculate quality score
        quality_score = self._calculate_quality_score(df, issues)

        # Count valid rows (no issues at that index)
        issue_indices = set(i.index for i in issues if i.severity in [IssueSeverity.ERROR, IssueSeverity.CRITICAL])
        rows_valid = len(df) - len(issue_indices)

        return QualityReport(
            symbol=symbol,
            rows_total=len(df),
            rows_valid=rows_valid,
            issues=issues,
            quality_score=quality_score,
            gaps_count=gaps_count,
            duplicates_count=duplicates_count,
            outliers_count=outliers_count,
            invalid_ohlc_count=invalid_ohlc_count
        )

    def _check_missing_values(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for missing/null values"""
        issues = []
        required_cols = ['open', 'high', 'low', 'close', 'volume']

        for col in required_cols:
            if col not in df.columns:
                issues.append(DataIssue(
                    issue_type=IssueType.MISSING_DATA,
                    severity=IssueSeverity.CRITICAL,
                    index=0,
                    column=col,
                    message=f"Required column '{col}' is missing"
                ))
                continue

            null_mask = df[col].isnull()
            null_indices = df.index[null_mask].tolist()

            for idx in null_indices[:50]:  # Limit reports
                issues.append(DataIssue(
                    issue_type=IssueType.MISSING_DATA,
                    severity=IssueSeverity.ERROR,
                    index=int(idx) if isinstance(idx, (int, np.integer)) else 0,
                    column=col,
                    message=f"Null value in {col}"
                ))

        return issues

    def _check_negative_values(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for negative prices/volumes"""
        issues = []
        price_cols = ['open', 'high', 'low', 'close']

        for col in price_cols:
            if col not in df.columns:
                continue

            neg_mask = df[col] < 0
            neg_indices = df.index[neg_mask].tolist()

            for idx in neg_indices[:20]:
                row_idx = df.index.get_loc(idx) if not isinstance(idx, int) else idx
                issues.append(DataIssue(
                    issue_type=IssueType.NEGATIVE_VALUE,
                    severity=IssueSeverity.ERROR,
                    index=row_idx,
                    column=col,
                    value=float(df.loc[idx, col]),
                    message=f"Negative {col} value"
                ))

        if 'volume' in df.columns:
            neg_vol = df['volume'] < 0
            for idx in df.index[neg_vol].tolist()[:20]:
                row_idx = df.index.get_loc(idx) if not isinstance(idx, int) else idx
                issues.append(DataIssue(
                    issue_type=IssueType.NEGATIVE_VALUE,
                    severity=IssueSeverity.ERROR,
                    index=row_idx,
                    column='volume',
                    value=float(df.loc[idx, 'volume']),
                    message="Negative volume"
                ))

        return issues

    def _check_ohlc_relationships(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check OHLC relationship rules"""
        issues = []

        required = ['open', 'high', 'low', 'close']
        if not all(c in df.columns for c in required):
            return issues

        for i, row in df.iterrows():
            idx = df.index.get_loc(i) if not isinstance(i, int) else i

            # High should be >= Low
            if row['high'] < row['low']:
                issues.append(DataIssue(
                    issue_type=IssueType.INVALID_OHLC,
                    severity=IssueSeverity.ERROR,
                    index=idx,
                    message=f"High ({row['high']:.2f}) < Low ({row['low']:.2f})"
                ))

            # High should be >= Open and Close
            if row['high'] < row['open'] or row['high'] < row['close']:
                issues.append(DataIssue(
                    issue_type=IssueType.INVALID_OHLC,
                    severity=IssueSeverity.ERROR,
                    index=idx,
                    message="High is not the highest price"
                ))

            # Low should be <= Open and Close
            if row['low'] > row['open'] or row['low'] > row['close']:
                issues.append(DataIssue(
                    issue_type=IssueType.INVALID_OHLC,
                    severity=IssueSeverity.ERROR,
                    index=idx,
                    message="Low is not the lowest price"
                ))

            if len(issues) > 100:  # Limit
                break

        return issues

    def _check_duplicates(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for duplicate timestamps"""
        issues = []

        if 'time' in df.columns:
            duplicates = df[df['time'].duplicated(keep=False)]
        elif isinstance(df.index, pd.DatetimeIndex):
            duplicates = df[df.index.duplicated(keep=False)]
        else:
            return issues

        dup_indices = duplicates.index.tolist()
        for idx in dup_indices[:50]:
            row_idx = df.index.get_loc(idx) if not isinstance(idx, int) else idx
            issues.append(DataIssue(
                issue_type=IssueType.DUPLICATE,
                severity=IssueSeverity.WARNING,
                index=row_idx,
                message="Duplicate timestamp"
            ))

        return issues

    def _check_outliers(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for price outliers using z-score"""
        issues = []

        if 'close' not in df.columns:
            return issues

        close = df['close'].dropna()
        if len(close) < 10:
            return issues

        # Calculate returns for outlier detection
        returns = close.pct_change().dropna()
        if len(returns) < 5:
            return issues

        mean_ret = returns.mean()
        std_ret = returns.std()

        if std_ret == 0:
            return issues

        z_scores = (returns - mean_ret) / std_ret

        outlier_mask = np.abs(z_scores) > self.outlier_std
        outlier_indices = returns.index[outlier_mask].tolist()

        for idx in outlier_indices[:30]:
            row_idx = df.index.get_loc(idx) if not isinstance(idx, int) else idx
            issues.append(DataIssue(
                issue_type=IssueType.OUTLIER,
                severity=IssueSeverity.WARNING,
                index=row_idx,
                column='close',
                value=float(returns.loc[idx] * 100),
                expected=f"Return z-score: {z_scores.loc[idx]:.2f}",
                message=f"Outlier: {returns.loc[idx]*100:.1f}% return"
            ))

        return issues

    def _check_volume(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for zero/low volume"""
        issues = []

        if 'volume' not in df.columns:
            return issues

        zero_vol = df['volume'] == 0
        zero_indices = df.index[zero_vol].tolist()

        for idx in zero_indices[:30]:
            row_idx = df.index.get_loc(idx) if not isinstance(idx, int) else idx
            issues.append(DataIssue(
                issue_type=IssueType.ZERO_VOLUME,
                severity=IssueSeverity.INFO,
                index=row_idx,
                column='volume',
                value=0,
                message="Zero volume"
            ))

        return issues

    def _check_gaps(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for time gaps"""
        issues = []

        if 'time' in df.columns:
            times = pd.to_datetime(df['time'])
        elif isinstance(df.index, pd.DatetimeIndex):
            times = df.index
        else:
            return issues

        if len(times) < 2:
            return issues

        # Calculate expected interval from most common gap
        diffs = times[1:].to_numpy() - times[:-1].to_numpy()

        # Convert to minutes
        diff_minutes = np.array([d / np.timedelta64(1, 'm') for d in diffs])

        # Find gaps larger than threshold
        max_gap_ns = np.timedelta64(self.max_gap_minutes, 'm')

        for i in range(len(diffs)):
            if diffs[i] > max_gap_ns:
                gap_mins = diff_minutes[i]
                issues.append(DataIssue(
                    issue_type=IssueType.GAP,
                    severity=IssueSeverity.WARNING,
                    index=i + 1,
                    value=gap_mins,
                    message=f"Gap of {gap_mins:.0f} minutes"
                ))

                if len(issues) > 50:
                    break

        return issues

    def _check_flat_periods(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for periods with no price change"""
        issues = []

        if 'close' not in df.columns:
            return issues

        close = df['close'].values
        if len(close) < self.flat_period_threshold:
            return issues

        # Find consecutive same values
        i = 0
        while i < len(close) - 1:
            if close[i] == close[i + 1]:
                start = i
                while i < len(close) - 1 and close[i] == close[i + 1]:
                    i += 1

                flat_length = i - start + 1
                if flat_length >= self.flat_period_threshold:
                    issues.append(DataIssue(
                        issue_type=IssueType.FLAT_PERIOD,
                        severity=IssueSeverity.INFO,
                        index=start,
                        value=float(flat_length),
                        message=f"Flat period of {flat_length} bars at price {close[start]:.2f}"
                    ))
            i += 1

        return issues

    def _check_future_dates(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check for future dates"""
        issues = []
        now = datetime.now()

        if 'time' in df.columns:
            times = pd.to_datetime(df['time'])
        elif isinstance(df.index, pd.DatetimeIndex):
            times = df.index
        else:
            return issues

        future_mask = times > now
        future_indices = df.index[future_mask].tolist()

        for idx in future_indices[:10]:
            row_idx = df.index.get_loc(idx) if not isinstance(idx, int) else idx
            issues.append(DataIssue(
                issue_type=IssueType.FUTURE_DATE,
                severity=IssueSeverity.ERROR,
                index=row_idx,
                message="Future timestamp"
            ))

        return issues

    def _check_sequence(self, df: pd.DataFrame) -> List[DataIssue]:
        """Check that timestamps are in order"""
        issues = []

        if 'time' in df.columns:
            times = pd.to_datetime(df['time'])
        elif isinstance(df.index, pd.DatetimeIndex):
            times = df.index
        else:
            return issues

        if len(times) < 2:
            return issues

        # Check for out-of-order timestamps
        diffs = times[1:].to_numpy() - times[:-1].to_numpy()

        for i, d in enumerate(diffs):
            if d < np.timedelta64(0, 's'):
                issues.append(DataIssue(
                    issue_type=IssueType.INVALID_SEQUENCE,
                    severity=IssueSeverity.ERROR,
                    index=i + 1,
                    message="Timestamp out of sequence"
                ))

                if len(issues) > 20:
                    break

        return issues

    def _calculate_quality_score(self, df: pd.DataFrame, issues: List[DataIssue]) -> float:
        """Calculate overall quality score 0-100"""
        if len(df) == 0:
            return 0.0

        # Start at 100
        score = 100.0

        # Deduct based on severity
        severity_weights = {
            IssueSeverity.INFO: 0.1,
            IssueSeverity.WARNING: 0.5,
            IssueSeverity.ERROR: 2.0,
            IssueSeverity.CRITICAL: 10.0
        }

        for issue in issues:
            score -= severity_weights.get(issue.severity, 1.0)

        # Scale based on data size
        penalty_per_row = sum(
            severity_weights.get(i.severity, 1.0) for i in issues
        ) / len(df) * 10

        score = max(0, score - penalty_per_row)

        return max(0.0, min(100.0, score))

    def clean(
        self,
        df: pd.DataFrame,
        fill_gaps: bool = True,
        remove_duplicates: bool = True,
        fix_ohlc: bool = True,
        remove_outliers: bool = False
    ) -> Tuple[pd.DataFrame, int]:
        """
        Clean data by fixing issues.

        Args:
            df: DataFrame to clean
            fill_gaps: Fill missing values
            remove_duplicates: Remove duplicate rows
            fix_ohlc: Fix invalid OHLC relationships
            remove_outliers: Remove outlier rows

        Returns:
            Tuple of (cleaned DataFrame, number of changes)
        """
        df = df.copy()
        changes = 0

        # Remove duplicates
        if remove_duplicates:
            if 'time' in df.columns:
                before = len(df)
                df = df.drop_duplicates(subset=['time'], keep='first')
                changes += before - len(df)

        # Fix OHLC relationships
        if fix_ohlc:
            if all(c in df.columns for c in ['open', 'high', 'low', 'close']):
                # Ensure high >= low
                mask = df['high'] < df['low']
                if mask.any():
                    df.loc[mask, ['high', 'low']] = df.loc[mask, ['low', 'high']].values
                    changes += mask.sum()

                # Ensure high >= open, close
                for col in ['open', 'close']:
                    mask = df['high'] < df[col]
                    if mask.any():
                        df.loc[mask, 'high'] = df.loc[mask, col]
                        changes += mask.sum()

                # Ensure low <= open, close
                for col in ['open', 'close']:
                    mask = df['low'] > df[col]
                    if mask.any():
                        df.loc[mask, 'low'] = df.loc[mask, col]
                        changes += mask.sum()

        # Fill gaps (forward fill for prices)
        if fill_gaps:
            for col in ['open', 'high', 'low', 'close']:
                if col in df.columns:
                    nulls = df[col].isnull().sum()
                    if nulls > 0:
                        df[col] = df[col].ffill()
                        changes += nulls

        return df, changes

    def summary(self, reports: List[QualityReport]) -> Dict:
        """Generate summary for multiple reports"""
        if not reports:
            return {"count": 0}

        total_rows = sum(r.rows_total for r in reports)
        total_valid = sum(r.rows_valid for r in reports)
        total_issues = sum(len(r.issues) for r in reports)
        avg_score = np.mean([r.quality_score for r in reports])

        return {
            "symbols_checked": len(reports),
            "total_rows": total_rows,
            "total_valid_rows": total_valid,
            "total_issues": total_issues,
            "average_quality_score": round(avg_score, 2),
            "clean_symbols": sum(1 for r in reports if r.is_clean),
            "symbols_with_errors": sum(1 for r in reports if r.error_count > 0),
            "symbols_with_critical": sum(1 for r in reports if r.has_critical_issues)
        }
