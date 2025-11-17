#!/usr/bin/env python3
"""
POSITION MANAGER - Interactive Brokers Position Management
==========================================================
Gestión de posiciones abiertas con IB
"""

from typing import List, Dict, Optional
from dataclasses import dataclass
import logging

try:
    from ib_async import IB
    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False

logger = logging.getLogger(__name__)


@dataclass
class Position:
    """Información de una posición"""
    symbol: str
    position: float  # Positivo=long, negativo=short
    avg_cost: float
    market_price: float
    market_value: float
    unrealized_pnl: float
    realized_pnl: float
    contract: any

    @property
    def side(self) -> str:
        return "LONG" if self.position > 0 else "SHORT" if self.position < 0 else "FLAT"

    def to_dict(self) -> Dict:
        return {
            'symbol': self.symbol,
            'position': self.position,
            'side': self.side,
            'avg_cost': self.avg_cost,
            'market_price': self.market_price,
            'market_value': self.market_value,
            'unrealized_pnl': self.unrealized_pnl,
            'realized_pnl': self.realized_pnl
        }


class PositionManager:
    """Gestor de posiciones para IB"""

    def __init__(self, ib: IB, account_id: str):
        if not IB_ASYNC_AVAILABLE:
            raise ImportError("ib-async required")

        self.ib = ib
        self.account_id = account_id
        logger.info(f"PositionManager initialized for {account_id}")

    def get_all_positions(self) -> List[Position]:
        """Obtiene todas las posiciones abiertas"""
        try:
            ib_positions = self.ib.positions(self.account_id)
            result = []

            for pos in ib_positions:
                position = Position(
                    symbol=pos.contract.symbol,
                    position=pos.position,
                    avg_cost=pos.avgCost,
                    market_price=getattr(pos, 'marketPrice', 0.0),
                    market_value=getattr(pos, 'marketValue', 0.0),
                    unrealized_pnl=getattr(pos, 'unrealizedPNL', 0.0),
                    realized_pnl=getattr(pos, 'realizedPNL', 0.0),
                    contract=pos.contract
                )
                result.append(position)

            return result

        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []

    def get_position(self, symbol: str) -> Optional[Position]:
        """Obtiene posición de un símbolo específico"""
        positions = self.get_all_positions()
        for pos in positions:
            if pos.symbol == symbol:
                return pos
        return None

    def has_position(self, symbol: str) -> bool:
        """Verifica si tiene posición en un símbolo"""
        return self.get_position(symbol) is not None

    def get_total_pnl(self) -> Dict[str, float]:
        """Calcula PnL total de todas las posiciones"""
        positions = self.get_all_positions()

        total_unrealized = sum(p.unrealized_pnl for p in positions)
        total_realized = sum(p.realized_pnl for p in positions)
        total_pnl = total_unrealized + total_realized

        return {
            'unrealized': total_unrealized,
            'realized': total_realized,
            'total': total_pnl
        }

    def print_positions_summary(self):
        """Imprime resumen de posiciones"""
        positions = self.get_all_positions()

        print(f"\n{'='*70}")
        print(f"POSITIONS SUMMARY - Account: {self.account_id}")
        print(f"{'='*70}")

        if not positions:
            print("No open positions")
            return

        print(f"{'Symbol':<10} {'Side':<6} {'Qty':>8} {'Avg Cost':>12} {'Mkt Price':>12} {'P&L':>12}")
        print(f"{'-'*70}")

        for pos in positions:
            pnl_str = f"${pos.unrealized_pnl:>10,.2f}"
            print(f"{pos.symbol:<10} {pos.side:<6} {pos.position:>8.2f} "
                  f"${pos.avg_cost:>10,.2f} ${pos.market_price:>10,.2f} {pnl_str}")

        pnl_summary = self.get_total_pnl()
        print(f"{'-'*70}")
        print(f"Total P&L: ${pnl_summary['total']:,.2f} "
              f"(Unrealized: ${pnl_summary['unrealized']:,.2f}, "
              f"Realized: ${pnl_summary['realized']:,.2f})")
        print(f"{'='*70}")

    def __repr__(self):
        positions = self.get_all_positions()
        return f"PositionManager(account={self.account_id}, positions={len(positions)})"
