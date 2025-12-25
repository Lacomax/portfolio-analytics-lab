"""
Comprehensive tests for the Cryptocurrency/DeFi integration module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from src.crypto.exchange import (
    Exchange, ExchangeType, ExchangeConfig, OrderBook, Trade, Ticker, OHLCV,
    Order, OrderType, OrderSide, OrderStatus,
    CentralizedExchange, DecentralizedExchange, ExchangeAggregator,
    LiquidityPoolInfo,
)
from src.crypto.wallet import (
    Wallet, WalletType, Chain, TokenBalance, NFTBalance, Transaction,
    WalletPortfolio, WalletTracker, MultiChainWallet,
)
from src.crypto.defi import (
    DeFiProtocol, ProtocolType, RiskLevel, LiquidityPool, LPPosition,
    YieldFarm, StakingPosition, LendingPosition, DeFiPortfolio,
    YieldOptimizer, ImpermanentLossCalculator,
)
from src.crypto.analytics import (
    OnChainMetrics, TokenAnalytics, WhaleTransaction, WhaleTracker,
    WhaleActivity, GasPrice, GasOptimizer, NetworkHealth, NetworkStatus,
    SentimentAnalyzer, SentimentLevel,
)


# ============================================================================
# Exchange Module Tests
# ============================================================================

class TestOrderBook:
    """Tests for OrderBook class."""

    def test_order_book_creation(self):
        """Test order book creation."""
        book = OrderBook(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            bids=[(50000, 1.5), (49900, 2.0), (49800, 3.0)],
            asks=[(50100, 1.0), (50200, 2.5), (50300, 1.5)],
            exchange="binance",
        )
        assert book.symbol == "BTC/USDT"
        assert len(book.bids) == 3
        assert len(book.asks) == 3

    def test_best_bid_ask(self):
        """Test best bid/ask prices."""
        book = OrderBook(
            symbol="ETH/USDT",
            timestamp=datetime.now(),
            bids=[(3000, 10), (2990, 20)],
            asks=[(3010, 5), (3020, 15)],
        )
        assert book.best_bid == 3000
        assert book.best_ask == 3010

    def test_spread_calculation(self):
        """Test spread calculations."""
        book = OrderBook(
            symbol="ETH/USDT",
            timestamp=datetime.now(),
            bids=[(3000, 10)],
            asks=[(3010, 5)],
        )
        assert book.spread == 10
        assert book.mid_price == 3005
        assert abs(book.spread_pct - 0.333) < 0.01

    def test_empty_order_book(self):
        """Test empty order book."""
        book = OrderBook(
            symbol="TEST/USDT",
            timestamp=datetime.now(),
            bids=[],
            asks=[],
        )
        assert book.best_bid is None
        assert book.best_ask is None
        assert book.spread is None

    def test_depth_at_price(self):
        """Test depth calculation at price level."""
        book = OrderBook(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            bids=[(50000, 1), (49900, 2), (49800, 3)],
            asks=[(50100, 1), (50200, 2), (50300, 3)],
        )
        assert book.depth_at_price(49900, "bid") == 3  # 1 + 2
        assert book.depth_at_price(50200, "ask") == 3  # 1 + 2

    def test_vwap_for_quantity(self):
        """Test VWAP calculation for quantity."""
        book = OrderBook(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            bids=[(50000, 1), (49900, 1)],
            asks=[(50100, 1), (50200, 1)],
        )
        # Buy 1.5 BTC: 1 @ 50100 + 0.5 @ 50200
        vwap = book.vwap_for_quantity(1.5, "buy")
        expected = (1 * 50100 + 0.5 * 50200) / 1.5
        assert abs(vwap - expected) < 0.01

    def test_insufficient_liquidity(self):
        """Test VWAP with insufficient liquidity."""
        book = OrderBook(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            bids=[],
            asks=[(50100, 1)],
        )
        assert book.vwap_for_quantity(10, "buy") is None


class TestTrade:
    """Tests for Trade class."""

    def test_trade_creation(self):
        """Test trade creation."""
        trade = Trade(
            id="t123",
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            side=OrderSide.BUY,
            price=50000,
            quantity=0.1,
            fee=5,
            fee_currency="USDT",
        )
        assert trade.value == 5000
        assert trade.net_value == 4995


class TestTicker:
    """Tests for Ticker class."""

    def test_ticker_properties(self):
        """Test ticker properties."""
        ticker = Ticker(
            symbol="ETH/USDT",
            timestamp=datetime.now(),
            last=3000,
            bid=2999,
            ask=3001,
            high_24h=3100,
            low_24h=2900,
            volume_24h=1000000,
            change_24h=50,
            change_pct_24h=1.7,
        )
        assert ticker.spread == 2
        assert ticker.range_24h == 200


class TestOHLCV:
    """Tests for OHLCV class."""

    def test_ohlcv_properties(self):
        """Test OHLCV properties."""
        candle = OHLCV(
            timestamp=datetime.now(),
            open=100,
            high=110,
            low=95,
            close=105,
            volume=1000,
        )
        assert candle.typical_price == (110 + 95 + 105) / 3
        assert candle.range == 15
        assert candle.body == 5
        assert candle.is_bullish is True


class TestOrder:
    """Tests for Order class."""

    def test_order_states(self):
        """Test order state checks."""
        order = Order(
            id="o123",
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=1.0,
            price=50000,
            status=OrderStatus.PARTIALLY_FILLED,
            filled_quantity=0.5,
        )
        assert order.is_open is True
        assert order.remaining_quantity == 0.5
        assert order.fill_pct == 50.0


class TestCentralizedExchange:
    """Tests for CentralizedExchange class."""

    @pytest.fixture
    def exchange(self):
        """Create test exchange."""
        ex = CentralizedExchange("TestExchange", maker_fee=0.001, taker_fee=0.001)
        ex.connect()
        return ex

    def test_connection(self, exchange):
        """Test exchange connection."""
        assert exchange.is_connected is True
        exchange.disconnect()
        assert exchange.is_connected is False

    def test_set_get_ticker(self, exchange):
        """Test setting and getting ticker."""
        ticker = Ticker(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            last=50000,
            bid=49990,
            ask=50010,
            high_24h=51000,
            low_24h=49000,
            volume_24h=1000,
            change_24h=500,
            change_pct_24h=1.0,
            exchange="TestExchange",
        )
        exchange.set_ticker("BTC/USDT", ticker)
        result = exchange.get_ticker("BTC/USDT")
        assert result.last == 50000

    def test_default_ticker(self, exchange):
        """Test default ticker for unknown symbol."""
        ticker = exchange.get_ticker("UNKNOWN/USDT")
        assert ticker.last == 0.0

    def test_set_get_order_book(self, exchange):
        """Test setting and getting order book."""
        book = OrderBook(
            symbol="ETH/USDT",
            timestamp=datetime.now(),
            bids=[(3000, 10)],
            asks=[(3010, 5)],
            exchange="TestExchange",
        )
        exchange.set_order_book("ETH/USDT", book)
        result = exchange.get_order_book("ETH/USDT", depth=10)
        assert result.best_bid == 3000

    def test_set_get_balance(self, exchange):
        """Test setting and getting balance."""
        exchange.set_balance("BTC", 1.5)
        exchange.set_balance("USDT", 10000)
        assert exchange.get_balance("BTC") == 1.5
        assert exchange.get_balance("ETH") == 0.0
        balances = exchange.get_all_balances()
        assert len(balances) == 2

    def test_place_market_order(self, exchange):
        """Test placing market order."""
        ticker = Ticker(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            last=50000,
            bid=49990,
            ask=50010,
            high_24h=51000,
            low_24h=49000,
            volume_24h=1000,
            change_24h=500,
            change_pct_24h=1.0,
        )
        exchange.set_ticker("BTC/USDT", ticker)

        order = exchange.place_order(
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.1,
        )
        assert order.status == OrderStatus.FILLED
        assert order.average_price == 50010

    def test_place_limit_order(self, exchange):
        """Test placing limit order."""
        order = exchange.place_order(
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=0.1,
            price=49000,
        )
        assert order.status == OrderStatus.OPEN
        assert order.price == 49000

    def test_cancel_order(self, exchange):
        """Test cancelling order."""
        order = exchange.place_order(
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=0.1,
            price=49000,
        )
        assert exchange.cancel_order(order.id, "BTC/USDT") is True
        updated = exchange.get_order(order.id, "BTC/USDT")
        assert updated.status == OrderStatus.CANCELLED

    def test_get_open_orders(self, exchange):
        """Test getting open orders."""
        exchange.place_order("BTC/USDT", OrderSide.BUY, OrderType.LIMIT, 0.1, 49000)
        exchange.place_order("ETH/USDT", OrderSide.SELL, OrderType.LIMIT, 1.0, 3100)

        all_open = exchange.get_open_orders()
        assert len(all_open) == 2

        btc_open = exchange.get_open_orders("BTC/USDT")
        assert len(btc_open) == 1

    def test_calculate_fee(self, exchange):
        """Test fee calculation."""
        fee = exchange.calculate_fee(quantity=1.0, price=50000, is_maker=False)
        assert fee == 50  # 0.1% of 50000


class TestDecentralizedExchange:
    """Tests for DecentralizedExchange class."""

    @pytest.fixture
    def dex(self):
        """Create test DEX."""
        dex = DecentralizedExchange("TestDEX", chain="ethereum", swap_fee=0.003)
        dex.connect()
        dex.set_pool("ETH/USDC", 1000, 3000000)  # 1000 ETH, 3M USDC
        return dex

    def test_pool_price(self, dex):
        """Test pool price calculation."""
        ticker = dex.get_ticker("ETH/USDC")
        assert ticker.last == 3000  # 3M / 1000

    def test_swap_output_calculation(self, dex):
        """Test swap output calculation."""
        # Swap 10 ETH for USDC
        output = dex.calculate_swap_output(10, 1000, 3000000)
        # Should get less than 30000 due to slippage and fees
        assert output < 30000
        assert output > 29000

    def test_price_impact(self, dex):
        """Test price impact calculation."""
        impact = dex.calculate_price_impact(100, 1000, 3000000)
        # 10% of pool should have significant impact
        assert impact > 5

    def test_dex_swap(self, dex):
        """Test DEX swap execution."""
        order = dex.place_order(
            symbol="ETH/USDC",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=10,
        )
        assert order.status == OrderStatus.FILLED
        assert order.average_price > 0

    def test_simulated_order_book(self, dex):
        """Test simulated order book from AMM."""
        book = dex.get_order_book("ETH/USDC", depth=10)
        assert len(book.bids) == 10
        assert len(book.asks) == 10
        # Bids should be below spot, asks above
        assert book.bids[0][0] < 3000
        assert book.asks[0][0] > 3000


class TestExchangeAggregator:
    """Tests for ExchangeAggregator class."""

    @pytest.fixture
    def aggregator(self):
        """Create test aggregator with multiple exchanges."""
        agg = ExchangeAggregator()

        ex1 = CentralizedExchange("Exchange1")
        ex1.connect()
        ex1.set_ticker("BTC/USDT", Ticker(
            symbol="BTC/USDT", timestamp=datetime.now(),
            last=50000, bid=49990, ask=50010,
            high_24h=51000, low_24h=49000,
            volume_24h=1000, change_24h=0, change_pct_24h=0,
        ))

        ex2 = CentralizedExchange("Exchange2")
        ex2.connect()
        ex2.set_ticker("BTC/USDT", Ticker(
            symbol="BTC/USDT", timestamp=datetime.now(),
            last=50050, bid=50040, ask=50060,
            high_24h=51000, low_24h=49000,
            volume_24h=1000, change_24h=0, change_pct_24h=0,
        ))

        agg.add_exchange(ex1)
        agg.add_exchange(ex2)
        return agg

    def test_best_price_buy(self, aggregator):
        """Test finding best price for buy."""
        price, exchange = aggregator.get_best_price("BTC/USDT", OrderSide.BUY)
        assert price == 50010  # Lower ask is better for buying
        assert exchange.name == "Exchange1"

    def test_best_price_sell(self, aggregator):
        """Test finding best price for sell."""
        price, exchange = aggregator.get_best_price("BTC/USDT", OrderSide.SELL)
        assert price == 50040  # Higher bid is better for selling
        assert exchange.name == "Exchange2"

    def test_arbitrage_detection(self, aggregator):
        """Test arbitrage opportunity detection."""
        opps = aggregator.get_arbitrage_opportunities("BTC/USDT", min_profit_pct=0.01)
        # Exchange1 ask (50010) vs Exchange2 bid (50040) = profit opportunity
        assert len(opps) > 0
        assert opps[0]['buy_exchange'] == "Exchange1"
        assert opps[0]['sell_exchange'] == "Exchange2"

    def test_remove_exchange(self, aggregator):
        """Test removing exchange."""
        assert aggregator.remove_exchange("Exchange1") is True
        assert aggregator.remove_exchange("NonExistent") is False
        assert len(aggregator.exchanges) == 1


# ============================================================================
# Wallet Module Tests
# ============================================================================

class TestTokenBalance:
    """Tests for TokenBalance class."""

    def test_token_balance_creation(self):
        """Test token balance creation."""
        token = TokenBalance(
            symbol="ETH",
            name="Ethereum",
            balance=10.5,
            price_usd=3000,
        )
        assert token.value_usd == 31500
        assert token.raw_balance == 10500000000000000000

    def test_zero_balance(self):
        """Test zero balance."""
        token = TokenBalance(symbol="BTC", name="Bitcoin", balance=0)
        assert token.value_usd == 0


class TestNFTBalance:
    """Tests for NFTBalance class."""

    def test_nft_value_estimation(self):
        """Test NFT value estimation with rarity."""
        nft = NFTBalance(
            collection_name="TestCollection",
            token_id="123",
            name="Rare NFT",
            floor_price=1.0,
            rarity_rank=5,
        )
        # Rank 5 should get 5x multiplier
        assert nft.estimated_value == 5.0

    def test_nft_no_rarity(self):
        """Test NFT without rarity data."""
        nft = NFTBalance(
            collection_name="TestCollection",
            token_id="456",
            name="Common NFT",
            floor_price=1.0,
        )
        assert nft.estimated_value == 1.0


class TestWallet:
    """Tests for Wallet class."""

    @pytest.fixture
    def wallet(self):
        """Create test wallet."""
        return Wallet(
            address="0x1234567890abcdef",
            chain=Chain.ETHEREUM,
            wallet_type=WalletType.HOT,
            tokens=[
                TokenBalance(symbol="ETH", name="Ethereum", balance=10, price_usd=3000),
                TokenBalance(symbol="USDC", name="USD Coin", balance=5000, price_usd=1),
            ],
            nfts=[
                NFTBalance(collection_name="Test", token_id="1", name="NFT1", floor_price=2),
            ],
        )

    def test_wallet_total_value(self, wallet):
        """Test wallet total value."""
        assert wallet.total_value_usd == 35000  # 30000 + 5000

    def test_wallet_nft_value(self, wallet):
        """Test wallet NFT value."""
        assert wallet.nft_value_usd == 2

    def test_wallet_token_count(self, wallet):
        """Test token count."""
        assert wallet.token_count == 2

    def test_get_token(self, wallet):
        """Test getting token by symbol."""
        eth = wallet.get_token("ETH")
        assert eth is not None
        assert eth.balance == 10
        assert wallet.get_token("BTC") is None


class TestWalletTracker:
    """Tests for WalletTracker class."""

    @pytest.fixture
    def tracker(self):
        """Create test tracker with wallets."""
        tracker = WalletTracker()
        tracker.set_token_price("ETH", 3000)
        tracker.set_token_price("USDC", 1)

        wallet1 = Wallet(
            address="0xabc",
            chain=Chain.ETHEREUM,
            tokens=[
                TokenBalance(symbol="ETH", name="Ethereum", balance=10),
                TokenBalance(symbol="USDC", name="USD Coin", balance=5000),
            ],
        )
        wallet2 = Wallet(
            address="0xdef",
            chain=Chain.ETHEREUM,
            tokens=[
                TokenBalance(symbol="ETH", name="Ethereum", balance=5),
            ],
        )
        tracker.add_wallet(wallet1)
        tracker.add_wallet(wallet2)
        return tracker

    def test_add_get_wallet(self, tracker):
        """Test adding and getting wallet."""
        wallet = tracker.get_wallet("0xabc", Chain.ETHEREUM)
        assert wallet is not None
        assert wallet.address == "0xabc"

    def test_get_all_wallets(self, tracker):
        """Test getting all wallets."""
        wallets = tracker.get_all_wallets()
        assert len(wallets) == 2

    def test_portfolio_summary(self, tracker):
        """Test portfolio summary."""
        summary = tracker.get_portfolio_summary()
        # 15 ETH * 3000 + 5000 USDC = 50000
        assert summary.total_value_usd == 50000
        assert "ETH" in summary.token_breakdown
        assert summary.token_breakdown["ETH"] == 45000

    def test_total_balance(self, tracker):
        """Test total balance across wallets."""
        assert tracker.get_total_balance("ETH") == 15

    def test_find_wallets_with_token(self, tracker):
        """Test finding wallets with token."""
        wallets = tracker.find_wallets_with_token("ETH", min_balance=7)
        assert len(wallets) == 1
        assert wallets[0].address == "0xabc"

    def test_remove_wallet(self, tracker):
        """Test removing wallet."""
        assert tracker.remove_wallet("0xabc", Chain.ETHEREUM) is True
        assert tracker.get_wallet("0xabc", Chain.ETHEREUM) is None


class TestWalletPortfolio:
    """Tests for WalletPortfolio class."""

    def test_diversification_score(self):
        """Test diversification score calculation."""
        # Well diversified portfolio
        portfolio = WalletPortfolio(
            total_value_usd=10000,
            token_breakdown={"ETH": 2500, "BTC": 2500, "USDC": 2500, "SOL": 2500},
            chain_breakdown={},
            wallet_breakdown={},
        )
        assert portfolio.diversification_score > 0.9

        # Concentrated portfolio
        portfolio2 = WalletPortfolio(
            total_value_usd=10000,
            token_breakdown={"ETH": 9500, "USDC": 500},
            chain_breakdown={},
            wallet_breakdown={},
        )
        assert portfolio2.diversification_score < 0.3

    def test_top_holdings(self):
        """Test top holdings."""
        portfolio = WalletPortfolio(
            total_value_usd=10000,
            token_breakdown={"ETH": 5000, "BTC": 3000, "SOL": 2000},
            chain_breakdown={},
            wallet_breakdown={},
        )
        top = portfolio.top_holdings
        assert top[0] == ("ETH", 5000)


class TestMultiChainWallet:
    """Tests for MultiChainWallet class."""

    @pytest.fixture
    def multi_wallet(self):
        """Create multi-chain wallet."""
        mw = MultiChainWallet(primary_chain=Chain.ETHEREUM)
        mw.add_chain(Chain.POLYGON)

        eth_tracker = mw.get_tracker(Chain.ETHEREUM)
        eth_tracker.set_token_price("ETH", 3000)

        poly_tracker = mw.get_tracker(Chain.POLYGON)
        poly_tracker.set_token_price("MATIC", 1)

        mw.add_wallet(Wallet(
            address="0xeth",
            chain=Chain.ETHEREUM,
            tokens=[TokenBalance(symbol="ETH", name="Ethereum", balance=10)],
        ))
        mw.add_wallet(Wallet(
            address="0xpoly",
            chain=Chain.POLYGON,
            tokens=[TokenBalance(symbol="MATIC", name="Polygon", balance=1000)],
        ))
        return mw

    def test_unified_portfolio(self, multi_wallet):
        """Test unified portfolio across chains."""
        portfolio = multi_wallet.get_unified_portfolio()
        # 10 ETH * 3000 + 1000 MATIC * 1 = 31000
        assert portfolio.total_value_usd == 31000
        assert "ethereum" in portfolio.chain_breakdown
        assert "polygon" in portfolio.chain_breakdown

    def test_cross_chain_balance(self, multi_wallet):
        """Test cross-chain balance."""
        eth_balance = multi_wallet.get_cross_chain_balance("ETH")
        assert Chain.ETHEREUM in eth_balance
        assert eth_balance[Chain.ETHEREUM] == 10


# ============================================================================
# DeFi Module Tests
# ============================================================================

class TestDeFiProtocol:
    """Tests for DeFiProtocol class."""

    def test_protocol_risk_assessment(self):
        """Test protocol risk level assessment."""
        # Safe protocol
        safe_protocol = DeFiProtocol(
            name="Aave",
            protocol_type=ProtocolType.LENDING,
            tvl=10_000_000_000,  # $10B
            apy_range=(2, 10),
            audit_score=95,
            launch_date=datetime.now() - timedelta(days=1000),
        )
        assert safe_protocol.risk_level == RiskLevel.LOW

        # Risky protocol
        risky_protocol = DeFiProtocol(
            name="NewFarm",
            protocol_type=ProtocolType.YIELD,
            tvl=100_000,  # $100k
            apy_range=(50, 500),
            audit_score=30,
            launch_date=datetime.now() - timedelta(days=30),
        )
        assert risky_protocol.risk_level == RiskLevel.VERY_HIGH


class TestLiquidityPool:
    """Tests for LiquidityPool class."""

    @pytest.fixture
    def pool(self):
        """Create test pool."""
        return LiquidityPool(
            pool_id="pool1",
            protocol="Uniswap",
            token0="ETH",
            token1="USDC",
            reserve0=1000,
            reserve1=3000000,
            fee_tier=0.003,
            tvl_usd=6000000,
            volume_24h=1000000,
            apy=25,
        )

    def test_pool_price(self, pool):
        """Test pool price calculation."""
        assert pool.price == 3000

    def test_pool_liquidity(self, pool):
        """Test liquidity calculation."""
        expected = np.sqrt(1000 * 3000000)
        assert abs(pool.liquidity - expected) < 0.01

    def test_swap_output(self, pool):
        """Test swap output calculation."""
        output = pool.calculate_output(10, "ETH")
        # Should get less than 30000 USDC
        assert output < 30000
        assert output > 29000

    def test_price_impact(self, pool):
        """Test price impact calculation."""
        # Small trade
        small_impact = pool.calculate_price_impact(1, "ETH")
        # Large trade
        large_impact = pool.calculate_price_impact(100, "ETH")
        assert large_impact > small_impact


class TestLPPosition:
    """Tests for LPPosition class."""

    def test_impermanent_loss_calculation(self):
        """Test impermanent loss calculation."""
        pool = LiquidityPool(
            pool_id="p1",
            protocol="Uniswap",
            token0="ETH",
            token1="USDC",
            reserve0=1000,
            reserve1=4000000,  # Price doubled from entry
        )
        position = LPPosition(
            pool=pool,
            lp_tokens=100,
            share_pct=1.0,
            token0_deposited=10,
            token1_deposited=20000,
            entry_price=2000,  # Entry at 2000
        )
        # Price doubled, should have IL
        assert position.impermanent_loss < 0


class TestYieldFarm:
    """Tests for YieldFarm class."""

    def test_yield_calculations(self):
        """Test yield calculations."""
        farm = YieldFarm(
            farm_id="f1",
            protocol="Convex",
            name="cvxCRV",
            stake_token="CRV",
            reward_tokens=["CVX", "CRV"],
            apy=50,
            auto_compound=True,
        )
        assert abs(farm.daily_yield - 50 / 365) < 0.01
        assert abs(farm.weekly_yield - 50 / 52) < 0.01

    def test_reward_calculation(self):
        """Test reward calculation."""
        farm = YieldFarm(
            farm_id="f1",
            protocol="Test",
            name="Test Farm",
            stake_token="TOKEN",
            reward_tokens=["REWARD"],
            apy=36.5,  # ~0.1% daily
            auto_compound=False,
        )
        rewards = farm.calculate_rewards(1000, 365)
        assert abs(rewards - 365) < 1  # ~365 rewards for 1000 staked

    def test_net_apy_after_fees(self):
        """Test APY after fees."""
        farm = YieldFarm(
            farm_id="f1",
            protocol="Test",
            name="Test Farm",
            stake_token="TOKEN",
            reward_tokens=["REWARD"],
            apy=50,
            deposit_fee=0.01,
            withdrawal_fee=0.01,
        )
        net_apy = farm.net_apy_after_fees()
        assert net_apy == 48  # 50 - 1 - 1


class TestStakingPosition:
    """Tests for StakingPosition class."""

    def test_staking_lock(self):
        """Test staking lock status."""
        locked = StakingPosition(
            protocol="Ethereum",
            token="ETH",
            staked_amount=32,
            apy=5,
            lock_until=datetime.now() + timedelta(days=30),
        )
        assert locked.is_locked is True

        unlocked = StakingPosition(
            protocol="Ethereum",
            token="ETH",
            staked_amount=32,
            apy=5,
            lock_until=datetime.now() - timedelta(days=1),
        )
        assert unlocked.is_locked is False

    def test_daily_reward(self):
        """Test daily reward calculation."""
        position = StakingPosition(
            protocol="Test",
            token="TOKEN",
            staked_amount=1000,
            apy=36.5,
        )
        # 36.5% APY = 0.1% daily
        assert abs(position.daily_reward - 1) < 0.01


class TestLendingPosition:
    """Tests for LendingPosition class."""

    def test_daily_interest(self):
        """Test daily interest calculation."""
        supply = LendingPosition(
            protocol="Aave",
            position_type="supply",
            token="USDC",
            amount=10000,
            apy=5,
        )
        borrow = LendingPosition(
            protocol="Aave",
            position_type="borrow",
            token="USDC",
            amount=5000,
            apy=8,
        )
        assert supply.daily_interest > 0
        assert borrow.daily_interest < 0


class TestDeFiPortfolio:
    """Tests for DeFiPortfolio class."""

    def test_portfolio_aggregation(self):
        """Test portfolio value aggregation."""
        pool = LiquidityPool(
            pool_id="p1",
            protocol="Uniswap",
            token0="ETH",
            token1="USDC",
            reserve0=1000,
            reserve1=3000000,
        )
        lp_position = LPPosition(
            pool=pool,
            lp_tokens=100,
            share_pct=1.0,
            token0_deposited=10,
            token1_deposited=30000,
            entry_price=3000,
        )
        staking = StakingPosition(
            protocol="Test",
            token="TOKEN",
            staked_amount=1000,
            apy=10,
        )

        portfolio = DeFiPortfolio(
            lp_positions=[lp_position],
            staking_positions=[staking],
        )
        assert portfolio.total_staked_value == 1000
        assert portfolio.total_defi_value > 0


class TestYieldOptimizer:
    """Tests for YieldOptimizer class."""

    def test_find_best_farms(self):
        """Test finding best farms."""
        optimizer = YieldOptimizer(risk_tolerance=RiskLevel.MEDIUM)

        optimizer.add_farm(YieldFarm(
            farm_id="f1", protocol="Test", name="Farm1",
            stake_token="A", reward_tokens=["B"],
            apy=50, tvl_usd=10_000_000, risk_level=RiskLevel.HIGH,
        ))
        optimizer.add_farm(YieldFarm(
            farm_id="f2", protocol="Test", name="Farm2",
            stake_token="C", reward_tokens=["D"],
            apy=30, tvl_usd=50_000_000, risk_level=RiskLevel.LOW,
        ))

        best = optimizer.find_best_farms(min_tvl=1_000_000, top_n=5)
        # Should filter out high risk farm
        assert len(best) == 1
        assert best[0].name == "Farm2"

    def test_optimal_allocation(self):
        """Test optimal allocation calculation."""
        optimizer = YieldOptimizer(risk_tolerance=RiskLevel.MEDIUM)

        optimizer.add_farm(YieldFarm(
            farm_id="f1", protocol="Test", name="Farm1",
            stake_token="A", reward_tokens=["B"],
            apy=20, tvl_usd=100_000_000, risk_level=RiskLevel.LOW,
        ))

        allocation = optimizer.calculate_optimal_allocation(
            total_capital=10000,
            max_positions=3,
        )
        assert len(allocation) > 0
        assert allocation[0]['allocation_amount'] > 0


class TestImpermanentLossCalculator:
    """Tests for ImpermanentLossCalculator class."""

    def test_il_at_price_ratios(self):
        """Test IL at various price ratios."""
        # No price change = no IL
        assert ImpermanentLossCalculator.calculate_il(1.0) == 0

        # 2x price = ~5.7% IL
        il_2x = ImpermanentLossCalculator.calculate_il_percentage(2.0)
        assert abs(il_2x - (-5.72)) < 0.1

        # 0.5x price = ~5.7% IL (symmetric)
        il_half = ImpermanentLossCalculator.calculate_il_percentage(0.5)
        assert abs(il_half - (-5.72)) < 0.1

    def test_breakeven_apy(self):
        """Test breakeven APY calculation."""
        # 2x price change over 1 year
        apy = ImpermanentLossCalculator.breakeven_apy(2.0, 365)
        assert apy > 5  # Need at least 5.7% APY

    def test_compare_strategies(self):
        """Test LP vs HODL comparison."""
        result = ImpermanentLossCalculator.compare_strategies(
            initial_value=10000,
            final_price_ratio=2.0,
            pool_apy=20,
            holding_period_days=365,
        )
        assert 'hodl_final_value' in result
        assert 'lp_final_value' in result
        assert 'impermanent_loss_pct' in result

    def test_simulate_scenarios(self):
        """Test scenario simulation."""
        scenarios = ImpermanentLossCalculator.simulate_il_scenarios(
            entry_price=3000,
            price_range=(0.5, 2.0),
            steps=10,
        )
        assert len(scenarios) == 10
        assert all('impermanent_loss_pct' in s for s in scenarios)


# ============================================================================
# Analytics Module Tests
# ============================================================================

class TestOnChainMetrics:
    """Tests for OnChainMetrics class."""

    def test_exchange_flow_signal(self):
        """Test exchange flow signal."""
        bullish = OnChainMetrics(
            symbol="BTC",
            exchange_inflow_24h=100,
            exchange_outflow_24h=200,
        )
        assert bullish.exchange_flow_signal == "bullish"

        bearish = OnChainMetrics(
            symbol="BTC",
            exchange_inflow_24h=200,
            exchange_outflow_24h=100,
        )
        assert bearish.exchange_flow_signal == "bearish"

    def test_decentralization_score(self):
        """Test decentralization score."""
        centralized = OnChainMetrics(symbol="TEST", top_10_holders_pct=80)
        assert centralized.decentralization_score == 20

        decentralized = OnChainMetrics(symbol="TEST", top_10_holders_pct=10)
        assert decentralized.decentralization_score == 90


class TestTokenAnalytics:
    """Tests for TokenAnalytics class."""

    def test_from_ath(self):
        """Test percentage from ATH."""
        token = TokenAnalytics(
            symbol="TEST",
            name="Test Token",
            current_price=50,
            ath=100,
        )
        assert token.from_ath_pct == -50

    def test_contract_risk_score(self):
        """Test contract risk score."""
        safe = TokenAnalytics(
            symbol="SAFE",
            name="Safe Token",
            is_verified=True,
            has_mint_function=False,
        )
        assert safe.contract_risk_score < 30

        risky = TokenAnalytics(
            symbol="RISKY",
            name="Risky Token",
            is_verified=False,
            has_mint_function=True,
            has_pause_function=True,
            has_blacklist=True,
        )
        assert risky.contract_risk_score > 70


class TestWhaleTracker:
    """Tests for WhaleTracker class."""

    @pytest.fixture
    def tracker(self):
        """Create whale tracker."""
        tracker = WhaleTracker(min_transaction_usd=100_000)
        tracker.add_known_whale("0xbinance", "Binance Hot Wallet")
        return tracker

    def test_add_transaction(self, tracker):
        """Test adding transactions."""
        # Below threshold
        small_tx = WhaleTransaction(
            tx_hash="0x1",
            timestamp=datetime.now(),
            from_address="0xabc",
            to_address="0xdef",
            amount=1,
            token_symbol="ETH",
            value_usd=50000,
        )
        assert tracker.add_transaction(small_tx) is False

        # Above threshold
        large_tx = WhaleTransaction(
            tx_hash="0x2",
            timestamp=datetime.now(),
            from_address="0xabc",
            to_address="0xbinance",
            amount=100,
            token_symbol="ETH",
            value_usd=300000,
        )
        assert tracker.add_transaction(large_tx) is True
        assert large_tx.to_label == "Binance Hot Wallet"

    def test_activity_summary(self, tracker):
        """Test activity summary."""
        # Add some transactions
        tracker.add_transaction(WhaleTransaction(
            tx_hash="0x1",
            timestamp=datetime.now(),
            from_address="0xabc",
            to_address="0xbinance",
            amount=100,
            token_symbol="ETH",
            value_usd=300000,
            to_label="Binance",
        ))
        tracker.add_transaction(WhaleTransaction(
            tx_hash="0x2",
            timestamp=datetime.now(),
            from_address="0xbinance",
            to_address="0xdef",
            amount=50,
            token_symbol="ETH",
            value_usd=150000,
            from_label="Binance",
        ))

        summary = tracker.get_activity_summary("ETH", hours=24)
        assert summary['transaction_count'] == 2
        assert summary['total_volume'] == 450000

    def test_alert_callback(self, tracker):
        """Test alert callback."""
        alerts = []
        tracker.register_alert(lambda tx: alerts.append(tx))

        tracker.add_transaction(WhaleTransaction(
            tx_hash="0x1",
            timestamp=datetime.now(),
            from_address="0xabc",
            to_address="0xdef",
            amount=100,
            token_symbol="ETH",
            value_usd=500000,
        ))
        assert len(alerts) == 1


class TestGasOptimizer:
    """Tests for GasOptimizer class."""

    @pytest.fixture
    def optimizer(self):
        """Create gas optimizer."""
        opt = GasOptimizer(chain="ethereum")
        # Add some price history
        for hour in range(24):
            opt.add_price(GasPrice(
                timestamp=datetime.now() - timedelta(hours=23-hour),
                slow=20 + hour,
                standard=25 + hour,
                fast=30 + hour,
                instant=40 + hour,
            ))
        return opt

    def test_estimate_cost(self, optimizer):
        """Test gas cost estimation."""
        cost = optimizer.estimate_cost("swap", gas_price_gwei=50, eth_price_usd=3000)
        assert cost['operation'] == "swap"
        assert cost['gas_limit'] == 150000
        assert cost['cost_usd'] > 0

    def test_find_optimal_time(self, optimizer):
        """Test finding optimal time."""
        result = optimizer.find_optimal_time("transfer", max_wait_hours=24)
        assert 'recommendation' in result
        assert 'current_cost' in result
        assert 'cheapest_hour' in result

    def test_batch_savings(self, optimizer):
        """Test batch transaction savings."""
        savings = optimizer.batch_transaction_savings(
            operations=["transfer", "erc20_transfer", "swap"],
            batch_gas_limit=200000,
            eth_price_usd=3000,
        )
        assert savings['individual_gas'] > savings['batch_gas']
        assert savings['savings_pct'] > 0


class TestNetworkHealth:
    """Tests for NetworkHealth class."""

    def test_congestion_level(self):
        """Test congestion level calculation."""
        health = NetworkHealth(
            chain="ethereum",
            tps=13,
            max_tps=15,
        )
        # 13/15 = 86.67%
        assert health.congestion_level > 80
        assert health.is_congested is True

    def test_gas_premium(self):
        """Test gas price premium."""
        health = NetworkHealth(
            chain="ethereum",
            current_gas_price=100,
            average_gas_price_24h=50,
        )
        assert health.gas_price_premium == 100

    def test_status_recommendation(self):
        """Test status recommendations."""
        down = NetworkHealth(chain="test", status=NetworkStatus.DOWN)
        assert "down" in down.get_status_recommendation().lower()

        healthy = NetworkHealth(
            chain="test",
            status=NetworkStatus.HEALTHY,
            tps=5,
            max_tps=15,
            current_gas_price=30,
            average_gas_price_24h=30,
        )
        assert "healthy" in healthy.get_status_recommendation().lower()


class TestSentimentAnalyzer:
    """Tests for SentimentAnalyzer class."""

    @pytest.fixture
    def analyzer(self):
        """Create sentiment analyzer."""
        analyzer = SentimentAnalyzer()
        # Add some sentiment data
        for i in range(10):
            analyzer.add_sentiment("BTC", 20 + i * 5)
            analyzer.add_sentiment("ETH", -10 + i * 3)
        analyzer.add_fear_greed(25)  # Fear
        return analyzer

    def test_current_sentiment(self, analyzer):
        """Test getting current sentiment."""
        btc = analyzer.get_current_sentiment("BTC")
        assert btc == 65  # Last value: 20 + 9*5

    def test_sentiment_trend(self, analyzer):
        """Test sentiment trend."""
        trend = analyzer.get_sentiment_trend("BTC")
        assert trend['trend'] == 'improving'
        assert trend['change'] > 0

    def test_fear_greed_level(self, analyzer):
        """Test fear/greed level."""
        assert analyzer.get_fear_greed_level() == SentimentLevel.FEAR

    def test_market_summary(self, analyzer):
        """Test market summary."""
        summary = analyzer.get_market_summary()
        assert summary['fear_greed_index'] == 25
        assert summary['total_tokens_tracked'] == 2

    def test_generate_signal(self, analyzer):
        """Test signal generation."""
        signal = analyzer.generate_signal("BTC")
        assert signal['symbol'] == "BTC"
        assert signal['signal'] in ['buy', 'sell', 'neutral']


# ============================================================================
# Integration Tests
# ============================================================================

class TestCryptoIntegration:
    """Integration tests for crypto module."""

    def test_full_trading_flow(self):
        """Test complete trading flow."""
        # Setup exchange
        exchange = CentralizedExchange("TestEx")
        exchange.connect()
        exchange.set_balance("USDT", 10000)
        exchange.set_ticker("BTC/USDT", Ticker(
            symbol="BTC/USDT",
            timestamp=datetime.now(),
            last=50000, bid=49990, ask=50010,
            high_24h=51000, low_24h=49000,
            volume_24h=1000, change_24h=0, change_pct_24h=0,
        ))

        # Place order
        order = exchange.place_order(
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.1,
        )

        assert order.status == OrderStatus.FILLED
        assert order.filled_quantity == 0.1

    def test_defi_strategy_simulation(self):
        """Test DeFi strategy simulation."""
        # Create LP position
        pool = LiquidityPool(
            pool_id="eth-usdc",
            protocol="Uniswap",
            token0="ETH",
            token1="USDC",
            reserve0=10000,
            reserve1=30000000,
            apy=25,
        )

        # Simulate LP vs HODL
        result = ImpermanentLossCalculator.compare_strategies(
            initial_value=10000,
            final_price_ratio=1.5,  # 50% price increase
            pool_apy=25,
            holding_period_days=180,
        )

        # With 25% APY over 180 days and moderate price change, LP should be competitive
        assert 'lp_outperforms' in result

    def test_multi_chain_portfolio_tracking(self):
        """Test multi-chain portfolio tracking."""
        mw = MultiChainWallet()
        mw.add_chain(Chain.POLYGON)
        mw.add_chain(Chain.ARBITRUM)

        # Add wallets on different chains
        for chain in [Chain.ETHEREUM, Chain.POLYGON, Chain.ARBITRUM]:
            tracker = mw.get_tracker(chain)
            tracker.set_token_price("ETH", 3000)
            mw.add_wallet(Wallet(
                address=f"0x{chain.value}",
                chain=chain,
                tokens=[TokenBalance(symbol="ETH", name="Ethereum", balance=1)],
            ))

        portfolio = mw.get_unified_portfolio()
        assert portfolio.total_value_usd == 9000  # 3 * 3000
        assert len(portfolio.chain_breakdown) == 3
