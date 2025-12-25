"""
Cryptocurrency Analytics
========================
On-chain metrics, whale tracking, gas optimization, and market sentiment.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Any, Callable
import numpy as np


class NetworkStatus(Enum):
    """Network health status."""
    HEALTHY = "healthy"
    CONGESTED = "congested"
    DEGRADED = "degraded"
    DOWN = "down"


class SentimentLevel(Enum):
    """Market sentiment level."""
    EXTREME_FEAR = "extreme_fear"
    FEAR = "fear"
    NEUTRAL = "neutral"
    GREED = "greed"
    EXTREME_GREED = "extreme_greed"


class WhaleActivity(Enum):
    """Type of whale activity."""
    ACCUMULATION = "accumulation"
    DISTRIBUTION = "distribution"
    NEUTRAL = "neutral"
    TRANSFER = "transfer"


@dataclass
class OnChainMetrics:
    """On-chain metrics for a cryptocurrency."""
    symbol: str
    timestamp: datetime = field(default_factory=datetime.now)

    # Address metrics
    active_addresses_24h: int = 0
    new_addresses_24h: int = 0
    total_addresses: int = 0

    # Transaction metrics
    transaction_count_24h: int = 0
    transaction_volume_24h: float = 0.0
    average_transaction_value: float = 0.0
    median_transaction_value: float = 0.0

    # Supply metrics
    circulating_supply: float = 0.0
    total_supply: float = 0.0
    max_supply: Optional[float] = None
    inflation_rate: float = 0.0

    # Holder distribution
    top_10_holders_pct: float = 0.0
    top_100_holders_pct: float = 0.0
    holder_count: int = 0

    # Exchange flows
    exchange_inflow_24h: float = 0.0
    exchange_outflow_24h: float = 0.0
    exchange_reserve: float = 0.0

    # Mining/Staking metrics
    hash_rate: float = 0.0
    staking_ratio: float = 0.0
    validator_count: int = 0

    @property
    def net_exchange_flow(self) -> float:
        """Net flow to/from exchanges."""
        return self.exchange_inflow_24h - self.exchange_outflow_24h

    @property
    def exchange_flow_signal(self) -> str:
        """Interpret exchange flow as signal."""
        net = self.net_exchange_flow
        if net > 0:
            return "bearish"  # Coins moving to exchanges (selling pressure)
        elif net < 0:
            return "bullish"  # Coins leaving exchanges (accumulation)
        return "neutral"

    @property
    def supply_in_circulation_pct(self) -> float:
        """Percentage of supply in circulation."""
        if self.total_supply == 0:
            return 0.0
        return (self.circulating_supply / self.total_supply) * 100

    @property
    def decentralization_score(self) -> float:
        """Score based on holder distribution (0-100)."""
        # Lower concentration = higher decentralization
        if self.top_10_holders_pct == 0:
            return 50.0  # Unknown

        # Penalize high concentration
        score = 100 - self.top_10_holders_pct
        return max(0, min(100, score))

    @property
    def network_activity_score(self) -> float:
        """Score based on network activity (0-100)."""
        # Normalize based on typical crypto network activity
        address_score = min(100, (self.active_addresses_24h / 100000) * 50)
        tx_score = min(100, (self.transaction_count_24h / 500000) * 50)
        return address_score + tx_score

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'symbol': self.symbol,
            'timestamp': self.timestamp.isoformat(),
            'active_addresses_24h': self.active_addresses_24h,
            'transaction_count_24h': self.transaction_count_24h,
            'transaction_volume_24h': self.transaction_volume_24h,
            'net_exchange_flow': self.net_exchange_flow,
            'exchange_flow_signal': self.exchange_flow_signal,
            'decentralization_score': self.decentralization_score,
            'network_activity_score': self.network_activity_score,
        }


@dataclass
class TokenAnalytics:
    """Token-specific analytics."""
    symbol: str
    name: str
    contract_address: str = ""
    chain: str = "ethereum"

    # Price data
    current_price: float = 0.0
    price_24h_change: float = 0.0
    price_7d_change: float = 0.0
    price_30d_change: float = 0.0
    ath: float = 0.0
    ath_date: Optional[datetime] = None
    atl: float = 0.0
    atl_date: Optional[datetime] = None

    # Market data
    market_cap: float = 0.0
    fully_diluted_valuation: float = 0.0
    volume_24h: float = 0.0

    # Token metrics
    holders: int = 0
    transfers_24h: int = 0
    liquidity_usd: float = 0.0

    # Contract info
    is_verified: bool = False
    is_proxy: bool = False
    has_mint_function: bool = False
    has_pause_function: bool = False
    has_blacklist: bool = False
    owner_address: str = ""

    @property
    def from_ath_pct(self) -> float:
        """Percentage from all-time high."""
        if self.ath == 0:
            return 0.0
        return ((self.current_price - self.ath) / self.ath) * 100

    @property
    def from_atl_pct(self) -> float:
        """Percentage from all-time low."""
        if self.atl == 0:
            return 0.0
        return ((self.current_price - self.atl) / self.atl) * 100

    @property
    def volume_to_mcap_ratio(self) -> float:
        """Volume to market cap ratio."""
        if self.market_cap == 0:
            return 0.0
        return self.volume_24h / self.market_cap

    @property
    def fdv_to_mcap_ratio(self) -> float:
        """FDV to market cap ratio."""
        if self.market_cap == 0:
            return 0.0
        return self.fully_diluted_valuation / self.market_cap

    @property
    def contract_risk_score(self) -> float:
        """Risk score based on contract features (0-100, lower = safer)."""
        score = 0

        if not self.is_verified:
            score += 30
        if self.has_mint_function:
            score += 20
        if self.has_pause_function:
            score += 15
        if self.has_blacklist:
            score += 15
        if self.is_proxy:
            score += 10  # Upgradeable = some risk
        if self.owner_address != "":
            score += 10  # Has owner = centralization

        return min(100, score)

    @property
    def liquidity_score(self) -> float:
        """Liquidity score (0-100)."""
        # Based on liquidity relative to market cap
        if self.market_cap == 0:
            return 0.0

        ratio = self.liquidity_usd / self.market_cap
        # 10% liquidity = 100 score
        return min(100, ratio * 1000)


@dataclass
class WhaleTransaction:
    """Large transaction by a whale."""
    tx_hash: str
    timestamp: datetime
    from_address: str
    to_address: str
    amount: float
    token_symbol: str
    value_usd: float
    from_label: str = ""  # e.g., "Binance Hot Wallet"
    to_label: str = ""
    tx_type: str = ""  # transfer, swap, stake, etc.

    @property
    def is_exchange_deposit(self) -> bool:
        """Check if this is a deposit to exchange."""
        exchange_keywords = ['binance', 'coinbase', 'kraken', 'ftx', 'kucoin']
        return any(kw in self.to_label.lower() for kw in exchange_keywords)

    @property
    def is_exchange_withdrawal(self) -> bool:
        """Check if this is a withdrawal from exchange."""
        exchange_keywords = ['binance', 'coinbase', 'kraken', 'ftx', 'kucoin']
        return any(kw in self.from_label.lower() for kw in exchange_keywords)


class WhaleTracker:
    """Track whale activity for cryptocurrencies."""

    def __init__(self, min_transaction_usd: float = 100_000):
        self.min_transaction_usd = min_transaction_usd
        self.transactions: List[WhaleTransaction] = []
        self.known_whales: Dict[str, str] = {}  # address -> label
        self.alert_callbacks: List[Callable] = []

    def add_known_whale(self, address: str, label: str) -> None:
        """Add a known whale address."""
        self.known_whales[address.lower()] = label

    def get_whale_label(self, address: str) -> str:
        """Get label for a whale address."""
        return self.known_whales.get(address.lower(), "Unknown Whale")

    def add_transaction(self, tx: WhaleTransaction) -> bool:
        """Add a whale transaction if it meets threshold."""
        if tx.value_usd < self.min_transaction_usd:
            return False

        # Add labels if known
        if not tx.from_label:
            tx.from_label = self.get_whale_label(tx.from_address)
        if not tx.to_label:
            tx.to_label = self.get_whale_label(tx.to_address)

        self.transactions.append(tx)

        # Trigger alerts
        for callback in self.alert_callbacks:
            try:
                callback(tx)
            except Exception:
                pass

        return True

    def register_alert(self, callback: Callable) -> None:
        """Register alert callback for whale transactions."""
        self.alert_callbacks.append(callback)

    def get_transactions(
        self,
        token: Optional[str] = None,
        hours: int = 24,
        min_value: Optional[float] = None,
    ) -> List[WhaleTransaction]:
        """Get whale transactions with filters."""
        cutoff = datetime.now() - timedelta(hours=hours)
        txs = [t for t in self.transactions if t.timestamp >= cutoff]

        if token:
            txs = [t for t in txs if t.token_symbol.upper() == token.upper()]
        if min_value:
            txs = [t for t in txs if t.value_usd >= min_value]

        return sorted(txs, key=lambda t: t.timestamp, reverse=True)

    def get_activity_summary(self, token: str, hours: int = 24) -> Dict[str, Any]:
        """Get whale activity summary for a token."""
        txs = self.get_transactions(token, hours)

        if not txs:
            return {
                'token': token,
                'period_hours': hours,
                'transaction_count': 0,
                'total_volume': 0,
                'activity': WhaleActivity.NEUTRAL.value,
            }

        total_volume = sum(t.value_usd for t in txs)
        exchange_deposits = sum(t.value_usd for t in txs if t.is_exchange_deposit)
        exchange_withdrawals = sum(t.value_usd for t in txs if t.is_exchange_withdrawal)

        # Determine activity type
        if exchange_deposits > exchange_withdrawals * 1.5:
            activity = WhaleActivity.DISTRIBUTION
        elif exchange_withdrawals > exchange_deposits * 1.5:
            activity = WhaleActivity.ACCUMULATION
        else:
            activity = WhaleActivity.NEUTRAL

        return {
            'token': token,
            'period_hours': hours,
            'transaction_count': len(txs),
            'total_volume': total_volume,
            'exchange_deposits': exchange_deposits,
            'exchange_withdrawals': exchange_withdrawals,
            'net_exchange_flow': exchange_deposits - exchange_withdrawals,
            'activity': activity.value,
            'largest_transaction': max(txs, key=lambda t: t.value_usd).value_usd,
        }

    def get_top_whales(self, token: str, hours: int = 24, top_n: int = 10) -> List[Dict]:
        """Get top whale addresses by volume."""
        txs = self.get_transactions(token, hours)

        # Aggregate by address
        whale_volumes: Dict[str, Dict] = {}
        for tx in txs:
            for addr, label in [(tx.from_address, tx.from_label), (tx.to_address, tx.to_label)]:
                if addr not in whale_volumes:
                    whale_volumes[addr] = {'label': label, 'volume': 0, 'tx_count': 0}
                whale_volumes[addr]['volume'] += tx.value_usd
                whale_volumes[addr]['tx_count'] += 1

        # Sort by volume
        sorted_whales = sorted(
            [{'address': addr, **data} for addr, data in whale_volumes.items()],
            key=lambda x: x['volume'],
            reverse=True,
        )

        return sorted_whales[:top_n]


@dataclass
class GasPrice:
    """Gas price data point."""
    timestamp: datetime
    slow: float  # Low priority (gwei)
    standard: float  # Medium priority
    fast: float  # High priority
    instant: float  # Highest priority
    base_fee: float = 0.0
    priority_fee: float = 0.0

    @property
    def average(self) -> float:
        """Average gas price."""
        return (self.slow + self.standard + self.fast + self.instant) / 4


class GasOptimizer:
    """Optimize gas usage for Ethereum transactions."""

    def __init__(self, chain: str = "ethereum"):
        self.chain = chain
        self.price_history: List[GasPrice] = []
        self.typical_gas_costs = {
            'transfer': 21000,
            'erc20_transfer': 65000,
            'swap': 150000,
            'add_liquidity': 200000,
            'remove_liquidity': 180000,
            'stake': 100000,
            'claim_rewards': 80000,
            'nft_mint': 120000,
            'contract_deploy': 1000000,
        }

    def add_price(self, price: GasPrice) -> None:
        """Add gas price data point."""
        self.price_history.append(price)

    def get_current_price(self) -> Optional[GasPrice]:
        """Get most recent gas price."""
        if not self.price_history:
            return None
        return self.price_history[-1]

    def get_average_price(self, hours: int = 24) -> Optional[GasPrice]:
        """Get average gas price over period."""
        if not self.price_history:
            return None

        cutoff = datetime.now() - timedelta(hours=hours)
        recent = [p for p in self.price_history if p.timestamp >= cutoff]

        if not recent:
            return None

        return GasPrice(
            timestamp=datetime.now(),
            slow=np.mean([p.slow for p in recent]),
            standard=np.mean([p.standard for p in recent]),
            fast=np.mean([p.fast for p in recent]),
            instant=np.mean([p.instant for p in recent]),
            base_fee=np.mean([p.base_fee for p in recent]),
            priority_fee=np.mean([p.priority_fee for p in recent]),
        )

    def estimate_cost(
        self,
        operation: str,
        gas_price_gwei: Optional[float] = None,
        eth_price_usd: float = 2000,
    ) -> Dict[str, float]:
        """Estimate gas cost for an operation."""
        gas_limit = self.typical_gas_costs.get(operation, 100000)

        current = self.get_current_price()
        if gas_price_gwei is None and current:
            gas_price_gwei = current.standard
        elif gas_price_gwei is None:
            gas_price_gwei = 30  # Default fallback

        gas_cost_eth = (gas_limit * gas_price_gwei) / 1e9
        gas_cost_usd = gas_cost_eth * eth_price_usd

        return {
            'operation': operation,
            'gas_limit': gas_limit,
            'gas_price_gwei': gas_price_gwei,
            'cost_eth': gas_cost_eth,
            'cost_usd': gas_cost_usd,
        }

    def find_optimal_time(
        self,
        operation: str,
        max_wait_hours: int = 24,
        eth_price_usd: float = 2000,
    ) -> Dict[str, Any]:
        """Find optimal time to execute transaction based on historical gas prices."""
        if len(self.price_history) < 2:
            current = self.get_current_price()
            return {
                'recommendation': 'now',
                'current_cost': self.estimate_cost(operation, eth_price_usd=eth_price_usd),
                'reason': 'Insufficient historical data',
            }

        cutoff = datetime.now() - timedelta(hours=max_wait_hours)
        recent = [p for p in self.price_history if p.timestamp >= cutoff]

        if not recent:
            recent = self.price_history

        # Find patterns by hour
        hourly_avg: Dict[int, List[float]] = {i: [] for i in range(24)}
        for price in recent:
            hour = price.timestamp.hour
            hourly_avg[hour].append(price.standard)

        # Find cheapest hour
        avg_by_hour = {
            hour: np.mean(prices) if prices else float('inf')
            for hour, prices in hourly_avg.items()
        }
        cheapest_hour = min(avg_by_hour, key=avg_by_hour.get)
        cheapest_avg = avg_by_hour[cheapest_hour]

        current_price = recent[-1].standard if recent else 30
        potential_savings = ((current_price - cheapest_avg) / current_price) * 100

        return {
            'current_gas_price': current_price,
            'cheapest_hour': cheapest_hour,
            'cheapest_avg_price': cheapest_avg,
            'potential_savings_pct': potential_savings,
            'recommendation': 'wait' if potential_savings > 20 else 'now',
            'current_cost': self.estimate_cost(operation, current_price, eth_price_usd),
            'optimal_cost': self.estimate_cost(operation, cheapest_avg, eth_price_usd),
        }

    def batch_transaction_savings(
        self,
        operations: List[str],
        batch_gas_limit: int,
        eth_price_usd: float = 2000,
    ) -> Dict[str, Any]:
        """Calculate savings from batching multiple operations."""
        current = self.get_current_price()
        gas_price = current.standard if current else 30

        individual_gas = sum(self.typical_gas_costs.get(op, 100000) for op in operations)
        individual_cost_eth = (individual_gas * gas_price) / 1e9

        batch_cost_eth = (batch_gas_limit * gas_price) / 1e9

        savings_eth = individual_cost_eth - batch_cost_eth
        savings_pct = (savings_eth / individual_cost_eth) * 100 if individual_cost_eth > 0 else 0

        return {
            'operations': operations,
            'individual_gas': individual_gas,
            'batch_gas': batch_gas_limit,
            'individual_cost_eth': individual_cost_eth,
            'batch_cost_eth': batch_cost_eth,
            'savings_eth': savings_eth,
            'savings_usd': savings_eth * eth_price_usd,
            'savings_pct': savings_pct,
        }


@dataclass
class NetworkHealth:
    """Blockchain network health metrics."""
    chain: str
    timestamp: datetime = field(default_factory=datetime.now)
    status: NetworkStatus = NetworkStatus.HEALTHY

    # Block metrics
    block_height: int = 0
    block_time_seconds: float = 0.0
    blocks_per_day: int = 0

    # Transaction metrics
    pending_transactions: int = 0
    tps: float = 0.0  # Transactions per second
    max_tps: float = 0.0

    # Gas/Fee metrics
    current_gas_price: float = 0.0
    average_gas_price_24h: float = 0.0

    # Node metrics
    node_count: int = 0
    peer_count: int = 0

    # Finality
    finality_time_seconds: float = 0.0

    @property
    def congestion_level(self) -> float:
        """Network congestion level (0-100)."""
        if self.max_tps == 0:
            return 50  # Unknown

        utilization = (self.tps / self.max_tps) * 100
        return min(100, utilization)

    @property
    def is_congested(self) -> bool:
        """Check if network is congested."""
        return self.congestion_level > 80

    @property
    def gas_price_premium(self) -> float:
        """Premium over average gas price."""
        if self.average_gas_price_24h == 0:
            return 0

        return ((self.current_gas_price - self.average_gas_price_24h) /
                self.average_gas_price_24h) * 100

    def get_status_recommendation(self) -> str:
        """Get recommendation based on network status."""
        if self.status == NetworkStatus.DOWN:
            return "Network is down. Do not attempt transactions."
        elif self.status == NetworkStatus.DEGRADED:
            return "Network is degraded. Expect delays and higher fees."
        elif self.is_congested:
            return "Network is congested. Consider waiting or using higher gas."
        elif self.gas_price_premium > 50:
            return "Gas prices are elevated. Consider waiting for lower fees."
        else:
            return "Network is healthy. Good time for transactions."


class SentimentAnalyzer:
    """Analyze crypto market sentiment from various sources."""

    def __init__(self):
        self.sentiment_data: Dict[str, List[tuple]] = {}  # symbol -> [(timestamp, score)]
        self.fear_greed_history: List[tuple] = []  # [(timestamp, score)]

    def add_sentiment(self, symbol: str, score: float, timestamp: Optional[datetime] = None) -> None:
        """Add sentiment data point (-100 to 100)."""
        ts = timestamp or datetime.now()
        if symbol not in self.sentiment_data:
            self.sentiment_data[symbol] = []
        self.sentiment_data[symbol].append((ts, max(-100, min(100, score))))

    def add_fear_greed(self, score: float, timestamp: Optional[datetime] = None) -> None:
        """Add fear/greed index data point (0-100)."""
        ts = timestamp or datetime.now()
        self.fear_greed_history.append((ts, max(0, min(100, score))))

    def get_current_sentiment(self, symbol: str) -> Optional[float]:
        """Get most recent sentiment for a symbol."""
        if symbol not in self.sentiment_data or not self.sentiment_data[symbol]:
            return None
        return self.sentiment_data[symbol][-1][1]

    def get_sentiment_trend(self, symbol: str, hours: int = 24) -> Dict[str, Any]:
        """Get sentiment trend over period."""
        if symbol not in self.sentiment_data:
            return {'symbol': symbol, 'data_points': 0}

        cutoff = datetime.now() - timedelta(hours=hours)
        recent = [(ts, score) for ts, score in self.sentiment_data[symbol] if ts >= cutoff]

        if not recent:
            return {'symbol': symbol, 'data_points': 0}

        scores = [s for _, s in recent]
        first_score = scores[0]
        last_score = scores[-1]

        return {
            'symbol': symbol,
            'data_points': len(recent),
            'current': last_score,
            'average': np.mean(scores),
            'min': min(scores),
            'max': max(scores),
            'std': np.std(scores),
            'change': last_score - first_score,
            'trend': 'improving' if last_score > first_score else 'declining',
        }

    def get_fear_greed_level(self) -> SentimentLevel:
        """Get current fear/greed level."""
        if not self.fear_greed_history:
            return SentimentLevel.NEUTRAL

        score = self.fear_greed_history[-1][1]

        if score <= 20:
            return SentimentLevel.EXTREME_FEAR
        elif score <= 40:
            return SentimentLevel.FEAR
        elif score <= 60:
            return SentimentLevel.NEUTRAL
        elif score <= 80:
            return SentimentLevel.GREED
        else:
            return SentimentLevel.EXTREME_GREED

    def get_market_summary(self) -> Dict[str, Any]:
        """Get overall market sentiment summary."""
        all_sentiments = []
        for symbol, data in self.sentiment_data.items():
            if data:
                all_sentiments.append(data[-1][1])

        fear_greed = self.fear_greed_history[-1][1] if self.fear_greed_history else 50

        return {
            'fear_greed_index': fear_greed,
            'fear_greed_level': self.get_fear_greed_level().value,
            'average_sentiment': np.mean(all_sentiments) if all_sentiments else 0,
            'tokens_bullish': sum(1 for s in all_sentiments if s > 20),
            'tokens_bearish': sum(1 for s in all_sentiments if s < -20),
            'tokens_neutral': sum(1 for s in all_sentiments if -20 <= s <= 20),
            'total_tokens_tracked': len(all_sentiments),
        }

    def generate_signal(self, symbol: str) -> Dict[str, Any]:
        """Generate trading signal based on sentiment."""
        trend = self.get_sentiment_trend(symbol)
        fear_greed = self.get_fear_greed_level()

        if trend.get('data_points', 0) == 0:
            return {
                'symbol': symbol,
                'signal': 'neutral',
                'confidence': 0,
                'reason': 'Insufficient data',
            }

        current = trend['current']
        change = trend.get('change', 0)

        # Contrarian signals at extremes
        if fear_greed == SentimentLevel.EXTREME_FEAR and current < -50:
            return {
                'symbol': symbol,
                'signal': 'buy',
                'confidence': 70,
                'reason': 'Extreme fear - potential bottom',
            }
        elif fear_greed == SentimentLevel.EXTREME_GREED and current > 50:
            return {
                'symbol': symbol,
                'signal': 'sell',
                'confidence': 70,
                'reason': 'Extreme greed - potential top',
            }

        # Momentum signals
        if current > 30 and change > 20:
            return {
                'symbol': symbol,
                'signal': 'buy',
                'confidence': 50,
                'reason': 'Positive momentum',
            }
        elif current < -30 and change < -20:
            return {
                'symbol': symbol,
                'signal': 'sell',
                'confidence': 50,
                'reason': 'Negative momentum',
            }

        return {
            'symbol': symbol,
            'signal': 'neutral',
            'confidence': 30,
            'reason': 'No strong signals',
        }
