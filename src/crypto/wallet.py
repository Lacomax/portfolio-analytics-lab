"""
Cryptocurrency Wallet Management
================================
Multi-chain wallet tracking and portfolio management.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any
import numpy as np


class WalletType(Enum):
    """Type of cryptocurrency wallet."""
    HOT = "hot"  # Software wallet, online
    COLD = "cold"  # Hardware wallet, offline
    EXCHANGE = "exchange"  # Exchange custody
    SMART_CONTRACT = "smart_contract"  # Contract-based (multisig, etc.)
    PAPER = "paper"  # Paper wallet


class Chain(Enum):
    """Blockchain networks."""
    ETHEREUM = "ethereum"
    BITCOIN = "bitcoin"
    POLYGON = "polygon"
    ARBITRUM = "arbitrum"
    OPTIMISM = "optimism"
    AVALANCHE = "avalanche"
    BSC = "bsc"
    SOLANA = "solana"
    BASE = "base"
    FANTOM = "fantom"


@dataclass
class TokenBalance:
    """Token balance in a wallet."""
    symbol: str
    name: str
    balance: float
    decimals: int = 18
    contract_address: str = ""
    chain: Chain = Chain.ETHEREUM
    price_usd: float = 0.0
    price_24h_change: float = 0.0
    logo_url: str = ""

    @property
    def value_usd(self) -> float:
        """Get USD value of holdings."""
        return self.balance * self.price_usd

    @property
    def raw_balance(self) -> int:
        """Get raw balance (with decimals)."""
        return int(self.balance * (10 ** self.decimals))


@dataclass
class NFTBalance:
    """NFT holdings in a wallet."""
    collection_name: str
    token_id: str
    name: str
    description: str = ""
    image_url: str = ""
    contract_address: str = ""
    chain: Chain = Chain.ETHEREUM
    floor_price: float = 0.0
    last_sale_price: float = 0.0
    rarity_rank: Optional[int] = None
    traits: Dict[str, Any] = field(default_factory=dict)

    @property
    def estimated_value(self) -> float:
        """Estimate value based on floor price and rarity."""
        if self.rarity_rank is None:
            return self.floor_price

        # Higher value for rarer items (lower rank = rarer)
        rarity_multiplier = 1.0
        if self.rarity_rank <= 10:
            rarity_multiplier = 5.0
        elif self.rarity_rank <= 100:
            rarity_multiplier = 2.5
        elif self.rarity_rank <= 1000:
            rarity_multiplier = 1.5

        return self.floor_price * rarity_multiplier


@dataclass
class Transaction:
    """Blockchain transaction record."""
    hash: str
    timestamp: datetime
    from_address: str
    to_address: str
    value: float
    token_symbol: str = "ETH"
    gas_used: int = 0
    gas_price: float = 0.0
    status: str = "success"
    chain: Chain = Chain.ETHEREUM
    block_number: int = 0
    method: str = ""  # Contract method called

    @property
    def gas_cost(self) -> float:
        """Calculate gas cost in native token."""
        return self.gas_used * self.gas_price / 1e9  # Convert from gwei

    @property
    def is_incoming(self) -> bool:
        """Check if this is an incoming transaction."""
        return True  # Would compare with wallet address


@dataclass
class Wallet:
    """Single blockchain wallet."""
    address: str
    chain: Chain
    wallet_type: WalletType = WalletType.HOT
    label: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    tokens: List[TokenBalance] = field(default_factory=list)
    nfts: List[NFTBalance] = field(default_factory=list)
    transactions: List[Transaction] = field(default_factory=list)

    @property
    def total_value_usd(self) -> float:
        """Get total USD value of all tokens."""
        return sum(t.value_usd for t in self.tokens)

    @property
    def nft_value_usd(self) -> float:
        """Get estimated USD value of NFTs."""
        return sum(n.estimated_value for n in self.nfts)

    @property
    def token_count(self) -> int:
        """Get number of different tokens held."""
        return len([t for t in self.tokens if t.balance > 0])

    @property
    def nft_count(self) -> int:
        """Get number of NFTs held."""
        return len(self.nfts)

    def get_token(self, symbol: str) -> Optional[TokenBalance]:
        """Get token balance by symbol."""
        for token in self.tokens:
            if token.symbol.upper() == symbol.upper():
                return token
        return None

    def get_transactions(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        token: Optional[str] = None,
    ) -> List[Transaction]:
        """Filter transactions."""
        txs = self.transactions

        if start_date:
            txs = [t for t in txs if t.timestamp >= start_date]
        if end_date:
            txs = [t for t in txs if t.timestamp <= end_date]
        if token:
            txs = [t for t in txs if t.token_symbol.upper() == token.upper()]

        return txs


@dataclass
class WalletPortfolio:
    """Portfolio summary across wallets."""
    total_value_usd: float
    token_breakdown: Dict[str, float]  # symbol -> value
    chain_breakdown: Dict[str, float]  # chain -> value
    wallet_breakdown: Dict[str, float]  # address -> value
    nft_value_usd: float = 0.0
    last_updated: datetime = field(default_factory=datetime.now)

    @property
    def top_holdings(self) -> List[tuple]:
        """Get top holdings by value."""
        sorted_tokens = sorted(
            self.token_breakdown.items(),
            key=lambda x: x[1],
            reverse=True
        )
        return sorted_tokens[:10]

    @property
    def diversification_score(self) -> float:
        """Calculate portfolio diversification (0-1, higher = more diversified)."""
        if not self.token_breakdown:
            return 0.0

        total = sum(self.token_breakdown.values())
        if total == 0:
            return 0.0

        # Use Herfindahl-Hirschman Index (HHI)
        weights = [v / total for v in self.token_breakdown.values()]
        hhi = sum(w ** 2 for w in weights)

        # Convert HHI to 0-1 scale (1/n is perfectly diversified)
        n = len(weights)
        min_hhi = 1 / n if n > 0 else 1
        max_hhi = 1  # Single asset

        if max_hhi == min_hhi:
            return 1.0

        return (max_hhi - hhi) / (max_hhi - min_hhi)


class WalletTracker:
    """Track and monitor cryptocurrency wallets."""

    def __init__(self):
        self.wallets: Dict[str, Wallet] = {}
        self._price_cache: Dict[str, float] = {}
        self._last_price_update = datetime.now()

    def add_wallet(self, wallet: Wallet) -> None:
        """Add a wallet to track."""
        key = f"{wallet.chain.value}:{wallet.address}"
        self.wallets[key] = wallet

    def remove_wallet(self, address: str, chain: Chain) -> bool:
        """Remove a wallet from tracking."""
        key = f"{chain.value}:{address}"
        if key in self.wallets:
            del self.wallets[key]
            return True
        return False

    def get_wallet(self, address: str, chain: Chain) -> Optional[Wallet]:
        """Get a wallet by address and chain."""
        key = f"{chain.value}:{address}"
        return self.wallets.get(key)

    def get_all_wallets(self, chain: Optional[Chain] = None) -> List[Wallet]:
        """Get all tracked wallets."""
        wallets = list(self.wallets.values())
        if chain:
            wallets = [w for w in wallets if w.chain == chain]
        return wallets

    def set_token_price(self, symbol: str, price: float) -> None:
        """Set token price (for testing/simulation)."""
        self._price_cache[symbol.upper()] = price

    def get_token_price(self, symbol: str) -> float:
        """Get token price from cache."""
        return self._price_cache.get(symbol.upper(), 0.0)

    def update_wallet_prices(self, wallet: Wallet) -> None:
        """Update token prices in a wallet."""
        for token in wallet.tokens:
            price = self.get_token_price(token.symbol)
            if price > 0:
                token.price_usd = price

    def get_portfolio_summary(self) -> WalletPortfolio:
        """Get aggregated portfolio summary."""
        token_breakdown: Dict[str, float] = {}
        chain_breakdown: Dict[str, float] = {}
        wallet_breakdown: Dict[str, float] = {}
        total_nft_value = 0.0

        for key, wallet in self.wallets.items():
            self.update_wallet_prices(wallet)
            wallet_value = wallet.total_value_usd
            wallet_breakdown[wallet.address] = wallet_value

            chain_name = wallet.chain.value
            chain_breakdown[chain_name] = chain_breakdown.get(chain_name, 0) + wallet_value

            for token in wallet.tokens:
                symbol = token.symbol.upper()
                token_breakdown[symbol] = token_breakdown.get(symbol, 0) + token.value_usd

            total_nft_value += wallet.nft_value_usd

        total_value = sum(wallet_breakdown.values())

        return WalletPortfolio(
            total_value_usd=total_value,
            token_breakdown=token_breakdown,
            chain_breakdown=chain_breakdown,
            wallet_breakdown=wallet_breakdown,
            nft_value_usd=total_nft_value,
            last_updated=datetime.now(),
        )

    def get_total_balance(self, symbol: str) -> float:
        """Get total balance of a token across all wallets."""
        total = 0.0
        for wallet in self.wallets.values():
            token = wallet.get_token(symbol)
            if token:
                total += token.balance
        return total

    def find_wallets_with_token(self, symbol: str, min_balance: float = 0) -> List[Wallet]:
        """Find wallets holding a specific token."""
        result = []
        for wallet in self.wallets.values():
            token = wallet.get_token(symbol)
            if token and token.balance >= min_balance:
                result.append(wallet)
        return result

    def get_transaction_history(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        chain: Optional[Chain] = None,
    ) -> List[Transaction]:
        """Get transaction history across all wallets."""
        all_txs = []
        for wallet in self.wallets.values():
            if chain and wallet.chain != chain:
                continue
            txs = wallet.get_transactions(start_date, end_date)
            all_txs.extend(txs)

        # Sort by timestamp descending
        all_txs.sort(key=lambda x: x.timestamp, reverse=True)
        return all_txs

    def calculate_realized_pnl(
        self,
        symbol: str,
        start_date: Optional[datetime] = None,
    ) -> Dict[str, float]:
        """Calculate realized P&L for a token (simplified FIFO)."""
        buys = []
        sells = []

        for wallet in self.wallets.values():
            for tx in wallet.transactions:
                if tx.token_symbol.upper() != symbol.upper():
                    continue
                if start_date and tx.timestamp < start_date:
                    continue

                # Simplified: treat incoming as buy, outgoing as sell
                if tx.is_incoming:
                    buys.append((tx.timestamp, tx.value, self.get_token_price(symbol)))
                else:
                    sells.append((tx.timestamp, tx.value, self.get_token_price(symbol)))

        total_bought = sum(b[1] for b in buys)
        total_sold = sum(s[1] for s in sells)
        total_cost = sum(b[1] * b[2] for b in buys)
        total_revenue = sum(s[1] * s[2] for s in sells)

        return {
            'total_bought': total_bought,
            'total_sold': total_sold,
            'total_cost': total_cost,
            'total_revenue': total_revenue,
            'realized_pnl': total_revenue - total_cost,
        }


class MultiChainWallet:
    """Manage wallets across multiple chains with unified view."""

    def __init__(self, primary_chain: Chain = Chain.ETHEREUM):
        self.primary_chain = primary_chain
        self.trackers: Dict[Chain, WalletTracker] = {}

        # Initialize tracker for primary chain
        self.trackers[primary_chain] = WalletTracker()

    def add_chain(self, chain: Chain) -> None:
        """Add support for a new chain."""
        if chain not in self.trackers:
            self.trackers[chain] = WalletTracker()

    def get_tracker(self, chain: Chain) -> WalletTracker:
        """Get wallet tracker for a chain."""
        if chain not in self.trackers:
            self.add_chain(chain)
        return self.trackers[chain]

    def add_wallet(self, wallet: Wallet) -> None:
        """Add a wallet to the appropriate chain tracker."""
        tracker = self.get_tracker(wallet.chain)
        tracker.add_wallet(wallet)

    def get_wallet(self, address: str, chain: Chain) -> Optional[Wallet]:
        """Get a wallet by address and chain."""
        tracker = self.get_tracker(chain)
        return tracker.get_wallet(address, chain)

    def get_all_wallets(self) -> List[Wallet]:
        """Get all wallets across all chains."""
        wallets = []
        for tracker in self.trackers.values():
            wallets.extend(tracker.get_all_wallets())
        return wallets

    def get_unified_portfolio(self) -> WalletPortfolio:
        """Get unified portfolio across all chains."""
        token_breakdown: Dict[str, float] = {}
        chain_breakdown: Dict[str, float] = {}
        wallet_breakdown: Dict[str, float] = {}
        total_nft_value = 0.0

        for chain, tracker in self.trackers.items():
            portfolio = tracker.get_portfolio_summary()

            # Merge token breakdown
            for symbol, value in portfolio.token_breakdown.items():
                token_breakdown[symbol] = token_breakdown.get(symbol, 0) + value

            # Merge chain breakdown
            for c, value in portfolio.chain_breakdown.items():
                chain_breakdown[c] = chain_breakdown.get(c, 0) + value

            # Merge wallet breakdown
            for addr, value in portfolio.wallet_breakdown.items():
                wallet_breakdown[f"{chain.value}:{addr}"] = value

            total_nft_value += portfolio.nft_value_usd

        total_value = sum(chain_breakdown.values())

        return WalletPortfolio(
            total_value_usd=total_value,
            token_breakdown=token_breakdown,
            chain_breakdown=chain_breakdown,
            wallet_breakdown=wallet_breakdown,
            nft_value_usd=total_nft_value,
            last_updated=datetime.now(),
        )

    def get_cross_chain_balance(self, symbol: str) -> Dict[Chain, float]:
        """Get balance of a token across all chains."""
        result = {}
        for chain, tracker in self.trackers.items():
            balance = tracker.get_total_balance(symbol)
            if balance > 0:
                result[chain] = balance
        return result

    def find_bridging_opportunities(self) -> List[Dict]:
        """Find tokens that could benefit from bridging."""
        opportunities = []

        # Get all tokens across chains
        tokens_by_chain: Dict[str, Dict[Chain, float]] = {}

        for chain, tracker in self.trackers.items():
            portfolio = tracker.get_portfolio_summary()
            for symbol, value in portfolio.token_breakdown.items():
                if symbol not in tokens_by_chain:
                    tokens_by_chain[symbol] = {}
                tokens_by_chain[symbol][chain] = value

        # Find tokens on multiple chains with imbalanced distribution
        for symbol, chain_values in tokens_by_chain.items():
            if len(chain_values) > 1:
                total = sum(chain_values.values())
                for chain, value in chain_values.items():
                    concentration = value / total if total > 0 else 0
                    if concentration > 0.8:  # 80% on one chain
                        opportunities.append({
                            'symbol': symbol,
                            'concentrated_chain': chain.value,
                            'concentration_pct': concentration * 100,
                            'total_value': total,
                        })

        return opportunities

    def get_gas_spent(self, chain: Optional[Chain] = None) -> Dict[str, float]:
        """Calculate total gas spent on transactions."""
        result = {}

        trackers = [self.trackers.get(chain)] if chain else list(self.trackers.values())

        for tracker in trackers:
            if not tracker:
                continue
            for wallet in tracker.get_all_wallets():
                chain_name = wallet.chain.value
                gas_spent = sum(tx.gas_cost for tx in wallet.transactions)
                result[chain_name] = result.get(chain_name, 0) + gas_spent

        return result
