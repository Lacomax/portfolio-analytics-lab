#!/usr/bin/env python3
"""
Paper Trader with IB Gateway Integration
=========================================
Uses IB Gateway for:
- Real-time prices (no 15min delay)
- Actual paper trade execution
- Latency measurement
- Same code path as live trading

Usage:
    python paper_trader_ib.py              # Interactive mode
    python paper_trader_ib.py --auto       # Auto-execute signals
    python paper_trader_ib.py --status     # Show IB account status
"""

import os
import sys
import time
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass

# Load .env
env_path = Path(__file__).parent / '.env'
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                key, val = line.split('=', 1)
                val = val.strip().strip('"').strip("'")
                if key not in os.environ:
                    os.environ[key] = val

sys.path.insert(0, str(Path(__file__).parent))

from ibkr.connector import IBKRConnector, IB_ASYNC_AVAILABLE
from ibkr.orders import OrderManager, OrderRequest, OrderType
from src.persistence.signal_store import SignalStore


@dataclass
class LatencyStats:
    """Track execution latencies."""
    order_submit_ms: float = 0
    order_fill_ms: float = 0
    price_fetch_ms: float = 0
    total_ms: float = 0


class IBPaperTrader:
    """Paper trader using IB Gateway for real execution."""

    def __init__(
        self,
        host: str = None,
        port: int = None,
        client_id: int = 10,
        min_score: float = 40.0,
        min_quality: List[str] = None,
        max_positions: int = 5
    ):
        self.host = host or os.environ.get('IB_HOST', '127.0.0.1')
        self.port = port or int(os.environ.get('IB_PORT', '4002'))
        self.client_id = client_id
        self.min_score = min_score
        self.min_quality = min_quality or ['EXCELLENT', 'GOOD']
        self.max_positions = max_positions

        self.connector: Optional[IBKRConnector] = None
        self.order_manager: Optional[OrderManager] = None
        self.signal_store = SignalStore()

        # Latency tracking
        self.latencies: List[LatencyStats] = []

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

    def _load_validated_symbols(self) -> set:
        """Load validated symbols from watchlist."""
        import json
        watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
        try:
            with open(watchlist_path, 'r') as f:
                data = json.load(f)
                symbols = set(data.get('validated', []))
                return symbols
        except Exception:
            return set()

    def connect(self) -> bool:
        """Connect to IB Gateway."""
        if not IB_ASYNC_AVAILABLE:
            print("ERROR: ib-async not installed. Run: pip install ib-async")
            return False

        print(f"Connecting to IB Gateway at {self.host}:{self.port}...")
        print(f"  Client ID: {self.client_id}")

        try:
            self.connector = IBKRConnector(
                host=self.host,
                port=self.port,
                client_id=self.client_id,
                timeout=15  # 15 second timeout
            )

            if not self.connector.connect():
                print("\nERROR: Could not connect to IB Gateway")
                print("\nTroubleshooting:")
                print("  1. Make sure IB Gateway is running")
                print("  2. Enable API: Configure > Settings > API > Enable ActiveX and Socket Clients")
                print("  3. Verify port: 4002 for paper, 4001 for live")
                print("  4. Try restarting IB Gateway")
                print("  5. Check if another app is using the same client ID")
                return False

            # Initialize order manager
            self.order_manager = OrderManager(
                self.connector.ib,
                self.connector.account_id
            )

            print(f"Connected to IB Gateway")
            print(f"  Account: {self.connector.account_id}")
            print(f"  Type: {self.connector.account_type}")

            return True

        except Exception as e:
            print(f"ERROR: Connection failed: {e}")
            return False

    def disconnect(self):
        """Disconnect from IB Gateway."""
        if self.connector:
            self.connector.disconnect()
            print("Disconnected from IB Gateway")

    def get_account_status(self) -> Dict:
        """Get IB account status."""
        if not self.connector or not self.connector.is_connected():
            return {'error': 'Not connected'}

        account_info = self.connector.get_account_summary()
        if account_info:
            return {
                'account_id': account_info.account_id,
                'net_liquidation': account_info.net_liquidation,
                'total_cash': account_info.total_cash,
                'buying_power': account_info.buying_power,
                'gross_position_value': account_info.gross_position_value,
                'available_funds': account_info.available_funds
            }
        return {'error': 'Could not fetch account info'}

    def get_positions(self) -> List[Dict]:
        """Get current IB positions."""
        if not self.connector or not self.connector.is_connected():
            return []

        positions = self.connector.get_positions()
        # connector.get_positions() returns dicts, not Position objects
        return [
            {
                'symbol': p['symbol'],
                'quantity': p['position'],
                'avg_cost': p['avg_cost'],
                'market_value': p.get('market_value')
            }
            for p in positions
        ]

    def get_price(self, symbol: str) -> Optional[float]:
        """Get real-time price from IB."""
        if not self.connector or not self.connector.is_connected():
            return None

        start = time.time()

        # Determine contract type
        if symbol.endswith('-USD'):
            # Crypto - use PAXOS exchange
            base = symbol.replace('-USD', '')
            market_data = self.connector.get_market_data(
                base, 'CRYPTO', 'PAXOS', 'USD'
            )
        else:
            # Stock
            market_data = self.connector.get_market_data(symbol, 'STK', 'SMART', 'USD')

        latency_ms = (time.time() - start) * 1000

        if market_data:
            price = market_data.get('last') or market_data.get('close')
            print(f"  [{symbol}] Price: ${price:.4f} (latency: {latency_ms:.0f}ms)")
            return price

        return None

    def execute_signal(self, signal: Dict) -> Optional[Dict]:
        """Execute a signal through IB Gateway."""
        if not self.connector or not self.connector.is_connected():
            print("ERROR: Not connected to IB")
            return None

        symbol = signal['symbol']
        direction = signal['direction']
        price = signal['price']
        stop_loss = signal['stop_loss']
        target = signal['target']

        # Check if crypto (not supported on IB paper for most)
        if symbol.endswith('-USD'):
            print(f"  SKIP: {symbol} - Crypto not supported on IB paper account")
            return None

        # Check if we already have a position
        positions = self.get_positions()
        for pos in positions:
            if pos['symbol'] == symbol:
                print(f"  SKIP: Already have position in {symbol}")
                return None

        # Check max positions
        if len(positions) >= self.max_positions:
            print(f"  SKIP: Max positions ({self.max_positions}) reached")
            return None

        # Get account info for position sizing
        account = self.get_account_status()
        if 'error' in account:
            print(f"  ERROR: {account['error']}")
            return None

        # Calculate position size (2% risk)
        equity = account['net_liquidation']
        risk_per_share = abs(price - stop_loss)
        if risk_per_share <= 0:
            risk_per_share = price * 0.08  # Default 8% stop

        risk_amount = equity * 0.02  # 2% risk
        shares = int(risk_amount / risk_per_share)

        # Cap at 20% of equity
        max_value = equity * 0.20
        max_shares = int(max_value / price)
        shares = min(shares, max_shares)

        if shares < 1:
            print(f"  SKIP: Position size too small ({shares} shares)")
            return None

        # Create contract
        contract = self.connector.create_contract(symbol, 'STK', 'SMART', 'USD')

        # Determine action
        action = 'BUY' if 'LONG' in direction.upper() else 'SELL'

        # Create order request with bracket (SL + TP)
        order_request = OrderRequest(
            contract=contract,
            action=action,
            quantity=shares,
            order_type=OrderType.MARKET,
            stop_loss=stop_loss,
            take_profit=target
        )

        # Execute order and measure latency
        print(f"\n  Executing {action} {shares} {symbol} @ ~${price:.2f}")
        print(f"    Stop: ${stop_loss:.2f}, Target: ${target:.2f}")

        start = time.time()
        order_id = self.order_manager.create_order(order_request)
        submit_latency = (time.time() - start) * 1000

        if order_id:
            # Wait for fill
            fill_start = time.time()
            status = None
            for _ in range(10):  # Wait up to 10 seconds
                time.sleep(1)
                status = self.order_manager.get_order_status(order_id)
                if status and status.status == 'Filled':
                    break

            fill_latency = (time.time() - fill_start) * 1000

            # Record latency
            latency = LatencyStats(
                order_submit_ms=submit_latency,
                order_fill_ms=fill_latency,
                total_ms=submit_latency + fill_latency
            )
            self.latencies.append(latency)

            print(f"    Order ID: {order_id}")
            print(f"    Submit latency: {submit_latency:.0f}ms")
            print(f"    Fill latency: {fill_latency:.0f}ms")

            if status:
                print(f"    Status: {status.status}")
                if status.avg_fill_price:
                    print(f"    Fill price: ${status.avg_fill_price:.2f}")
                    slippage = abs(status.avg_fill_price - price)
                    print(f"    Slippage: ${slippage:.4f} ({slippage/price*100:.3f}%)")

            return {
                'order_id': order_id,
                'symbol': symbol,
                'action': action,
                'shares': shares,
                'status': status.status if status else 'Unknown',
                'fill_price': status.avg_fill_price if status else None,
                'latency_ms': latency.total_ms
            }
        else:
            print(f"    ERROR: Order failed")
            return None

    def get_pending_signals(self) -> List[Dict]:
        """Get actionable signals from signal store."""
        signals = self.signal_store.get_actionable_signals(self.min_score)

        # Filter by quality and validated symbols
        filtered = []
        for s in signals:
            if s.get('entry_quality') not in self.min_quality:
                continue
            # Only include US stocks (skip crypto for IB)
            if s['symbol'].endswith('-USD'):
                continue
            if self.validated_symbols and s['symbol'] not in self.validated_symbols:
                continue
            filtered.append(s)

        return filtered

    def show_latency_stats(self):
        """Show latency statistics."""
        if not self.latencies:
            print("No latency data yet")
            return

        submit_times = [l.order_submit_ms for l in self.latencies]
        fill_times = [l.order_fill_ms for l in self.latencies]
        total_times = [l.total_ms for l in self.latencies]

        print("\n" + "=" * 50)
        print("LATENCY STATISTICS")
        print("=" * 50)
        print(f"Trades executed: {len(self.latencies)}")
        print(f"\nSubmit latency:")
        print(f"  Min: {min(submit_times):.0f}ms")
        print(f"  Max: {max(submit_times):.0f}ms")
        print(f"  Avg: {sum(submit_times)/len(submit_times):.0f}ms")
        print(f"\nFill latency:")
        print(f"  Min: {min(fill_times):.0f}ms")
        print(f"  Max: {max(fill_times):.0f}ms")
        print(f"  Avg: {sum(fill_times)/len(fill_times):.0f}ms")
        print(f"\nTotal latency:")
        print(f"  Min: {min(total_times):.0f}ms")
        print(f"  Max: {max(total_times):.0f}ms")
        print(f"  Avg: {sum(total_times)/len(total_times):.0f}ms")
        print("=" * 50)

    def run_auto(self, interval: int = 60):
        """Run in automatic mode."""
        print("\n" + "=" * 60)
        print("IB PAPER TRADER - Automatic Mode")
        print("=" * 60)
        print(f"Min Score: {self.min_score}")
        print(f"Min Quality: {', '.join(self.min_quality)}")
        print(f"Max Positions: {self.max_positions}")
        print(f"Check Interval: {interval}s")
        print("=" * 60)
        print("\nPress Ctrl+C to stop\n")

        consecutive_errors = 0
        max_errors = 5

        while True:
            try:
                timestamp = datetime.now().strftime("%H:%M:%S")

                # Check connection
                if not self.connector.is_connected():
                    print(f"[{timestamp}] Reconnecting to IB...")
                    if not self.connect():
                        raise ConnectionError("Could not reconnect")

                # Get signals
                signals = self.get_pending_signals()

                if signals:
                    print(f"\n[{timestamp}] Found {len(signals)} signals")
                    for signal in signals:
                        result = self.execute_signal(signal)
                        if result:
                            print(f"  EXECUTED: {result['action']} {result['shares']} {result['symbol']}")

                # Show positions
                positions = self.get_positions()
                if positions:
                    print(f"\n[{timestamp}] Open positions: {len(positions)}")

                consecutive_errors = 0
                time.sleep(interval)

            except KeyboardInterrupt:
                print("\n\nStopping...")
                self.show_latency_stats()
                break

            except Exception as e:
                consecutive_errors += 1
                print(f"\n[ERROR] {e}")

                if consecutive_errors >= max_errors:
                    print(f"[FATAL] {max_errors} consecutive errors")
                    break

                wait = min(30 * (2 ** (consecutive_errors - 1)), 300)
                print(f"[RETRY] Waiting {wait}s...")
                time.sleep(wait)

    def show_status(self):
        """Show current IB status."""
        print("\n" + "=" * 60)
        print("IB GATEWAY STATUS")
        print("=" * 60)

        # Connection status
        connected = self.connector and self.connector.is_connected()
        print(f"\nConnection: {'Connected' if connected else 'Disconnected'}")

        if not connected:
            return

        # Account info
        account = self.get_account_status()
        if 'error' not in account:
            print(f"\nAccount: {account['account_id']}")
            print(f"  Net Liquidation: ${account['net_liquidation']:,.2f}")
            print(f"  Cash: ${account['total_cash']:,.2f}")
            print(f"  Buying Power: ${account['buying_power']:,.2f}")
            print(f"  Position Value: ${account['gross_position_value']:,.2f}")

        # Positions
        positions = self.get_positions()
        print(f"\nPositions: {len(positions)}")
        for pos in positions:
            print(f"  {pos['symbol']}: {pos['quantity']} shares @ ${pos['avg_cost']:.2f}")

        print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description='IB Gateway Paper Trader')
    parser.add_argument('--auto', action='store_true', help='Auto-execute signals')
    parser.add_argument('--status', action='store_true', help='Show IB status')
    parser.add_argument('--latency', action='store_true', help='Show latency stats')
    parser.add_argument('--min-score', type=float, default=40.0)
    parser.add_argument('--interval', type=int, default=60)
    parser.add_argument('--host', type=str, default=None)
    parser.add_argument('--port', type=int, default=None)

    args = parser.parse_args()

    trader = IBPaperTrader(
        host=args.host,
        port=args.port,
        min_score=args.min_score
    )

    if not trader.connect():
        sys.exit(1)

    try:
        if args.status:
            trader.show_status()
        elif args.auto:
            trader.run_auto(interval=args.interval)
        else:
            # Interactive mode
            trader.show_status()
            print("\nUse --auto to run in automatic mode")
            print("Use --status to show account status")

    finally:
        trader.disconnect()


if __name__ == "__main__":
    main()
