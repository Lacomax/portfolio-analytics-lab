"""
Paper Trading Portfolio
=======================
Virtual portfolio for simulating trades without real money.
Tracks positions, P&L, and performance metrics.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


class PositionStatus(Enum):
    OPEN = "open"
    CLOSED = "closed"
    STOPPED_OUT = "stopped_out"
    TARGET_HIT = "target_hit"


@dataclass
class Position:
    """A paper trading position."""

    id: int
    symbol: str
    direction: str  # 'long' or 'short'
    entry_price: float
    current_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    status: PositionStatus = PositionStatus.OPEN
    pnl: float = 0.0
    pnl_percent: float = 0.0
    signal_id: Optional[int] = None
    notes: str = ""
    # Trailing stop fields
    highest_price: float = 0.0  # Highest price since entry (for longs)
    lowest_price: float = 0.0  # Lowest price since entry (for shorts)
    trailing_stop: float = 0.0  # Current trailing stop level
    trailing_active: bool = False  # Whether trailing stop is active

    @property
    def unrealized_pnl(self) -> float:
        """Calculate unrealized P&L."""
        if self.direction == "long":
            return (self.current_price - self.entry_price) * self.shares
        else:
            return (self.entry_price - self.current_price) * self.shares

    @property
    def unrealized_pnl_percent(self) -> float:
        """Calculate unrealized P&L percentage."""
        if self.direction == "long":
            return ((self.current_price - self.entry_price) / self.entry_price) * 100
        else:
            return ((self.entry_price - self.current_price) / self.entry_price) * 100


@dataclass
class PortfolioStats:
    """Portfolio performance statistics."""

    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    avg_holding_time: float = 0.0  # hours
    max_drawdown: float = 0.0
    sharpe_ratio: float = 0.0


class PaperPortfolio:
    """
    Virtual portfolio for paper trading.

    Simulates real trading with:
    - Position entry/exit
    - Stop loss and target management
    - P&L tracking
    - Performance analytics
    """

    def __init__(
        self,
        initial_capital: float = 10000.0,
        max_position_pct: float = 0.20,  # 20% max per position
        max_positions: int = 5,
        db_path: str = None,
        # Transaction costs (realistic IB-like costs)
        commission_per_share: float = 0.005,  # $0.005 per share (IB tiered) - stocks only
        min_commission: float = 1.00,  # Minimum $1 per trade
        crypto_commission_pct: float = 0.15,  # 0.15% for crypto (IB charges 0.12-0.18%)
        slippage_pct: float = 0.05,  # 0.05% slippage
        spread_pct: float = 0.02,  # 0.02% spread cost
    ):
        self.initial_capital = initial_capital
        self.max_position_pct = max_position_pct
        self.max_positions = max_positions

        # Transaction costs
        self.commission_per_share = commission_per_share
        self.min_commission = min_commission
        self.crypto_commission_pct = crypto_commission_pct / 100  # Convert to decimal
        self.slippage_pct = slippage_pct / 100  # Convert to decimal
        self.spread_pct = spread_pct / 100  # Convert to decimal

        if db_path is None:
            db_path = Path(__file__).parent.parent.parent / "data" / "paper_trading.db"

        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """Initialize database schema."""
        with sqlite3.connect(self.db_path) as conn:
            # Positions table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS positions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    shares REAL NOT NULL,
                    stop_loss REAL NOT NULL,
                    target REAL NOT NULL,
                    entry_time TEXT NOT NULL,
                    exit_time TEXT,
                    exit_price REAL,
                    status TEXT DEFAULT 'open',
                    pnl REAL DEFAULT 0,
                    pnl_percent REAL DEFAULT 0,
                    signal_id INTEGER,
                    notes TEXT,
                    highest_price REAL DEFAULT 0,
                    lowest_price REAL DEFAULT 0,
                    trailing_stop REAL DEFAULT 0,
                    trailing_active INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Portfolio state table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS portfolio_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    initial_capital REAL NOT NULL,
                    cash REAL NOT NULL,
                    equity REAL NOT NULL,
                    total_pnl REAL DEFAULT 0,
                    peak_equity REAL NOT NULL,
                    max_drawdown REAL DEFAULT 0,
                    trade_count INTEGER DEFAULT 0,
                    win_count INTEGER DEFAULT 0,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Equity curve for drawdown calculation
            conn.execute("""
                CREATE TABLE IF NOT EXISTS equity_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    equity REAL NOT NULL,
                    cash REAL NOT NULL,
                    positions_value REAL NOT NULL,
                    daily_pnl REAL DEFAULT 0
                )
            """)

            # Trade log for detailed analysis
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trade_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    position_id INTEGER NOT NULL,
                    action TEXT NOT NULL,  -- 'entry', 'exit', 'stop', 'target'
                    symbol TEXT NOT NULL,
                    price REAL NOT NULL,
                    shares REAL NOT NULL,
                    timestamp TEXT NOT NULL,
                    notes TEXT,
                    FOREIGN KEY (position_id) REFERENCES positions(id)
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_positions_status
                ON positions(status)
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_positions_symbol
                ON positions(symbol)
            """)

            # Initialize portfolio state if not exists
            conn.execute(
                """
                INSERT OR IGNORE INTO portfolio_state (id, initial_capital, cash, equity, peak_equity)
                VALUES (1, ?, ?, ?, ?)
            """,
                (
                    self.initial_capital,
                    self.initial_capital,
                    self.initial_capital,
                    self.initial_capital,
                ),
            )

            conn.commit()

    def get_state(self) -> Dict[str, Any]:
        """Get current portfolio state."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM portfolio_state WHERE id = 1").fetchone()
            return dict(row) if row else None

    def get_total_commissions(self) -> float:
        """Get total commissions paid from trade log."""
        import re

        total = 0.0
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT notes FROM trade_log WHERE notes LIKE '%Commission%'"
            ).fetchall()
            for row in rows:
                notes = row[0] if row else ""
                # Extract commission from notes like "Commission: $4.09"
                match = re.search(r"Commission: \$([0-9.]+)", notes)
                if match:
                    total += float(match.group(1))
        return total

    def get_cash(self) -> float:
        """Get available cash."""
        state = self.get_state()
        return state["cash"] if state else self.initial_capital

    def get_equity(self, prices: Dict[str, float] = None) -> float:
        """Get total equity (cash + positions value).

        Args:
            prices: Optional dict of symbol -> current price. If not provided,
                   uses entry prices (which underestimates/overestimates value).
        """
        cash = self.get_cash()
        positions = self.get_open_positions()
        positions_value = 0.0
        for p in positions:
            if prices and p.symbol in prices:
                positions_value += p.shares * prices[p.symbol]
            else:
                positions_value += p.shares * p.entry_price
        return cash + positions_value

    def update_drawdown(self, prices: Dict[str, float] = None):
        """Update peak equity and max drawdown based on current prices."""
        equity = self.get_equity(prices)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            state = dict(
                conn.execute("SELECT * FROM portfolio_state WHERE id = 1").fetchone()
            )
            peak = state["peak_equity"]

            if equity > peak:
                # New peak
                conn.execute(
                    "UPDATE portfolio_state SET peak_equity = ? WHERE id = 1", (equity,)
                )
            elif peak > 0:
                # Calculate drawdown
                drawdown = (peak - equity) / peak * 100
                if drawdown > state["max_drawdown"]:
                    conn.execute(
                        "UPDATE portfolio_state SET max_drawdown = ? WHERE id = 1",
                        (drawdown,),
                    )

            conn.commit()

    def get_open_positions(self) -> List[Position]:
        """Get all open positions."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM positions WHERE status = 'open'"
            ).fetchall()

            positions = []
            for row in rows:
                pos = Position(
                    id=row["id"],
                    symbol=row["symbol"],
                    direction=row["direction"],
                    entry_price=row["entry_price"],
                    current_price=row["entry_price"],  # Will be updated
                    shares=row["shares"],
                    stop_loss=row["stop_loss"],
                    target=row["target"],
                    entry_time=datetime.fromisoformat(row["entry_time"]),
                    signal_id=row["signal_id"],
                    notes=row["notes"] or "",
                    highest_price=row["highest_price"]
                    if "highest_price" in row
                    else row["entry_price"],
                    lowest_price=row["lowest_price"]
                    if "lowest_price" in row
                    else row["entry_price"],
                    trailing_stop=row["trailing_stop"] if "trailing_stop" in row else 0,
                    trailing_active=bool(row["trailing_active"])
                    if "trailing_active" in row
                    else False,
                )
                positions.append(pos)

            return positions

    def get_position(self, symbol: str) -> Optional[Position]:
        """Get open position for a symbol."""
        positions = self.get_open_positions()
        for p in positions:
            if p.symbol == symbol:
                return p
        return None

    def can_open_position(
        self, symbol: str, min_position_value: float = 500
    ) -> tuple[bool, str]:
        """Check if we can open a new position."""
        # Check if already have position in symbol
        if self.get_position(symbol):
            return False, f"Already have position in {symbol}"

        # Check max positions
        positions = self.get_open_positions()
        if len(positions) >= self.max_positions:
            return False, f"Max positions ({self.max_positions}) reached"

        # Check available cash (need enough for minimum position + commission)
        cash = self.get_cash()
        min_required = (
            min_position_value + self.min_commission * 2
        )  # Position + entry/exit commissions
        if cash < min_required:
            return False, f"Insufficient cash (${cash:.2f} < ${min_required:.2f} min)"

        return True, "OK"

    def calculate_position_size(self, price: float, stop_loss: float) -> float:
        """Calculate position size based on risk management rules."""
        cash = self.get_cash()
        equity = self.get_equity()

        # Max position value (% of equity)
        max_position_value = equity * self.max_position_pct

        # Risk-based sizing (2% risk per trade)
        risk_per_share = abs(price - stop_loss)
        if risk_per_share > 0:
            risk_amount = equity * 0.02  # 2% risk
            risk_based_shares = risk_amount / risk_per_share
            risk_based_value = risk_based_shares * price
        else:
            risk_based_value = max_position_value

        # Use the smaller of the two
        position_value = min(max_position_value, risk_based_value, cash)

        # Calculate shares
        shares = position_value / price

        return round(shares, 4)

    def calculate_transaction_costs(
        self, shares: float, price: float, symbol: str = ""
    ) -> tuple:
        """
        Calculate transaction costs for a trade.

        Args:
            shares: Number of shares
            price: Price per share
            symbol: Symbol (used to determine if crypto for commission type)

        Returns:
            tuple: (commission, slippage_cost, spread_cost, total_cost)
        """
        trade_value = shares * price

        # Commission: percentage for crypto, per-share for stocks
        if symbol.endswith("-USD"):
            # Crypto: percentage-based (IB charges 0.12-0.18%)
            commission = trade_value * self.crypto_commission_pct
        else:
            # Stocks: per-share with minimum
            commission = max(self.min_commission, shares * self.commission_per_share)

        # Slippage: percentage of trade value
        slippage_cost = trade_value * self.slippage_pct

        # Spread: half spread on each side
        spread_cost = trade_value * self.spread_pct

        total_cost = commission + slippage_cost + spread_cost

        return commission, slippage_cost, spread_cost, total_cost

    def get_fill_price(self, price: float, direction: str, is_entry: bool) -> float:
        """
        Calculate realistic fill price with slippage.

        For entries: buy higher, sell lower (worse fill)
        For exits: buy lower, sell higher (worse fill on closing)
        """
        slippage = price * (self.slippage_pct + self.spread_pct / 2)

        if is_entry:
            if direction == "long":
                return price + slippage  # Buy higher
            else:
                return price - slippage  # Sell (short) lower
        else:
            if direction == "long":
                return price - slippage  # Sell lower to close
            else:
                return price + slippage  # Buy higher to cover

    def open_position(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        target: float,
        shares: float = None,
        signal_id: int = None,
        notes: str = "",
    ) -> Optional[Position]:
        """Open a new paper trading position with realistic transaction costs."""
        can_open, reason = self.can_open_position(symbol)
        if not can_open:
            print(f"Cannot open position: {reason}")
            return None

        # Calculate shares if not provided
        if shares is None:
            shares = self.calculate_position_size(entry_price, stop_loss)

        if shares <= 0:
            print("Position size too small")
            return None

        # Apply slippage to get realistic fill price
        fill_price = self.get_fill_price(entry_price, direction, is_entry=True)

        # Calculate transaction costs
        commission, slippage_cost, spread_cost, total_cost = (
            self.calculate_transaction_costs(shares, fill_price, symbol)
        )

        position_value = shares * fill_price
        total_deduction = position_value + commission  # Position value + commission

        cash = self.get_cash()

        if total_deduction > cash:
            # Reduce shares to fit available cash
            available_for_position = (
                cash - self.min_commission * 2
            )  # Reserve for entry + exit commissions
            if available_for_position <= 0:
                print(f"Insufficient cash: ${cash:.2f} available")
                return None
            shares = available_for_position / fill_price
            position_value = shares * fill_price
            commission, _, _, _ = self.calculate_transaction_costs(
                shares, fill_price, symbol
            )
            total_deduction = position_value + commission

            # Final check - never go negative
            if total_deduction > cash:
                print("Cannot open position: would result in negative cash")
                return None

        if shares <= 0:
            print("Insufficient cash for position + commission")
            return None

        with sqlite3.connect(self.db_path) as conn:
            now = datetime.now().isoformat()

            # Insert position with fill price (includes slippage)
            cursor = conn.execute(
                """
                INSERT INTO positions (
                    symbol, direction, entry_price, shares,
                    stop_loss, target, entry_time, signal_id, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    symbol,
                    direction,
                    fill_price,
                    shares,
                    stop_loss,
                    target,
                    now,
                    signal_id,
                    notes,
                ),
            )

            position_id = cursor.lastrowid

            # Update cash (deduct position value + commission)
            conn.execute(
                """
                UPDATE portfolio_state
                SET cash = cash - ?,
                    updated_at = ?
                WHERE id = 1
            """,
                (total_deduction, now),
            )

            # Log trade with cost details
            cost_note = f"{direction.upper()} entry | Commission: ${commission:.2f} | Slippage: ${slippage_cost:.2f}"
            conn.execute(
                """
                INSERT INTO trade_log (position_id, action, symbol, price, shares, timestamp, notes)
                VALUES (?, 'entry', ?, ?, ?, ?, ?)
            """,
                (position_id, symbol, fill_price, shares, now, cost_note),
            )

            conn.commit()

            return Position(
                id=position_id,
                symbol=symbol,
                direction=direction,
                entry_price=entry_price,
                current_price=entry_price,
                shares=shares,
                stop_loss=stop_loss,
                target=target,
                entry_time=datetime.now(),
                signal_id=signal_id,
                notes=notes,
            )

    def close_position(
        self, position_id: int, exit_price: float, reason: str = "manual"
    ) -> Optional[float]:
        """Close a position and calculate P&L with realistic transaction costs."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM positions WHERE id = ? AND status = 'open'",
                (position_id,),
            ).fetchone()

            if not row:
                return None

            symbol = row["symbol"]
            direction = row["direction"]
            entry_price = row["entry_price"]
            shares = row["shares"]

            # Apply slippage to exit price (worse fill)
            fill_price = self.get_fill_price(exit_price, direction, is_entry=False)

            # Calculate exit commission
            commission, slippage_cost, spread_cost, total_cost = (
                self.calculate_transaction_costs(shares, fill_price, symbol)
            )

            # Calculate P&L including exit slippage (entry slippage already in entry_price)
            if direction == "long":
                gross_pnl = (fill_price - entry_price) * shares
                pnl_percent = ((fill_price - entry_price) / entry_price) * 100
            else:
                gross_pnl = (entry_price - fill_price) * shares
                pnl_percent = ((entry_price - fill_price) / entry_price) * 100

            # Net P&L after exit commission
            pnl = gross_pnl - commission

            now = datetime.now().isoformat()

            # Calculate cash to return based on position type
            if direction == "long":
                # Long: sell shares, receive exit price minus commission
                exit_value = shares * fill_price - commission
            else:
                # Short: return margin (entry value) plus profit minus commission
                # When opening short, we deducted entry_value from cash
                # Now we return that plus/minus the P&L
                exit_value = shares * entry_price + gross_pnl - commission

            # Determine status based on reason
            if reason == "stop":
                status = "stopped_out"
            elif reason == "target":
                status = "target_hit"
            else:
                status = "closed"

            # Update position with fill price
            conn.execute(
                """
                UPDATE positions SET
                    exit_time = ?,
                    exit_price = ?,
                    status = ?,
                    pnl = ?,
                    pnl_percent = ?
                WHERE id = ?
            """,
                (now, fill_price, status, pnl, pnl_percent, position_id),
            )

            # Update portfolio state
            is_win = 1 if pnl > 0 else 0
            conn.execute(
                """
                UPDATE portfolio_state SET
                    cash = cash + ?,
                    total_pnl = total_pnl + ?,
                    trade_count = trade_count + 1,
                    win_count = win_count + ?,
                    updated_at = ?
                WHERE id = 1
            """,
                (exit_value, pnl, is_win, now),
            )

            # Update peak equity and drawdown
            state = dict(
                conn.execute("SELECT * FROM portfolio_state WHERE id = 1").fetchone()
            )
            # Calculate total equity including open positions
            positions = self.get_open_positions()
            positions_value = sum(p.shares * p.current_price for p in positions)
            equity = state["cash"] + positions_value
            if equity > state["peak_equity"]:
                conn.execute(
                    "UPDATE portfolio_state SET peak_equity = ? WHERE id = 1", (equity,)
                )
            else:
                drawdown = (state["peak_equity"] - equity) / state["peak_equity"] * 100
                if drawdown > state["max_drawdown"]:
                    conn.execute(
                        "UPDATE portfolio_state SET max_drawdown = ? WHERE id = 1",
                        (drawdown,),
                    )

            # Log trade with cost details
            cost_note = f"P&L: ${pnl:.2f} (Gross: ${gross_pnl:.2f} - Commission: ${commission:.2f})"
            conn.execute(
                """
                INSERT INTO trade_log (position_id, action, symbol, price, shares, timestamp, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                (position_id, reason, symbol, fill_price, shares, now, cost_note),
            )

            conn.commit()

            return pnl

    def update_position_prices(
        self,
        prices: Dict[str, float],
        trailing_pct: float = 0.03,  # 3% trailing stop
        activation_pct: float = 0.02,  # Activate trailing at 2% profit
        breakeven_pct: float = 0.015,  # Move to breakeven at 1.5% profit
        pending_signals: List[Dict] = None,  # Signals to check before closing
    ) -> tuple[List[tuple], List[Dict]]:
        """
        Update current prices for open positions and check stops/targets.

        Returns:
            tuple: (closed_positions, alerts)
            - closed_positions: List of (position, reason, pnl) tuples
            - alerts: List of alert dicts with type, message, position

        Risk management features:
        1. Breakeven: At 1.5% profit, stop moves to entry (risk-free trade)
        2. Trailing: At 2% profit, stop trails 3% from high/low
        3. Hard stops: Original stop loss always enforced
        4. Targets: Take profit at target price
        5. Signal check: Don't close if there's a signal to reopen same direction
        """
        if pending_signals is None:
            pending_signals = []
        positions = self.get_open_positions()
        closed_positions = []
        alerts = []

        for pos in positions:
            if pos.symbol not in prices:
                continue

            current_price = prices[pos.symbol]

            if pos.direction == "long":
                # Update highest price
                highest = max(pos.highest_price or pos.entry_price, current_price)

                # Calculate profit percentages
                (current_price - pos.entry_price) / pos.entry_price
                highest_profit_pct = (highest - pos.entry_price) / pos.entry_price

                # Determine stop level with breakeven and trailing
                # IMPORTANT: Once trailing is active, it stays active (use highest_profit_pct)
                if pos.trailing_active or highest_profit_pct >= activation_pct:
                    # Full trailing mode - stays active once triggered
                    trailing_stop = highest * (1 - trailing_pct)
                    trailing_stop = max(
                        trailing_stop, pos.entry_price
                    )  # Never below entry
                    trailing_active = True

                    if not pos.trailing_active:
                        alerts.append(
                            {
                                "type": "TRAILING_ACTIVATED",
                                "symbol": pos.symbol,
                                "message": f"Trailing stop activated at ${trailing_stop:.2f}",
                                "profit_pct": highest_profit_pct * 100,
                            }
                        )
                elif highest_profit_pct >= breakeven_pct:
                    # Breakeven mode - triggered by highest profit, not current
                    trailing_stop = pos.entry_price  # Move stop to entry
                    trailing_active = False

                    if pos.trailing_stop < pos.entry_price:
                        alerts.append(
                            {
                                "type": "BREAKEVEN",
                                "symbol": pos.symbol,
                                "message": f"Stop moved to breakeven at ${pos.entry_price:.2f}",
                                "profit_pct": highest_profit_pct * 100,
                            }
                        )
                else:
                    trailing_stop = pos.stop_loss
                    trailing_active = False

                # Check if approaching stop (within 1%)
                distance_to_stop = (current_price - trailing_stop) / current_price
                if 0 < distance_to_stop < 0.01:
                    alerts.append(
                        {
                            "type": "STOP_WARNING",
                            "symbol": pos.symbol,
                            "message": f"Price ${current_price:.2f} approaching stop ${trailing_stop:.2f}",
                            "distance_pct": distance_to_stop * 100,
                        }
                    )

                # Update position in database
                self._update_trailing_data(
                    pos.id, highest, pos.lowest_price, trailing_stop, trailing_active
                )

                # Check exits
                if current_price <= trailing_stop:
                    # Check if there's a pending signal to reopen in same direction
                    has_same_signal = any(
                        s.get("symbol") == pos.symbol
                        and "LONG" in s.get("direction", "")
                        for s in pending_signals
                    )
                    if has_same_signal and trailing_active:
                        # Skip closing - there's a signal to reopen immediately
                        # This avoids paying double commissions
                        alerts.append(
                            {
                                "type": "SKIP_CLOSE_SAME_SIGNAL",
                                "symbol": pos.symbol,
                                "message": "Skipped trailing stop - LONG signal pending",
                            }
                        )
                        continue
                    reason = (
                        "trailing_stop"
                        if trailing_active
                        else (
                            "breakeven" if trailing_stop == pos.entry_price else "stop"
                        )
                    )
                    pnl = self.close_position(pos.id, current_price, reason=reason)
                    closed_positions.append((pos, reason.upper(), pnl))
                    continue
                elif current_price >= pos.target:
                    pnl = self.close_position(pos.id, pos.target, reason="target")
                    closed_positions.append((pos, "TARGET", pnl))
                    continue

            else:  # short
                # Update lowest price
                lowest = min(pos.lowest_price or pos.entry_price, current_price)

                # Calculate profit percentages
                (pos.entry_price - current_price) / pos.entry_price
                lowest_profit_pct = (pos.entry_price - lowest) / pos.entry_price

                # Determine stop level with breakeven and trailing
                # IMPORTANT: Once trailing is active, it stays active (use lowest_profit_pct)
                if pos.trailing_active or lowest_profit_pct >= activation_pct:
                    # Full trailing mode - stays active once triggered
                    trailing_stop = lowest * (1 + trailing_pct)
                    trailing_stop = min(
                        trailing_stop, pos.entry_price
                    )  # Never above entry
                    trailing_active = True

                    if not pos.trailing_active:
                        alerts.append(
                            {
                                "type": "TRAILING_ACTIVATED",
                                "symbol": pos.symbol,
                                "message": f"Trailing stop activated at ${trailing_stop:.2f}",
                                "profit_pct": lowest_profit_pct * 100,
                            }
                        )
                elif lowest_profit_pct >= breakeven_pct:
                    # Breakeven mode - triggered by lowest profit, not current
                    trailing_stop = pos.entry_price
                    trailing_active = False

                    if pos.trailing_stop > pos.entry_price or pos.trailing_stop == 0:
                        alerts.append(
                            {
                                "type": "BREAKEVEN",
                                "symbol": pos.symbol,
                                "message": f"Stop moved to breakeven at ${pos.entry_price:.2f}",
                                "profit_pct": lowest_profit_pct * 100,
                            }
                        )
                else:
                    trailing_stop = pos.stop_loss
                    trailing_active = False

                # Check if approaching stop (within 1%)
                distance_to_stop = (trailing_stop - current_price) / current_price
                if 0 < distance_to_stop < 0.01:
                    alerts.append(
                        {
                            "type": "STOP_WARNING",
                            "symbol": pos.symbol,
                            "message": f"Price ${current_price:.2f} approaching stop ${trailing_stop:.2f}",
                            "distance_pct": distance_to_stop * 100,
                        }
                    )

                # Update position in database
                self._update_trailing_data(
                    pos.id, pos.highest_price, lowest, trailing_stop, trailing_active
                )

                # Check exits
                if current_price >= trailing_stop:
                    # Check if there's a pending signal to reopen in same direction
                    has_same_signal = any(
                        s.get("symbol") == pos.symbol
                        and "SHORT" in s.get("direction", "")
                        for s in pending_signals
                    )
                    if has_same_signal and trailing_active:
                        # Skip closing - there's a signal to reopen immediately
                        # This avoids paying double commissions
                        alerts.append(
                            {
                                "type": "SKIP_CLOSE_SAME_SIGNAL",
                                "symbol": pos.symbol,
                                "message": "Skipped trailing stop - SHORT signal pending",
                            }
                        )
                        continue
                    reason = (
                        "trailing_stop"
                        if trailing_active
                        else (
                            "breakeven" if trailing_stop == pos.entry_price else "stop"
                        )
                    )
                    pnl = self.close_position(pos.id, current_price, reason=reason)
                    closed_positions.append((pos, reason.upper(), pnl))
                    continue
                elif current_price <= pos.target:
                    pnl = self.close_position(pos.id, pos.target, reason="target")
                    closed_positions.append((pos, "TARGET", pnl))
                    continue

        # Update drawdown with current prices
        self.update_drawdown(prices)

        return closed_positions, alerts

    def _update_trailing_data(
        self,
        position_id: int,
        highest_price: float,
        lowest_price: float,
        trailing_stop: float,
        trailing_active: bool,
    ):
        """Update trailing stop data for a position."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                UPDATE positions SET
                    highest_price = ?,
                    lowest_price = ?,
                    trailing_stop = ?,
                    trailing_active = ?
                WHERE id = ?
            """,
                (
                    highest_price,
                    lowest_price,
                    trailing_stop,
                    1 if trailing_active else 0,
                    position_id,
                ),
            )
            conn.commit()

    def get_stats(self) -> PortfolioStats:
        """Calculate comprehensive portfolio statistics."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row

            state = dict(
                conn.execute("SELECT * FROM portfolio_state WHERE id = 1").fetchone()
            )

            # Get closed trades
            trades = conn.execute(
                "SELECT * FROM positions WHERE status != 'open'"
            ).fetchall()

            stats = PortfolioStats()
            stats.total_trades = len(trades)
            stats.winning_trades = sum(1 for t in trades if t["pnl"] > 0)
            stats.losing_trades = sum(1 for t in trades if t["pnl"] < 0)
            stats.total_pnl = state["total_pnl"]

            if stats.total_trades > 0:
                stats.win_rate = (stats.winning_trades / stats.total_trades) * 100

                wins = [t["pnl"] for t in trades if t["pnl"] > 0]
                losses = [t["pnl"] for t in trades if t["pnl"] < 0]

                if wins:
                    stats.avg_win = sum(wins) / len(wins)
                    stats.largest_win = max(wins)

                if losses:
                    stats.avg_loss = sum(losses) / len(losses)
                    stats.largest_loss = min(losses)

                if stats.avg_loss != 0:
                    stats.profit_factor = (
                        abs(stats.avg_win * stats.winning_trades)
                        / abs(stats.avg_loss * stats.losing_trades)
                        if stats.losing_trades > 0
                        else float("inf")
                    )

                # Calculate average holding time
                holding_times = []
                for t in trades:
                    if t["exit_time"]:
                        entry = datetime.fromisoformat(t["entry_time"])
                        exit = datetime.fromisoformat(t["exit_time"])
                        holding_times.append((exit - entry).total_seconds() / 3600)
                if holding_times:
                    stats.avg_holding_time = sum(holding_times) / len(holding_times)

            stats.max_drawdown = state["max_drawdown"]

            return stats

    def get_trade_history(self, limit: int = 50) -> List[Dict]:
        """Get recent trade history."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT * FROM positions
                WHERE status != 'open'
                ORDER BY exit_time DESC
                LIMIT ?
            """,
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def reset(self):
        """Reset portfolio to initial state."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM positions")
            conn.execute("DELETE FROM trade_log")
            conn.execute("DELETE FROM equity_history")
            conn.execute(
                """
                UPDATE portfolio_state SET
                    cash = initial_capital,
                    equity = initial_capital,
                    total_pnl = 0,
                    peak_equity = initial_capital,
                    max_drawdown = 0,
                    trade_count = 0,
                    win_count = 0,
                    updated_at = ?
                WHERE id = 1
            """,
                (datetime.now().isoformat(),),
            )
            conn.commit()

    def snapshot_equity(self):
        """Record current equity for historical tracking."""
        with sqlite3.connect(self.db_path) as conn:
            cash = self.get_cash()
            positions = self.get_open_positions()
            positions_value = sum(p.shares * p.current_price for p in positions)
            equity = cash + positions_value

            # Get previous equity
            prev = conn.execute(
                "SELECT equity FROM equity_history ORDER BY id DESC LIMIT 1"
            ).fetchone()
            daily_pnl = equity - prev[0] if prev else 0

            conn.execute(
                """
                INSERT INTO equity_history (timestamp, equity, cash, positions_value, daily_pnl)
                VALUES (?, ?, ?, ?, ?)
            """,
                (datetime.now().isoformat(), equity, cash, positions_value, daily_pnl),
            )
            conn.commit()
