#!/usr/bin/env python3
"""
PROFESSIONAL LOGGING SYSTEM
============================
Advanced logging using loguru with multiple sinks and formats

Features:
- Separate log files for different components
- Colored console output
- Log rotation by size and time
- Structured logging with context
- Performance tracking
- Error alerting
- Trade journaling
"""

import sys
from pathlib import Path
from typing import Dict, Optional, Any
from datetime import datetime
from loguru import logger
import json


class TradingLogger:
    """
    Professional logging system for trading bot

    Creates separate log files for:
    - General application logs
    - Trading signals and execution
    - Errors and exceptions
    - Performance metrics
    - Optimization results
    """

    def __init__(
        self,
        log_dir: str = "logs",
        level: str = "INFO",
        rotation: str = "100 MB",
        retention: str = "30 days",
        compression: str = "zip"
    ):
        """
        Initialize logging system

        Args:
            log_dir: Directory for log files
            level: Minimum log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            rotation: When to rotate logs ("100 MB", "1 day", "1 week")
            retention: How long to keep logs ("30 days", "3 months")
            compression: Compress old logs ("zip", "gz", "bz2")
        """
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)
        self.level = level

        # Remove default handler
        logger.remove()

        # Configure handlers
        self._setup_console_handler()
        self._setup_file_handlers(rotation, retention, compression)

        logger.info("Logging system initialized")

    def _setup_console_handler(self):
        """Setup colored console output"""
        console_format = (
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        )

        logger.add(
            sys.stdout,
            format=console_format,
            level=self.level,
            colorize=True,
            backtrace=True,
            diagnose=True
        )

    def _setup_file_handlers(self, rotation: str, retention: str, compression: str):
        """Setup file handlers for different log types"""

        # Common format for files (more detailed)
        file_format = (
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | "
            "{level: <8} | "
            "{name}:{function}:{line} | "
            "{message}"
        )

        # 1. General application log
        logger.add(
            self.log_dir / "app_{time:YYYY-MM-DD}.log",
            format=file_format,
            level="DEBUG",
            rotation=rotation,
            retention=retention,
            compression=compression,
            encoding="utf-8"
        )

        # 2. Trading activity log (signals, orders, fills)
        logger.add(
            self.log_dir / "trades_{time:YYYY-MM-DD}.log",
            format=file_format,
            level="INFO",
            rotation=rotation,
            retention=retention,
            compression=compression,
            filter=lambda record: "TRADE" in record["extra"],
            encoding="utf-8"
        )

        # 3. Errors only
        logger.add(
            self.log_dir / "errors_{time:YYYY-MM-DD}.log",
            format=file_format,
            level="ERROR",
            rotation=rotation,
            retention="90 days",  # Keep errors longer
            compression=compression,
            backtrace=True,
            diagnose=True,
            encoding="utf-8"
        )

        # 4. Performance metrics
        logger.add(
            self.log_dir / "performance_{time:YYYY-MM-DD}.log",
            format=file_format,
            level="INFO",
            rotation="1 day",
            retention=retention,
            compression=compression,
            filter=lambda record: "PERFORMANCE" in record["extra"],
            encoding="utf-8"
        )

        # 5. Optimization results
        logger.add(
            self.log_dir / "optimization_{time:YYYY-MM-DD}.log",
            format=file_format,
            level="INFO",
            rotation="1 day",
            retention=retention,
            compression=compression,
            filter=lambda record: "OPTIMIZATION" in record["extra"],
            encoding="utf-8"
        )

    def log_trade_signal(
        self,
        symbol: str,
        signal_type: str,
        price: float,
        confidence: float,
        strategy: str,
        reason: str
    ):
        """
        Log a trading signal

        Args:
            symbol: Trading symbol
            signal_type: "LONG", "SHORT", "EXIT"
            price: Current price
            confidence: Signal confidence (0-1)
            strategy: Strategy that generated signal
            reason: Human-readable reason
        """
        logger.bind(TRADE=True).info(
            f"SIGNAL | {symbol} | {signal_type} | "
            f"Price: {price:.2f} | Confidence: {confidence:.2%} | "
            f"Strategy: {strategy} | Reason: {reason}"
        )

    def log_order_placement(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str,
        price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None
    ):
        """Log order placement"""
        order_info = f"ORDER PLACED | ID: {order_id} | {symbol} | {side} | Qty: {quantity} | Type: {order_type}"

        if price:
            order_info += f" | Price: {price:.2f}"
        if stop_loss:
            order_info += f" | SL: {stop_loss:.2f}"
        if take_profit:
            order_info += f" | TP: {take_profit:.2f}"

        logger.bind(TRADE=True).info(order_info)

    def log_order_fill(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        fill_price: float,
        commission: float = 0.0
    ):
        """Log order fill"""
        logger.bind(TRADE=True).info(
            f"ORDER FILLED | ID: {order_id} | {symbol} | {side} | "
            f"Qty: {quantity} | Fill: {fill_price:.2f} | Commission: {commission:.2f}"
        )

    def log_trade_closed(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        exit_price: float,
        quantity: float,
        pnl: float,
        pnl_percent: float,
        duration: str
    ):
        """Log trade closure"""
        pnl_emoji = "🟢" if pnl > 0 else "🔴"

        logger.bind(TRADE=True).info(
            f"{pnl_emoji} TRADE CLOSED | {symbol} | {side} | "
            f"Entry: {entry_price:.2f} | Exit: {exit_price:.2f} | "
            f"P&L: {pnl:+.2f} ({pnl_percent:+.2%}) | Duration: {duration}"
        )

    def log_daily_summary(
        self,
        date: str,
        total_trades: int,
        winning_trades: int,
        losing_trades: int,
        daily_pnl: float,
        cumulative_pnl: float,
        win_rate: float,
        sharpe_ratio: float
    ):
        """Log daily performance summary"""
        logger.bind(PERFORMANCE=True).info(
            f"DAILY SUMMARY | {date} | "
            f"Trades: {total_trades} (W: {winning_trades}, L: {losing_trades}) | "
            f"Win Rate: {win_rate:.1%} | "
            f"Daily P&L: {daily_pnl:+,.2f} | Cumulative: {cumulative_pnl:+,.2f} | "
            f"Sharpe: {sharpe_ratio:.2f}"
        )

    def log_performance_metrics(self, metrics: Dict[str, Any]):
        """
        Log comprehensive performance metrics

        Args:
            metrics: Dict of metric name -> value
        """
        metrics_str = " | ".join(f"{k}: {v}" for k, v in metrics.items())
        logger.bind(PERFORMANCE=True).info(f"METRICS | {metrics_str}")

    def log_optimization_start(
        self,
        method: str,
        parameter_space: Dict,
        n_evaluations: int
    ):
        """Log optimization start"""
        logger.bind(OPTIMIZATION=True).info(
            f"OPTIMIZATION START | Method: {method} | "
            f"Parameters: {len(parameter_space)} | Evaluations: {n_evaluations}"
        )

    def log_optimization_result(
        self,
        method: str,
        best_fitness: float,
        best_parameters: Dict,
        duration_seconds: float
    ):
        """Log optimization completion"""
        logger.bind(OPTIMIZATION=True).info(
            f"OPTIMIZATION COMPLETE | Method: {method} | "
            f"Fitness: {best_fitness:.4f} | Duration: {duration_seconds:.1f}s | "
            f"Params: {json.dumps(best_parameters, indent=None)}"
        )

    def log_system_status(
        self,
        status: str,
        capital: float,
        positions: int,
        open_orders: int,
        connection_status: str
    ):
        """Log system status"""
        logger.info(
            f"SYSTEM STATUS | {status} | Capital: ${capital:,.2f} | "
            f"Positions: {positions} | Orders: {open_orders} | Connection: {connection_status}"
        )

    def log_error_with_context(
        self,
        error: Exception,
        context: Dict[str, Any],
        critical: bool = False
    ):
        """
        Log error with additional context

        Args:
            error: Exception object
            context: Additional context information
            critical: If True, logs as CRITICAL instead of ERROR
        """
        context_str = json.dumps(context, indent=2, default=str)

        if critical:
            logger.critical(
                f"CRITICAL ERROR | {type(error).__name__}: {str(error)}\n"
                f"Context:\n{context_str}"
            )
        else:
            logger.error(
                f"ERROR | {type(error).__name__}: {str(error)}\n"
                f"Context:\n{context_str}"
            )

    def log_backtest_start(
        self,
        strategy: str,
        start_date: str,
        end_date: str,
        initial_capital: float
    ):
        """Log backtest start"""
        logger.info(
            f"BACKTEST START | Strategy: {strategy} | "
            f"Period: {start_date} to {end_date} | Capital: ${initial_capital:,.2f}"
        )

    def log_backtest_complete(
        self,
        strategy: str,
        total_return: float,
        sharpe_ratio: float,
        max_drawdown: float,
        num_trades: int,
        win_rate: float
    ):
        """Log backtest completion"""
        logger.info(
            f"BACKTEST COMPLETE | Strategy: {strategy} | "
            f"Return: {total_return:+.2%} | Sharpe: {sharpe_ratio:.2f} | "
            f"Max DD: {max_drawdown:.2%} | Trades: {num_trades} | Win Rate: {win_rate:.1%}"
        )

    def log_connection_event(self, event: str, broker: str, details: str = ""):
        """Log connection events"""
        logger.info(f"CONNECTION | {event} | Broker: {broker} | {details}")

    def log_data_update(self, symbol: str, timestamp: datetime, data_type: str):
        """Log data updates"""
        logger.debug(
            f"DATA UPDATE | {symbol} | {timestamp} | Type: {data_type}"
        )

    @staticmethod
    def get_logger():
        """Get the underlying loguru logger instance"""
        return logger


# Create global logger instance
trading_logger = TradingLogger()


# Convenience functions
def log_signal(symbol: str, signal_type: str, price: float, confidence: float, strategy: str, reason: str):
    """Convenience function for logging trade signals"""
    trading_logger.log_trade_signal(symbol, signal_type, price, confidence, strategy, reason)


def log_trade(order_id: str, symbol: str, side: str, quantity: float, price: float):
    """Convenience function for logging trades"""
    trading_logger.log_order_fill(order_id, symbol, side, quantity, price)


def log_error(error: Exception, context: Dict = None):
    """Convenience function for logging errors"""
    trading_logger.log_error_with_context(error, context or {})


def log_performance(metrics: Dict):
    """Convenience function for logging performance"""
    trading_logger.log_performance_metrics(metrics)


def get_logger():
    """Get logger instance"""
    return trading_logger.get_logger()


if __name__ == "__main__":
    # Example usage
    print("=" * 70)
    print("Testing Trading Logger")
    print("=" * 70)

    # Create logger
    logger_instance = TradingLogger(log_dir="logs_test", level="DEBUG")

    # Test different log types
    logger_instance.log_trade_signal(
        symbol="FDAX",
        signal_type="LONG",
        price=18500.0,
        confidence=0.75,
        strategy="MACD_Triple",
        reason="MACD bullish crossover + RSI oversold"
    )

    logger_instance.log_order_placement(
        order_id="ORD_001",
        symbol="FDAX",
        side="BUY",
        quantity=1.0,
        order_type="MARKET",
        stop_loss=18400.0,
        take_profit=18650.0
    )

    logger_instance.log_order_fill(
        order_id="ORD_001",
        symbol="FDAX",
        side="BUY",
        quantity=1.0,
        fill_price=18502.5,
        commission=2.5
    )

    logger_instance.log_trade_closed(
        symbol="FDAX",
        side="LONG",
        entry_price=18502.5,
        exit_price=18645.0,
        quantity=1.0,
        pnl=142.5,
        pnl_percent=0.0077,
        duration="2h 15m"
    )

    logger_instance.log_daily_summary(
        date="2025-11-17",
        total_trades=5,
        winning_trades=3,
        losing_trades=2,
        daily_pnl=450.75,
        cumulative_pnl=12500.0,
        win_rate=0.60,
        sharpe_ratio=1.85
    )

    logger_instance.log_performance_metrics({
        'calmar_ratio': 1.65,
        'sortino_ratio': 2.10,
        'omega_ratio': 1.75,
        'max_drawdown': 0.08
    })

    logger_instance.log_optimization_result(
        method="Improved Genetic",
        best_fitness=125.5,
        best_parameters={'rsi_period': 14, 'bb_std': 2.5},
        duration_seconds=345.2
    )

    # Test error logging
    try:
        raise ValueError("Test error for logging")
    except Exception as e:
        logger_instance.log_error_with_context(
            e,
            context={
                'symbol': 'FDAX',
                'price': 18500,
                'action': 'order_placement'
            }
        )

    logger_instance.log_system_status(
        status="RUNNING",
        capital=100000.0,
        positions=2,
        open_orders=1,
        connection_status="CONNECTED"
    )

    print("\n✅ Logs created in 'logs_test/' directory")
    print("Check the following files:")
    print("  - app_*.log (all logs)")
    print("  - trades_*.log (trading activity)")
    print("  - errors_*.log (errors only)")
    print("  - performance_*.log (performance metrics)")
    print("  - optimization_*.log (optimization results)")
