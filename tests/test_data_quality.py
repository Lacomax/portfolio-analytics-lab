"""
Tests for Data Quality Checker
==============================
Comprehensive tests for OHLCV data validation.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.data.quality import (
    DataQualityChecker,
    QualityReport,
    DataIssue,
    IssueType,
    IssueSeverity
)


def generate_clean_ohlcv(n_bars: int = 100) -> pd.DataFrame:
    """Generate clean OHLCV data"""
    dates = [datetime.now() - timedelta(minutes=5*(n_bars-i)) for i in range(n_bars)]
    np.random.seed(42)

    opens = 100 + np.cumsum(np.random.randn(n_bars) * 0.5)
    closes = opens + np.random.randn(n_bars) * 0.3
    highs = np.maximum(opens, closes) + np.abs(np.random.randn(n_bars) * 0.2)
    lows = np.minimum(opens, closes) - np.abs(np.random.randn(n_bars) * 0.2)
    volumes = np.random.randint(1000, 10000, n_bars)

    return pd.DataFrame({
        "time": dates,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes
    })


@pytest.fixture
def checker():
    return DataQualityChecker()


@pytest.fixture
def clean_data():
    return generate_clean_ohlcv()


class TestIssueType:
    """Tests for IssueType enum"""

    def test_all_types_exist(self):
        assert IssueType.MISSING_DATA.value == "missing_data"
        assert IssueType.GAP.value == "gap"
        assert IssueType.DUPLICATE.value == "duplicate"
        assert IssueType.OUTLIER.value == "outlier"
        assert IssueType.INVALID_OHLC.value == "invalid_ohlc"
        assert IssueType.ZERO_VOLUME.value == "zero_volume"


class TestIssueSeverity:
    """Tests for IssueSeverity enum"""

    def test_all_severities_exist(self):
        assert IssueSeverity.INFO.value == "info"
        assert IssueSeverity.WARNING.value == "warning"
        assert IssueSeverity.ERROR.value == "error"
        assert IssueSeverity.CRITICAL.value == "critical"


class TestDataIssue:
    """Tests for DataIssue"""

    def test_to_dict(self):
        issue = DataIssue(
            issue_type=IssueType.MISSING_DATA,
            severity=IssueSeverity.ERROR,
            index=10,
            column="close",
            message="Missing value"
        )
        d = issue.to_dict()

        assert d["type"] == "missing_data"
        assert d["severity"] == "error"
        assert d["index"] == 10


class TestQualityReport:
    """Tests for QualityReport"""

    def test_is_clean(self):
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=100,
            issues=[],
            quality_score=100.0
        )
        assert report.is_clean is True

    def test_not_clean(self):
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=95,
            issues=[DataIssue(IssueType.GAP, IssueSeverity.WARNING, 50)],
            quality_score=95.0
        )
        assert report.is_clean is False

    def test_has_critical_issues(self):
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=50,
            issues=[DataIssue(IssueType.MISSING_DATA, IssueSeverity.CRITICAL, 0)],
            quality_score=50.0
        )
        assert report.has_critical_issues is True

    def test_error_count(self):
        issues = [
            DataIssue(IssueType.GAP, IssueSeverity.WARNING, 10),
            DataIssue(IssueType.INVALID_OHLC, IssueSeverity.ERROR, 20),
            DataIssue(IssueType.MISSING_DATA, IssueSeverity.CRITICAL, 30),
        ]
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=97,
            issues=issues,
            quality_score=80.0
        )
        assert report.error_count == 2

    def test_get_issues_by_type(self):
        issues = [
            DataIssue(IssueType.GAP, IssueSeverity.WARNING, 10),
            DataIssue(IssueType.GAP, IssueSeverity.WARNING, 20),
            DataIssue(IssueType.OUTLIER, IssueSeverity.WARNING, 30),
        ]
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=97,
            issues=issues,
            quality_score=90.0
        )
        gap_issues = report.get_issues_by_type(IssueType.GAP)
        assert len(gap_issues) == 2

    def test_to_dict(self):
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=95,
            issues=[],
            quality_score=95.0
        )
        d = report.to_dict()

        assert d["symbol"] == "AAPL"
        assert d["quality_score"] == 95.0

    def test_summary(self):
        report = QualityReport(
            symbol="AAPL",
            rows_total=100,
            rows_valid=95,
            issues=[],
            quality_score=95.0,
            gaps_count=2
        )
        summary = report.summary()

        assert "AAPL" in summary
        assert "95" in summary


class TestDataQualityChecker:
    """Tests for DataQualityChecker"""

    def test_initialization(self, checker):
        assert checker.outlier_std == 4.0
        assert checker.max_gap_minutes == 30

    def test_check_clean_data(self, checker, clean_data):
        report = checker.check(clean_data, "TEST")

        assert report.symbol == "TEST"
        assert report.rows_total == 100
        assert report.quality_score > 80  # Should be high for clean data

    def test_check_empty_dataframe(self, checker):
        df = pd.DataFrame()
        report = checker.check(df)

        assert report.has_critical_issues is True
        assert report.quality_score == 0


class TestMissingValueCheck:
    """Tests for missing value detection"""

    def test_detect_missing_column(self, checker):
        df = pd.DataFrame({
            "time": [datetime.now()],
            "open": [100.0],
            "high": [101.0],
            "low": [99.0]
            # Missing 'close' and 'volume'
        })
        report = checker.check(df)

        missing_issues = report.get_issues_by_type(IssueType.MISSING_DATA)
        assert len(missing_issues) >= 1

    def test_detect_null_values(self, checker, clean_data):
        # Introduce null values
        clean_data.loc[5, 'close'] = np.nan
        clean_data.loc[10, 'open'] = np.nan

        report = checker.check(clean_data)

        missing_issues = report.get_issues_by_type(IssueType.MISSING_DATA)
        assert len(missing_issues) >= 2


class TestNegativeValueCheck:
    """Tests for negative value detection"""

    def test_detect_negative_price(self, checker, clean_data):
        clean_data.loc[20, 'close'] = -50.0

        report = checker.check(clean_data)

        neg_issues = report.get_issues_by_type(IssueType.NEGATIVE_VALUE)
        assert len(neg_issues) >= 1

    def test_detect_negative_volume(self, checker, clean_data):
        clean_data.loc[30, 'volume'] = -1000

        report = checker.check(clean_data)

        neg_issues = report.get_issues_by_type(IssueType.NEGATIVE_VALUE)
        assert len(neg_issues) >= 1


class TestOHLCValidation:
    """Tests for OHLC relationship validation"""

    def test_detect_high_less_than_low(self, checker, clean_data):
        clean_data.loc[15, 'high'] = 90.0
        clean_data.loc[15, 'low'] = 95.0

        report = checker.check(clean_data)

        ohlc_issues = report.get_issues_by_type(IssueType.INVALID_OHLC)
        assert len(ohlc_issues) >= 1

    def test_detect_high_less_than_close(self, checker, clean_data):
        clean_data.loc[25, 'high'] = 95.0
        clean_data.loc[25, 'close'] = 100.0

        report = checker.check(clean_data)

        ohlc_issues = report.get_issues_by_type(IssueType.INVALID_OHLC)
        assert len(ohlc_issues) >= 1


class TestDuplicateCheck:
    """Tests for duplicate detection"""

    def test_detect_duplicate_timestamps(self, checker, clean_data):
        # Add duplicate timestamps
        clean_data.loc[5, 'time'] = clean_data.loc[4, 'time']

        report = checker.check(clean_data)

        dup_issues = report.get_issues_by_type(IssueType.DUPLICATE)
        assert len(dup_issues) >= 1


class TestOutlierCheck:
    """Tests for outlier detection"""

    def test_detect_price_outlier(self, checker, clean_data):
        # Introduce extreme price jump
        clean_data.loc[50, 'close'] = clean_data.loc[49, 'close'] * 2.0

        report = checker.check(clean_data)

        outlier_issues = report.get_issues_by_type(IssueType.OUTLIER)
        assert len(outlier_issues) >= 1


class TestVolumeCheck:
    """Tests for volume validation"""

    def test_detect_zero_volume(self, checker, clean_data):
        clean_data.loc[40, 'volume'] = 0
        clean_data.loc[41, 'volume'] = 0

        report = checker.check(clean_data)

        vol_issues = report.get_issues_by_type(IssueType.ZERO_VOLUME)
        assert len(vol_issues) >= 2


class TestGapCheck:
    """Tests for gap detection"""

    def test_detect_time_gap(self, checker, clean_data):
        # Create 2 hour gap
        clean_data.loc[60:, 'time'] = clean_data.loc[60:, 'time'] + timedelta(hours=2)

        report = checker.check(clean_data)

        gap_issues = report.get_issues_by_type(IssueType.GAP)
        assert len(gap_issues) >= 1


class TestFlatPeriodCheck:
    """Tests for flat period detection"""

    def test_detect_flat_period(self, checker):
        checker.flat_period_threshold = 5

        df = generate_clean_ohlcv(50)
        # Create flat period
        df.loc[20:30, 'close'] = 100.0

        report = checker.check(df)

        flat_issues = report.get_issues_by_type(IssueType.FLAT_PERIOD)
        assert len(flat_issues) >= 1


class TestFutureDateCheck:
    """Tests for future date detection"""

    def test_detect_future_date(self, checker, clean_data):
        clean_data.loc[90, 'time'] = datetime.now() + timedelta(days=7)

        report = checker.check(clean_data)

        future_issues = report.get_issues_by_type(IssueType.FUTURE_DATE)
        assert len(future_issues) >= 1


class TestSequenceCheck:
    """Tests for sequence validation"""

    def test_detect_out_of_order(self, checker, clean_data):
        # Swap two timestamps
        temp = clean_data.loc[30, 'time']
        clean_data.loc[30, 'time'] = clean_data.loc[31, 'time']
        clean_data.loc[31, 'time'] = temp

        report = checker.check(clean_data)

        seq_issues = report.get_issues_by_type(IssueType.INVALID_SEQUENCE)
        assert len(seq_issues) >= 1


class TestQualityScore:
    """Tests for quality score calculation"""

    def test_clean_data_high_score(self, checker, clean_data):
        report = checker.check(clean_data)
        assert report.quality_score >= 80

    def test_issues_reduce_score(self, checker, clean_data):
        # Add multiple issues
        clean_data.loc[10, 'close'] = -50.0  # Negative
        clean_data.loc[20, 'high'] = clean_data.loc[20, 'low'] - 5  # Invalid OHLC
        clean_data.loc[30:35, 'volume'] = 0  # Zero volume

        report = checker.check(clean_data)
        assert report.quality_score < 90


class TestDataCleaning:
    """Tests for data cleaning"""

    def test_remove_duplicates(self, checker, clean_data):
        # Add duplicate
        clean_data.loc[5, 'time'] = clean_data.loc[4, 'time']

        cleaned, changes = checker.clean(clean_data, remove_duplicates=True)

        assert len(cleaned) < len(clean_data)
        assert changes > 0

    def test_fix_ohlc(self, checker, clean_data):
        # Create invalid OHLC
        clean_data.loc[15, 'high'] = 90.0
        clean_data.loc[15, 'low'] = 95.0

        cleaned, changes = checker.clean(clean_data, fix_ohlc=True)

        # After fix, high should be >= low
        assert cleaned.loc[15, 'high'] >= cleaned.loc[15, 'low']
        assert changes > 0

    def test_fill_gaps(self, checker, clean_data):
        # Add nulls
        clean_data.loc[25, 'close'] = np.nan

        cleaned, changes = checker.clean(clean_data, fill_gaps=True)

        assert cleaned.loc[25, 'close'] == cleaned.loc[24, 'close']  # Forward filled
        assert changes > 0


class TestMultipleReportsSummary:
    """Tests for multiple report summary"""

    def test_summary(self, checker):
        reports = []

        for i in range(3):
            df = generate_clean_ohlcv(50)
            report = checker.check(df, f"SYM{i}")
            reports.append(report)

        summary = checker.summary(reports)

        assert summary["symbols_checked"] == 3
        assert summary["total_rows"] == 150

    def test_summary_empty(self, checker):
        summary = checker.summary([])
        assert summary["count"] == 0


class TestEdgeCases:
    """Edge case tests"""

    def test_single_row(self, checker):
        df = pd.DataFrame({
            "time": [datetime.now()],
            "open": [100.0],
            "high": [101.0],
            "low": [99.0],
            "close": [100.5],
            "volume": [1000]
        })
        report = checker.check(df)
        assert report.rows_total == 1

    def test_all_same_values(self, checker):
        n = 50
        df = pd.DataFrame({
            "time": [datetime.now() - timedelta(minutes=5*i) for i in range(n)],
            "open": [100.0] * n,
            "high": [100.0] * n,
            "low": [100.0] * n,
            "close": [100.0] * n,
            "volume": [1000] * n
        })
        report = checker.check(df)
        assert isinstance(report, QualityReport)

    def test_datetime_index(self, checker):
        """Test with DatetimeIndex instead of time column"""
        df = generate_clean_ohlcv(50)
        df = df.set_index(pd.DatetimeIndex(df['time']))
        df = df.drop('time', axis=1)

        report = checker.check(df)
        assert isinstance(report, QualityReport)


class TestIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        checker = DataQualityChecker(
            outlier_std=3.0,
            max_gap_minutes=15,
            flat_period_threshold=5
        )

        # Create data with issues
        df = generate_clean_ohlcv(100)
        df.loc[10, 'close'] = np.nan  # Missing
        df.loc[20, 'high'] = df.loc[20, 'low'] - 5  # Invalid OHLC
        df.loc[30:35, 'volume'] = 0  # Zero volume
        df.loc[5, 'time'] = df.loc[4, 'time']  # Duplicate

        # Check
        report = checker.check(df, "TEST")

        assert report.rows_total == 100
        assert len(report.issues) > 0

        # Clean
        cleaned, changes = checker.clean(df)

        assert changes > 0
        assert len(cleaned) <= len(df)

        # Re-check
        report2 = checker.check(cleaned, "TEST")
        assert report2.quality_score >= report.quality_score

    def test_multi_symbol_analysis(self):
        checker = DataQualityChecker()

        symbols = ["AAPL", "MSFT", "GOOGL"]
        reports = []

        for sym in symbols:
            df = generate_clean_ohlcv(50)
            report = checker.check(df, sym)
            reports.append(report)

        summary = checker.summary(reports)

        assert summary["symbols_checked"] == 3
        assert "average_quality_score" in summary
