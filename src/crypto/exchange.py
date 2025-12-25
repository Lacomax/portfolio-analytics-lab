"""
Cryptocurrency Exchange Integration
===================================
Unified interface for centralized and decentralized exchanges.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any, Callable
from abc import ABC, abstractmethod
import numpy as np


class ExchangeType(Enum):
    """Type of cryptocurrency exchange."""
    CENTRALIZED = "centralized"
    DECENTRALIZED = "decentralized"
    HYBRID = "hybrid"


class OrderType(Enum):
    """Order types supported by exchanges."""
    MARKET = "market"
    LIMIT = "limit"
    STOP_LOSS = "stop_loss"
    STOP_LIMIT = "stop_limit"
    TAKE_PROFIT = "take_profit"
    TRAILING_STOP = "trailing_stop"


class OrderSide(Enum):
    """Order side."""
    BUY = "buy"
    SELL = "sell"


class OrderStatus(Enum):
    """Order status."""
    PENDING = "pending"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    REJECTED = "rejected"


@dataclass
class ExchangeConfig:
    """Configuration for exchange connection."""
    api_key: str = ""
    api_secret: str = ""
    passphrase: str = ""  # For exchanges like Coinbase Pro
    testnet: bool = True
    rate_limit: int = 10  # requests per second
    timeout: int = 30  # seconds
    retry_count: int = 3
    custom_headers: Dict[str, str] = field(default_factory=dict)


@dataclass
class OrderBook:
    """Order book snapshot."""
    symbol: str
    timestamp: datetime
    bids: List[tuple]  # [(price, quantity), ...]
    asks: List[tuple]  # [(price, quantity), ...]
    exchange: str = ""

    @property
    def best_bid(self) -> Optional[float]:
        """Get best bid price."""
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> Optional[float]:
        """Get best ask price."""
        return self.asks[0][0] if self.asks else None

    @property
    def spread(self) -> Optional[float]:
        """Calculate bid-ask spread."""
        if self.best_bid and self.best_ask:
            return self.best_ask - self.best_bid
        return None

    @property
    def spread_pct(self) -> Optional[float]:
        """Calculate spread as percentage of mid price."""
        if self.best_bid and self.best_ask:
            mid = (self.best_bid + self.best_ask) / 2
            return (self.spread / mid) * 100
        return None

    @property
    def mid_price(self) -> Optional[float]:
        """Get mid price."""
        if self.best_bid and self.best_ask:
            return (self.best_bid + self.best_ask) / 2
        return None

    def depth_at_price(self, price: float, side: str = "bid") -> float:
        """Get cumulative depth at a given price level."""
        orders = self.bids if side == "bid" else self.asks
        total = 0.0
        for p, q in orders:
            if side == "bid" and p >= price:
                total += q
            elif side == "ask" and p <= price:
                total += q
        return total

    def vwap_for_quantity(self, quantity: float, side: str = "buy") -> Optional[float]:
        """Calculate VWAP for executing a given quantity."""
        orders = self.asks if side == "buy" else self.bids
        remaining = quantity
        total_cost = 0.0

        for price, qty in orders:
            fill_qty = min(remaining, qty)
            total_cost += fill_qty * price
            remaining -= fill_qty
            if remaining <= 0:
                break

        if remaining > 0:
            return None  # Insufficient liquidity

        return total_cost / quantity


@dataclass
class Trade:
    """Individual trade record."""
    id: str
    symbol: str
    timestamp: datetime
    side: OrderSide
    price: float
    quantity: float
    fee: float = 0.0
    fee_currency: str = ""
    exchange: str = ""
    order_id: str = ""

    @property
    def value(self) -> float:
        """Total trade value."""
        return self.price * self.quantity

    @property
    def net_value(self) -> float:
        """Trade value minus fees."""
        return self.value - self.fee


@dataclass
class Ticker:
    """Market ticker data."""
    symbol: str
    timestamp: datetime
    last: float
    bid: float
    ask: float
    high_24h: float
    low_24h: float
    volume_24h: float
    change_24h: float
    change_pct_24h: float
    exchange: str = ""

    @property
    def spread(self) -> float:
        """Bid-ask spread."""
        return self.ask - self.bid

    @property
    def range_24h(self) -> float:
        """24h price range."""
        return self.high_24h - self.low_24h


@dataclass
class OHLCV:
    """OHLCV candle data."""
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def typical_price(self) -> float:
        """Typical price (HLC average)."""
        return (self.high + self.low + self.close) / 3

    @property
    def range(self) -> float:
        """Price range."""
        return self.high - self.low

    @property
    def body(self) -> float:
        """Candle body size."""
        return abs(self.close - self.open)

    @property
    def is_bullish(self) -> bool:
        """Check if candle is bullish."""
        return self.close > self.open


@dataclass
class Order:
    """Order representation."""
    id: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    price: Optional[float] = None
    stop_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    average_price: float = 0.0
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    exchange: str = ""
    client_order_id: str = ""

    @property
    def is_open(self) -> bool:
        """Check if order is still open."""
        return self.status in [OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED, OrderStatus.PENDING]

    @property
    def remaining_quantity(self) -> float:
        """Get unfilled quantity."""
        return self.quantity - self.filled_quantity

    @property
    def fill_pct(self) -> float:
        """Get fill percentage."""
        if self.quantity == 0:
            return 0.0
        return (self.filled_quantity / self.quantity) * 100


class Exchange(ABC):
    """Abstract base class for cryptocurrency exchanges."""

    def __init__(self, name: str, exchange_type: ExchangeType, config: Optional[ExchangeConfig] = None):
        self.name = name
        self.exchange_type = exchange_type
        self.config = config or ExchangeConfig()
        self._connected = False
        self._last_request_time = 0.0
        self._request_count = 0

    @abstractmethod
    def connect(self) -> bool:
        """Connect to the exchange."""
        pass

    @abstractmethod
    def disconnect(self) -> bool:
        """Disconnect from the exchange."""
        pass

    @abstractmethod
    def get_ticker(self, symbol: str) -> Ticker:
        """Get ticker for a symbol."""
        pass

    @abstractmethod
    def get_order_book(self, symbol: str, depth: int = 20) -> OrderBook:
        """Get order book for a symbol."""
        pass

    @abstractmethod
    def get_trades(self, symbol: str, limit: int = 100) -> List[Trade]:
        """Get recent trades for a symbol."""
        pass

    @abstractmethod
    def get_ohlcv(self, symbol: str, timeframe: str = "1h", limit: int = 100) -> List[OHLCV]:
        """Get OHLCV candles for a symbol."""
        pass

    @abstractmethod
    def place_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Place an order."""
        pass

    @abstractmethod
    def cancel_order(self, order_id: str, symbol: str) -> bool:
        """Cancel an order."""
        pass

    @abstractmethod
    def get_order(self, order_id: str, symbol: str) -> Order:
        """Get order status."""
        pass

    @abstractmethod
    def get_open_orders(self, symbol: Optional[str] = None) -> List[Order]:
        """Get all open orders."""
        pass

    @abstractmethod
    def get_balance(self, currency: str) -> float:
        """Get balance for a currency."""
        pass

    @abstractmethod
    def get_all_balances(self) -> Dict[str, float]:
        """Get all non-zero balances."""
        pass

    @property
    def is_connected(self) -> bool:
        """Check if connected to exchange."""
        return self._connected


class CentralizedExchange(Exchange):
    """Centralized exchange implementation (Binance, Coinbase, etc.)."""

    def __init__(
        self,
        name: str,
        config: Optional[ExchangeConfig] = None,
        maker_fee: float = 0.001,
        taker_fee: float = 0.001,
    ):
        super().__init__(name, ExchangeType.CENTRALIZED, config)
        self.maker_fee = maker_fee
        self.taker_fee = taker_fee
        self._balances: Dict[str, float] = {}
        self._orders: Dict[str, Order] = {}
        self._order_books: Dict[str, OrderBook] = {}
        self._tickers: Dict[str, Ticker] = {}
        self._trades: Dict[str, List[Trade]] = {}
        self._ohlcv: Dict[str, List[OHLCV]] = {}

    def connect(self) -> bool:
        """Connect to the exchange."""
        # In real implementation, this would authenticate with the API
        self._connected = True
        return True

    def disconnect(self) -> bool:
        """Disconnect from the exchange."""
        self._connected = False
        return True

    def set_ticker(self, symbol: str, ticker: Ticker) -> None:
        """Set ticker data (for testing/simulation)."""
        self._tickers[symbol] = ticker

    def set_order_book(self, symbol: str, order_book: OrderBook) -> None:
        """Set order book data (for testing/simulation)."""
        self._order_books[symbol] = order_book

    def set_balance(self, currency: str, amount: float) -> None:
        """Set balance (for testing/simulation)."""
        self._balances[currency] = amount

    def add_ohlcv(self, symbol: str, candles: List[OHLCV]) -> None:
        """Add OHLCV data (for testing/simulation)."""
        self._ohlcv[symbol] = candles

    def get_ticker(self, symbol: str) -> Ticker:
        """Get ticker for a symbol."""
        if symbol not in self._tickers:
            # Return default ticker
            now = datetime.now()
            return Ticker(
                symbol=symbol,
                timestamp=now,
                last=0.0,
                bid=0.0,
                ask=0.0,
                high_24h=0.0,
                low_24h=0.0,
                volume_24h=0.0,
                change_24h=0.0,
                change_pct_24h=0.0,
                exchange=self.name,
            )
        return self._tickers[symbol]

    def get_order_book(self, symbol: str, depth: int = 20) -> OrderBook:
        """Get order book for a symbol."""
        if symbol not in self._order_books:
            return OrderBook(
                symbol=symbol,
                timestamp=datetime.now(),
                bids=[],
                asks=[],
                exchange=self.name,
            )
        book = self._order_books[symbol]
        return OrderBook(
            symbol=book.symbol,
            timestamp=book.timestamp,
            bids=book.bids[:depth],
            asks=book.asks[:depth],
            exchange=book.exchange,
        )

    def get_trades(self, symbol: str, limit: int = 100) -> List[Trade]:
        """Get recent trades for a symbol."""
        if symbol not in self._trades:
            return []
        return self._trades[symbol][-limit:]

    def get_ohlcv(self, symbol: str, timeframe: str = "1h", limit: int = 100) -> List[OHLCV]:
        """Get OHLCV candles for a symbol."""
        if symbol not in self._ohlcv:
            return []
        return self._ohlcv[symbol][-limit:]

    def place_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Place an order."""
        import uuid

        order_id = str(uuid.uuid4())[:8]
        order = Order(
            id=order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            stop_price=stop_price,
            status=OrderStatus.OPEN,
            exchange=self.name,
        )

        # Simulate immediate fill for market orders
        if order_type == OrderType.MARKET:
            ticker = self.get_ticker(symbol)
            fill_price = ticker.ask if side == OrderSide.BUY else ticker.bid
            if fill_price > 0:
                order.status = OrderStatus.FILLED
                order.filled_quantity = quantity
                order.average_price = fill_price
                order.updated_at = datetime.now()

        self._orders[order_id] = order
        return order

    def cancel_order(self, order_id: str, symbol: str) -> bool:
        """Cancel an order."""
        if order_id not in self._orders:
            return False

        order = self._orders[order_id]
        if not order.is_open:
            return False

        order.status = OrderStatus.CANCELLED
        order.updated_at = datetime.now()
        return True

    def get_order(self, order_id: str, symbol: str) -> Order:
        """Get order status."""
        if order_id not in self._orders:
            raise ValueError(f"Order {order_id} not found")
        return self._orders[order_id]

    def get_open_orders(self, symbol: Optional[str] = None) -> List[Order]:
        """Get all open orders."""
        orders = [o for o in self._orders.values() if o.is_open]
        if symbol:
            orders = [o for o in orders if o.symbol == symbol]
        return orders

    def get_balance(self, currency: str) -> float:
        """Get balance for a currency."""
        return self._balances.get(currency, 0.0)

    def get_all_balances(self) -> Dict[str, float]:
        """Get all non-zero balances."""
        return {k: v for k, v in self._balances.items() if v > 0}

    def calculate_fee(self, quantity: float, price: float, is_maker: bool = False) -> float:
        """Calculate trading fee."""
        fee_rate = self.maker_fee if is_maker else self.taker_fee
        return quantity * price * fee_rate


class DecentralizedExchange(Exchange):
    """Decentralized exchange implementation (Uniswap, SushiSwap, etc.)."""

    def __init__(
        self,
        name: str,
        chain: str = "ethereum",
        config: Optional[ExchangeConfig] = None,
        swap_fee: float = 0.003,  # 0.3% typical for Uniswap
    ):
        super().__init__(name, ExchangeType.DECENTRALIZED, config)
        self.chain = chain
        self.swap_fee = swap_fee
        self._pools: Dict[str, 'LiquidityPoolInfo'] = {}
        self._balances: Dict[str, float] = {}

    def connect(self) -> bool:
        """Connect to the DEX (via Web3 provider)."""
        self._connected = True
        return True

    def disconnect(self) -> bool:
        """Disconnect from the DEX."""
        self._connected = False
        return True

    def set_pool(self, pair: str, reserve0: float, reserve1: float) -> None:
        """Set liquidity pool (for testing/simulation)."""
        self._pools[pair] = LiquidityPoolInfo(
            pair=pair,
            reserve0=reserve0,
            reserve1=reserve1,
        )

    def set_balance(self, token: str, amount: float) -> None:
        """Set token balance (for testing/simulation)."""
        self._balances[token] = amount

    def get_ticker(self, symbol: str) -> Ticker:
        """Get ticker from pool price."""
        if symbol not in self._pools:
            return Ticker(
                symbol=symbol,
                timestamp=datetime.now(),
                last=0.0,
                bid=0.0,
                ask=0.0,
                high_24h=0.0,
                low_24h=0.0,
                volume_24h=0.0,
                change_24h=0.0,
                change_pct_24h=0.0,
                exchange=self.name,
            )

        pool = self._pools[symbol]
        price = pool.price

        return Ticker(
            symbol=symbol,
            timestamp=datetime.now(),
            last=price,
            bid=price * (1 - self.swap_fee),
            ask=price * (1 + self.swap_fee),
            high_24h=price * 1.05,  # Simulated
            low_24h=price * 0.95,
            volume_24h=0.0,
            change_24h=0.0,
            change_pct_24h=0.0,
            exchange=self.name,
        )

    def get_order_book(self, symbol: str, depth: int = 20) -> OrderBook:
        """DEXes don't have traditional order books - simulate from pool."""
        if symbol not in self._pools:
            return OrderBook(
                symbol=symbol,
                timestamp=datetime.now(),
                bids=[],
                asks=[],
                exchange=self.name,
            )

        pool = self._pools[symbol]
        price = pool.price

        # Simulate order book from AMM curve
        bids = []
        asks = []

        for i in range(depth):
            pct = (i + 1) * 0.001  # 0.1% increments
            bid_price = price * (1 - pct)
            ask_price = price * (1 + pct)
            # Liquidity decreases with distance from mid
            liquidity = pool.reserve1 * 0.01 / (i + 1)
            bids.append((bid_price, liquidity / bid_price))
            asks.append((ask_price, liquidity / ask_price))

        return OrderBook(
            symbol=symbol,
            timestamp=datetime.now(),
            bids=bids,
            asks=asks,
            exchange=self.name,
        )

    def get_trades(self, symbol: str, limit: int = 100) -> List[Trade]:
        """Get recent swaps."""
        return []  # Would query blockchain events

    def get_ohlcv(self, symbol: str, timeframe: str = "1h", limit: int = 100) -> List[OHLCV]:
        """Get OHLCV from price history."""
        return []  # Would aggregate from blockchain data

    def calculate_swap_output(
        self,
        amount_in: float,
        reserve_in: float,
        reserve_out: float,
    ) -> float:
        """Calculate output amount for a swap (constant product formula)."""
        amount_in_with_fee = amount_in * (1 - self.swap_fee)
        numerator = amount_in_with_fee * reserve_out
        denominator = reserve_in + amount_in_with_fee
        return numerator / denominator

    def calculate_price_impact(
        self,
        amount_in: float,
        reserve_in: float,
        reserve_out: float,
    ) -> float:
        """Calculate price impact of a swap."""
        spot_price = reserve_out / reserve_in
        output = self.calculate_swap_output(amount_in, reserve_in, reserve_out)
        effective_price = output / amount_in
        return (spot_price - effective_price) / spot_price * 100

    def place_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Execute a swap (DEX only supports market orders effectively)."""
        import uuid

        order_id = str(uuid.uuid4())[:8]

        if symbol in self._pools:
            pool = self._pools[symbol]
            if side == OrderSide.BUY:
                output = self.calculate_swap_output(
                    quantity, pool.reserve1, pool.reserve0
                )
                avg_price = quantity / output if output > 0 else 0
            else:
                output = self.calculate_swap_output(
                    quantity, pool.reserve0, pool.reserve1
                )
                avg_price = output / quantity if quantity > 0 else 0

            return Order(
                id=order_id,
                symbol=symbol,
                side=side,
                order_type=OrderType.MARKET,
                quantity=quantity,
                status=OrderStatus.FILLED,
                filled_quantity=quantity,
                average_price=avg_price,
                exchange=self.name,
            )

        return Order(
            id=order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            status=OrderStatus.REJECTED,
            exchange=self.name,
        )

    def cancel_order(self, order_id: str, symbol: str) -> bool:
        """DEX swaps are atomic - cannot be cancelled."""
        return False

    def get_order(self, order_id: str, symbol: str) -> Order:
        """DEX orders are immediate - would check transaction."""
        raise ValueError("DEX orders are atomic swaps - check transaction hash")

    def get_open_orders(self, symbol: Optional[str] = None) -> List[Order]:
        """DEX has no pending orders."""
        return []

    def get_balance(self, currency: str) -> float:
        """Get token balance."""
        return self._balances.get(currency, 0.0)

    def get_all_balances(self) -> Dict[str, float]:
        """Get all token balances."""
        return {k: v for k, v in self._balances.items() if v > 0}


@dataclass
class LiquidityPoolInfo:
    """Liquidity pool information for AMM."""
    pair: str
    reserve0: float
    reserve1: float

    @property
    def price(self) -> float:
        """Get spot price (token1/token0)."""
        if self.reserve0 == 0:
            return 0.0
        return self.reserve1 / self.reserve0

    @property
    def liquidity(self) -> float:
        """Get total liquidity (geometric mean)."""
        return np.sqrt(self.reserve0 * self.reserve1)


class ExchangeAggregator:
    """Aggregates data from multiple exchanges for best execution."""

    def __init__(self, exchanges: Optional[List[Exchange]] = None):
        self.exchanges: List[Exchange] = exchanges or []

    def add_exchange(self, exchange: Exchange) -> None:
        """Add an exchange to the aggregator."""
        self.exchanges.append(exchange)

    def remove_exchange(self, name: str) -> bool:
        """Remove an exchange by name."""
        for i, ex in enumerate(self.exchanges):
            if ex.name == name:
                self.exchanges.pop(i)
                return True
        return False

    def get_best_price(self, symbol: str, side: OrderSide) -> tuple:
        """Get best price across all exchanges."""
        best_price = None
        best_exchange = None

        for exchange in self.exchanges:
            if not exchange.is_connected:
                continue

            try:
                ticker = exchange.get_ticker(symbol)
                price = ticker.ask if side == OrderSide.BUY else ticker.bid

                if price <= 0:
                    continue

                if best_price is None:
                    best_price = price
                    best_exchange = exchange
                elif side == OrderSide.BUY and price < best_price:
                    best_price = price
                    best_exchange = exchange
                elif side == OrderSide.SELL and price > best_price:
                    best_price = price
                    best_exchange = exchange
            except Exception:
                continue

        return best_price, best_exchange

    def get_aggregated_order_book(self, symbol: str, depth: int = 20) -> OrderBook:
        """Aggregate order books from all exchanges."""
        all_bids = []
        all_asks = []

        for exchange in self.exchanges:
            if not exchange.is_connected:
                continue

            try:
                book = exchange.get_order_book(symbol, depth)
                all_bids.extend(book.bids)
                all_asks.extend(book.asks)
            except Exception:
                continue

        # Sort bids descending, asks ascending
        all_bids.sort(key=lambda x: x[0], reverse=True)
        all_asks.sort(key=lambda x: x[0])

        return OrderBook(
            symbol=symbol,
            timestamp=datetime.now(),
            bids=all_bids[:depth],
            asks=all_asks[:depth],
            exchange="aggregated",
        )

    def get_arbitrage_opportunities(self, symbol: str, min_profit_pct: float = 0.1) -> List[Dict]:
        """Find arbitrage opportunities across exchanges."""
        opportunities = []
        prices = []

        for exchange in self.exchanges:
            if not exchange.is_connected:
                continue

            try:
                ticker = exchange.get_ticker(symbol)
                if ticker.bid > 0 and ticker.ask > 0:
                    prices.append({
                        'exchange': exchange.name,
                        'bid': ticker.bid,
                        'ask': ticker.ask,
                    })
            except Exception:
                continue

        # Find arbitrage: buy low on one exchange, sell high on another
        for buy_ex in prices:
            for sell_ex in prices:
                if buy_ex['exchange'] == sell_ex['exchange']:
                    continue

                # Buy at ask, sell at bid
                buy_price = buy_ex['ask']
                sell_price = sell_ex['bid']

                if sell_price > buy_price:
                    profit_pct = (sell_price - buy_price) / buy_price * 100
                    if profit_pct >= min_profit_pct:
                        opportunities.append({
                            'buy_exchange': buy_ex['exchange'],
                            'sell_exchange': sell_ex['exchange'],
                            'buy_price': buy_price,
                            'sell_price': sell_price,
                            'profit_pct': profit_pct,
                            'symbol': symbol,
                        })

        # Sort by profit descending
        opportunities.sort(key=lambda x: x['profit_pct'], reverse=True)
        return opportunities

    def smart_order_route(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        max_slippage_pct: float = 0.5,
    ) -> List[Dict]:
        """Route order across exchanges for best execution."""
        routes = []
        remaining = quantity

        # Aggregate all available liquidity
        liquidity = []
        for exchange in self.exchanges:
            if not exchange.is_connected:
                continue

            try:
                book = exchange.get_order_book(symbol, depth=50)
                orders = book.asks if side == OrderSide.BUY else book.bids

                for price, qty in orders:
                    liquidity.append({
                        'exchange': exchange,
                        'price': price,
                        'quantity': qty,
                    })
            except Exception:
                continue

        # Sort by price (ascending for buy, descending for sell)
        liquidity.sort(key=lambda x: x['price'], reverse=(side == OrderSide.SELL))

        if not liquidity:
            return routes

        base_price = liquidity[0]['price']

        for liq in liquidity:
            if remaining <= 0:
                break

            # Check slippage
            slippage = abs(liq['price'] - base_price) / base_price * 100
            if slippage > max_slippage_pct:
                break

            fill_qty = min(remaining, liq['quantity'])
            routes.append({
                'exchange': liq['exchange'].name,
                'price': liq['price'],
                'quantity': fill_qty,
            })
            remaining -= fill_qty

        return routes
