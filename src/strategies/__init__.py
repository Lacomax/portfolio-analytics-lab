"""
Trading Strategies Module
=========================
Complete trading strategies combining multiple indicators and rules.

Strategies:
- RedditStrategy: Based on r/Daytrading top posts and discussions
"""

from .reddit_strategy import (
    RedditStrategy,
    RedditSignal,
    SignalSource
)

__all__ = [
    'RedditStrategy',
    'RedditSignal',
    'SignalSource'
]
