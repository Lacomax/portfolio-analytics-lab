"""
Testing and Validation Module
==============================
Comprehensive testing and walk-forward validation tools
"""

try:
    from .test_walk_forward import WalkForwardAnalyzer, WalkForwardConfig
    __all__ = ['WalkForwardAnalyzer', 'WalkForwardConfig']
except ImportError:
    # Dependencies not installed (seaborn, etc.)
    __all__ = []

__version__ = '2.0.0'
