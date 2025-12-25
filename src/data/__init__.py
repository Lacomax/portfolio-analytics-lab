"""
Data Module
===========
Tools for loading, validating, and cleaning market data.
"""

from .quality import (
    DataQualityChecker,
    QualityReport,
    DataIssue,
    IssueType,
    IssueSeverity
)

from .loader import (
    DataLoader,
    DataConfig,
    DataSource,
    Interval,
    DataInfo,
    DataCache,
)

__all__ = [
    # Quality
    'DataQualityChecker',
    'QualityReport',
    'DataIssue',
    'IssueType',
    'IssueSeverity',
    # Loader
    'DataLoader',
    'DataConfig',
    'DataSource',
    'Interval',
    'DataInfo',
    'DataCache',
]
