#!/usr/bin/env python3
"""
TRADING ENGINE
==============
Main trading engine that orchestrates all components

Modes:
- BACKTEST: Historical testing
- PAPER: Paper trading with live data
- LIVE: Live trading with real money
- NOTIFY_ONLY: Generate signals but only send notifications

Features:
- Strategy management
- Signal generation
- Order execution (auto or manual approval)
- Position management
- Risk management
- Performance tracking
- Telegram notifications
- Professional logging
"""

import asyncio
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum

try:
    from ib_async import IB, Contract
    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False

# Import our modules
from ibkr import IBKRConnector, OrderManager, PositionManager, DataFeed
from notifications import TelegramBot, NotificationManager
from utils.logger import TradingLogger
from metrics import MetricsCalculator


class TradingMode(Enum):
    """Trading mode enumeration"""
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"
    NOTIFY_ONLY = "notify_only"


class ExecutionMode(Enum):
    """Execution mode enumeration"""
    AUTOMATIC = "automatic"  # Execute automatically
    MANUAL_APPROVAL = "manual_approval"  # Require Telegram approval
    NOTIFY_ONLY = "notify_only"  # Only send notifications


@dataclass
class TradingConfig:
    """Trading engine configuration"""
    # Mode
    mode: str = "paper"  # backtest, paper, live, notify_only
    execution_mode: str = "automatic"  # automatic, manual_approval, notify_only

    # Capital management
    initial_capital: float = 100000.0
    max_position_size: float = 0.3  # 30% of capital per position
    max_positions: int = 3
    risk_per_trade: float = 0.015  # 1.5% risk per trade

    # Interactive Brokers
    ib_host: str = "127.0.0.1"
    ib_port: int = 7497  # 7497 for TWS paper, 4002 for Gateway paper
    ib_client_id: int = 1
    ib_account: Optional[str] = None

    # Telegram
    telegram_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_enabled: bool = True

    # Logging
    log_dir: str = "logs"
    log_level: str = "INFO"

    # Trading hours
    trading_start_time: str = "08:00"
    trading_end_time: str = "22:00"
    timezone: str = "Europe/Berlin"


class TradingEngine:
    """
    Main trading engine

    Orchestrates all trading operations
    """

    def __init__(self, config: TradingConfig):
        """
        Initialize trading engine

        Args:
            config: Trading configuration
        """
        self.config = config
        self.mode = TradingMode(config.mode)
        self.execution_mode = ExecutionMode(config.execution_mode)

        # Initialize components
        self.logger = TradingLogger(log_dir=config.log_dir, level=config.log_level)
        self.logger.log_system_status(
            status="INITIALIZING",
            capital=config.initial_capital,
            positions=0,
            open_orders=0,
            connection_status="INITIALIZING"
        )

        # Interactive Brokers (if needed)
        self.ib_connector: Optional[IBKRConnector] = None
        self.order_manager: Optional[OrderManager] = None
        self.position_manager: Optional[PositionManager] = None
        self.data_feed: Optional[DataFeed] = None

        if self.mode in [TradingMode.PAPER, TradingMode.LIVE]:
            self._initialize_ib()

        # Telegram (if enabled)
        self.telegram_bot: Optional[TelegramBot] = None
        self.notification_manager: Optional[NotificationManager] = None

        if config.telegram_enabled and config.telegram_token:
            self._initialize_telegram()

        # State
        self.running = False
        self.current_capital = config.initial_capital
        self.active_positions: Dict[str, Any] = {}
        self.pending_signals: List[Dict] = []  # For manual approval

        # Performance tracking
        self.metrics_calculator = MetricsCalculator()
        self.trades_history: List[Dict] = []
        self.daily_pnl: float = 0.0

    def _initialize_ib(self):
        """Initialize Interactive Brokers connection"""
        if not IB_ASYNC_AVAILABLE:
            raise ImportError("ib-async required for paper/live trading")

        try:
            self.ib_connector = IBKRConnector(
                host=self.config.ib_host,
                port=self.config.ib_port,
                client_id=self.config.ib_client_id,
                account_id=self.config.ib_account,
                readonly=(self.mode == TradingMode.NOTIFY_ONLY)
            )

            if self.ib_connector.connect():
                self.order_manager = OrderManager(self.ib_connector.ib, self.config.ib_account)
                self.position_manager = PositionManager(self.ib_connector.ib, self.config.ib_account)
                self.data_feed = DataFeed(self.ib_connector.ib)

                self.logger.log_connection_event(
                    "CONNECTED",
                    "Interactive Brokers",
                    f"Mode: {self.mode.value}"
                )
            else:
                raise ConnectionError("Failed to connect to Interactive Brokers")

        except Exception as e:
            self.logger.log_error_with_context(
                e,
                context={'component': 'IB_initialization', 'mode': self.mode.value},
                critical=True
            )
            raise

    def _initialize_telegram(self):
        """Initialize Telegram bot"""
        try:
            self.telegram_bot = TelegramBot(
                token=self.config.telegram_token,
                chat_id=self.config.telegram_chat_id
            )

            self.notification_manager = NotificationManager(self.telegram_bot)

            # Start bot in background
            asyncio.create_task(self.telegram_bot.start())

            self.logger.get_logger().info("Telegram bot initialized")

        except Exception as e:
            self.logger.log_error_with_context(
                e,
                context={'component': 'Telegram_initialization'},
                critical=False
            )
            # Continue without Telegram
            self.config.telegram_enabled = False

    def start(self):
        """Start trading engine"""
        self.logger.get_logger().info(
            f"Starting trading engine | Mode: {self.mode.value} | "
            f"Execution: {self.execution_mode.value}"
        )

        self.running = True

        # Start main loop based on mode
        if self.mode == TradingMode.BACKTEST:
            self._run_backtest()
        elif self.mode in [TradingMode.PAPER, TradingMode.LIVE, TradingMode.NOTIFY_ONLY]:
            self._run_live()

    def stop(self):
        """Stop trading engine"""
        self.logger.get_logger().info("Stopping trading engine")
        self.running = False

        # Close all positions if live/paper trading
        if self.mode in [TradingMode.PAPER, TradingMode.LIVE]:
            self._close_all_positions()

        # Disconnect IB
        if self.ib_connector:
            self.ib_connector.disconnect()

        # Stop Telegram bot
        if self.telegram_bot:
            asyncio.create_task(self.telegram_bot.stop())

        self.logger.log_system_status(
            status="STOPPED",
            capital=self.current_capital,
            positions=len(self.active_positions),
            open_orders=0,
            connection_status="DISCONNECTED"
        )

    def _run_live(self):
        """Run live trading loop"""
        self.logger.get_logger().info("Live trading mode started")

        while self.running:
            try:
                # Check trading hours
                if not self._is_trading_hours():
                    time.sleep(60)  # Check every minute
                    continue

                # Generate signals from strategies
                signals = self._generate_signals()

                # Process signals
                for signal in signals:
                    self._process_signal(signal)

                # Update positions
                self._update_positions()

                # Check for exits
                self._check_exits()

                # Performance update (every hour)
                if datetime.now().minute == 0:
                    self._update_performance()

                # Sleep before next iteration
                time.sleep(60)  # Check every minute

            except KeyboardInterrupt:
                self.logger.get_logger().info("Interrupted by user")
                break

            except Exception as e:
                self.logger.log_error_with_context(
                    e,
                    context={'component': 'live_trading_loop'},
                    critical=False
                )
                time.sleep(60)  # Wait before retry

        # End of day summary
        self._generate_daily_summary()

    def _run_backtest(self):
        """Run backtest mode"""
        # This would integrate with existing backtest engine
        self.logger.get_logger().info("Backtest mode not implemented in TradingEngine")
        self.logger.get_logger().info("Use existing backtest_engine.py for backtesting")

    def _is_trading_hours(self) -> bool:
        """Check if within trading hours"""
        now = datetime.now()
        current_time = now.time()

        start_time = datetime.strptime(self.config.trading_start_time, "%H:%M").time()
        end_time = datetime.strptime(self.config.trading_end_time, "%H:%M").time()

        return start_time <= current_time <= end_time

    def _generate_signals(self) -> List[Dict]:
        """
        Generate trading signals from strategies

        Returns:
            List of signal dictionaries
        """
        # This would integrate with strategy modules
        # For now, return empty list
        # In production, would call strategy.generate_signals(current_data)
        return []

    def _process_signal(self, signal: Dict):
        """
        Process a trading signal

        Args:
            signal: Signal dictionary with action, symbol, price, etc.
        """
        # Log signal
        self.logger.log_trade_signal(
            symbol=signal['symbol'],
            signal_type=signal['action'],
            price=signal['price'],
            confidence=signal['confidence'],
            strategy=signal['strategy'],
            reason=signal['reason']
        )

        # Send Telegram notification
        if self.notification_manager:
            self.notification_manager.send_signal_notification(
                signal_type=signal['action'],
                symbol=signal['symbol'],
                price=signal['price'],
                confidence=signal['confidence'],
                strategy=signal['strategy'],
                stop_loss=signal.get('stop_loss'),
                take_profit=signal.get('take_profit')
            )

        # Execute based on mode
        if self.execution_mode == ExecutionMode.AUTOMATIC:
            self._execute_signal_automatically(signal)

        elif self.execution_mode == ExecutionMode.MANUAL_APPROVAL:
            self._request_approval(signal)

        elif self.execution_mode == ExecutionMode.NOTIFY_ONLY:
            # Just notified, do nothing
            pass

    def _execute_signal_automatically(self, signal: Dict):
        """
        Execute signal automatically

        Args:
            signal: Signal dictionary
        """
        # Check risk limits
        if not self._check_risk_limits(signal):
            self.logger.get_logger().warning(
                f"Signal rejected due to risk limits: {signal['symbol']}"
            )
            return

        # Place order via IB
        if self.order_manager:
            try:
                order_id = self.order_manager.place_market_order(
                    contract=self._create_contract(signal['symbol']),
                    action=signal['action'],
                    quantity=signal['quantity'],
                    stop_loss=signal.get('stop_loss'),
                    take_profit=signal.get('take_profit')
                )

                if order_id:
                    self.logger.log_order_placement(
                        order_id=str(order_id),
                        symbol=signal['symbol'],
                        side=signal['action'],
                        quantity=signal['quantity'],
                        order_type="MARKET",
                        stop_loss=signal.get('stop_loss'),
                        take_profit=signal.get('take_profit')
                    )

                    # Send notification
                    if self.notification_manager:
                        self.notification_manager.send_trade_notification(
                            symbol=signal['symbol'],
                            side=signal['action'],
                            quantity=signal['quantity'],
                            price=signal['price'],
                            order_type="MARKET",
                            status="SUBMITTED"
                        )

            except Exception as e:
                self.logger.log_error_with_context(
                    e,
                    context={'signal': signal, 'action': 'execute_order'},
                    critical=False
                )

    def _request_approval(self, signal: Dict):
        """
        Request manual approval via Telegram

        Args:
            signal: Signal dictionary
        """
        # Add to pending signals
        self.pending_signals.append(signal)

        # Send approval request
        if self.notification_manager:
            # This would send a message with inline buttons
            # Telegram bot would handle approval/rejection
            pass

    def _check_risk_limits(self, signal: Dict) -> bool:
        """
        Check if signal meets risk limits

        Args:
            signal: Signal dictionary

        Returns:
            True if within limits
        """
        # Check max positions
        if len(self.active_positions) >= self.config.max_positions:
            return False

        # Check position size
        position_value = signal['quantity'] * signal['price']
        if position_value > self.current_capital * self.config.max_position_size:
            return False

        # Check risk per trade
        if signal.get('stop_loss'):
            risk = abs(signal['price'] - signal['stop_loss']) * signal['quantity']
            if risk > self.current_capital * self.config.risk_per_trade:
                return False

        return True

    def _update_positions(self):
        """Update active positions from broker"""
        if self.position_manager:
            positions = self.position_manager.get_all_positions()

            # Update active positions
            self.active_positions = {
                pos.symbol: pos.to_dict()
                for pos in positions
            }

    def _check_exits(self):
        """Check if any positions should be exited"""
        # This would implement exit logic
        # - Stop loss hit
        # - Take profit hit
        # - Strategy exit signal
        # - Time-based exit
        # - Risk management exit
        pass

    def _close_all_positions(self):
        """Close all open positions"""
        if self.position_manager:
            positions = self.position_manager.get_all_positions()

            for pos in positions:
                try:
                    # Close position
                    order_id = self.order_manager.place_market_order(
                        contract=pos.contract,
                        action="SELL" if pos.position > 0 else "BUY",
                        quantity=abs(pos.position)
                    )

                    self.logger.get_logger().info(
                        f"Closing position: {pos.symbol} | Qty: {pos.position}"
                    )

                except Exception as e:
                    self.logger.log_error_with_context(
                        e,
                        context={'symbol': pos.symbol, 'action': 'close_position'},
                        critical=False
                    )

    def _update_performance(self):
        """Update and log performance metrics"""
        # Calculate current performance
        if self.position_manager:
            pnl_summary = self.position_manager.get_total_pnl()

            # Log performance
            self.logger.log_performance_metrics({
                'current_capital': self.current_capital,
                'unrealized_pnl': pnl_summary['unrealized'],
                'realized_pnl': pnl_summary['realized'],
                'total_pnl': pnl_summary['total'],
                'num_positions': len(self.active_positions),
                'num_trades_today': len([t for t in self.trades_history
                                        if t['date'] == datetime.now().date()])
            })

            # Send Telegram update
            if self.notification_manager:
                self.notification_manager.send_pnl_update(
                    current_pnl=pnl_summary['total'],
                    daily_pnl=self.daily_pnl,
                    num_trades=len(self.trades_history)
                )

    def _generate_daily_summary(self):
        """Generate end-of-day summary"""
        today_trades = [t for t in self.trades_history if t['date'] == datetime.now().date()]

        if today_trades:
            winning_trades = len([t for t in today_trades if t['pnl'] > 0])
            losing_trades = len([t for t in today_trades if t['pnl'] < 0])
            win_rate = winning_trades / len(today_trades) if today_trades else 0.0
            daily_pnl = sum(t['pnl'] for t in today_trades)

            # Log summary
            self.logger.log_daily_summary(
                date=datetime.now().strftime('%Y-%m-%d'),
                total_trades=len(today_trades),
                winning_trades=winning_trades,
                losing_trades=losing_trades,
                daily_pnl=daily_pnl,
                cumulative_pnl=sum(t['pnl'] for t in self.trades_history),
                win_rate=win_rate,
                sharpe_ratio=0.0  # Would calculate from returns
            )

            # Send Telegram report
            if self.notification_manager:
                self.notification_manager.send_daily_report(
                    date=datetime.now().strftime('%Y-%m-%d'),
                    total_trades=len(today_trades),
                    winning_trades=winning_trades,
                    losing_trades=losing_trades,
                    total_pnl=daily_pnl,
                    win_rate=win_rate
                )

    def _create_contract(self, symbol: str) -> Contract:
        """Create IB contract from symbol"""
        # This would properly create contract based on symbol
        # For now, simplified version
        contract = Contract()
        contract.symbol = symbol
        contract.secType = "FUT"
        contract.exchange = "EUREX"
        contract.currency = "EUR"
        return contract

    def get_status(self) -> Dict:
        """
        Get current engine status

        Returns:
            Status dictionary
        """
        return {
            'running': self.running,
            'mode': self.mode.value,
            'execution_mode': self.execution_mode.value,
            'capital': self.current_capital,
            'positions': len(self.active_positions),
            'pending_signals': len(self.pending_signals),
            'trades_today': len([t for t in self.trades_history
                               if t['date'] == datetime.now().date()]),
            'connection_status': 'CONNECTED' if self.ib_connector and self.ib_connector.is_connected() else 'DISCONNECTED'
        }


if __name__ == "__main__":
    # Example usage
    print("=" * 70)
    print("Trading Engine Example")
    print("=" * 70)

    # Configure for paper trading with notifications
    config = TradingConfig(
        mode="paper",
        execution_mode="manual_approval",  # Require approval before trades
        initial_capital=100000.0,
        ib_host="127.0.0.1",
        ib_port=7497,  # TWS paper trading
        telegram_enabled=False,  # Would need real token/chat_id
        log_dir="logs_test"
    )

    # Create engine
    engine = TradingEngine(config)

    # Get status
    status = engine.get_status()
    print(f"\nEngine Status:")
    for key, value in status.items():
        print(f"  {key}: {value}")

    print("\n✅ Trading engine initialized")
    print("Note: In production, would call engine.start() to begin trading")
