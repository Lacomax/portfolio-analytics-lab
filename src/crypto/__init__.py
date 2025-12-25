"""
Cryptocurrency/DeFi Integration Module
======================================
Tools for cryptocurrency trading, DeFi protocol integration, and blockchain analytics.

Features:
- Multi-exchange support (CEX/DEX)
- Wallet and portfolio tracking
- DeFi yield farming analytics
- Gas fee optimization
- On-chain metrics
- Liquidity pool analysis
- Token analytics
"""

from .exchange import (
    Exchange,
    ExchangeType,
    ExchangeConfig,
    OrderBook,
    Trade,
    Ticker,
    OHLCV,
    CentralizedExchange,
    DecentralizedExchange,
    ExchangeAggregator,
)

from .wallet import (
    Wallet,
    WalletType,
    TokenBalance,
    NFTBalance,
    WalletPortfolio,
    WalletTracker,
    MultiChainWallet,
)

from .defi import (
    DeFiProtocol,
    ProtocolType,
    LiquidityPool,
    YieldFarm,
    StakingPosition,
    LendingPosition,
    DeFiPortfolio,
    YieldOptimizer,
    ImpermanentLossCalculator,
)

from .analytics import (
    OnChainMetrics,
    TokenAnalytics,
    WhaleTracker,
    GasOptimizer,
    NetworkHealth,
    SentimentAnalyzer,
)

__all__ = [
    # Exchange
    'Exchange',
    'ExchangeType',
    'ExchangeConfig',
    'OrderBook',
    'Trade',
    'Ticker',
    'OHLCV',
    'CentralizedExchange',
    'DecentralizedExchange',
    'ExchangeAggregator',
    # Wallet
    'Wallet',
    'WalletType',
    'TokenBalance',
    'NFTBalance',
    'WalletPortfolio',
    'WalletTracker',
    'MultiChainWallet',
    # DeFi
    'DeFiProtocol',
    'ProtocolType',
    'LiquidityPool',
    'YieldFarm',
    'StakingPosition',
    'LendingPosition',
    'DeFiPortfolio',
    'YieldOptimizer',
    'ImpermanentLossCalculator',
    # Analytics
    'OnChainMetrics',
    'TokenAnalytics',
    'WhaleTracker',
    'GasOptimizer',
    'NetworkHealth',
    'SentimentAnalyzer',
]
