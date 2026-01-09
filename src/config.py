#!/usr/bin/env python3
"""
Configuration loader for Trading Bot.
Loads settings from config.yaml with type hints and validation.
"""

from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
import yaml
import logging

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_FILE = PROJECT_ROOT / "config.yaml"


@dataclass
class PositionConfig:
    max_total: int
    max_stocks: int
    max_crypto: int
    max_position_pct: float


@dataclass
class EntryThresholds:
    min_quality: str
    min_score: int


@dataclass
class TrailingStopConfig:
    stock: float
    crypto: float
    leveraged: float


@dataclass
class ExitConfig:
    breakeven_pct: float
    trailing_stop: TrailingStopConfig


@dataclass
class SectorLimitsConfig:
    max_per_sector: int
    max_quantum: int
    max_leveraged: int


@dataclass
class TimingConfig:
    scan_interval_seconds: int
    cooldown_minutes: int
    price_cache_seconds: int


@dataclass
class CommissionRates:
    rate_pct: Optional[float] = None
    per_share: Optional[float] = None
    min_usd: float = 1.0
    max_pct: Optional[float] = None
    spread_pct: float = 0.0
    slippage_pct: float = 0.0


@dataclass
class PathsConfig:
    data_dir: Path
    logs_dir: Path
    state_file: Path
    signals_file: Path
    decisions_file: Path
    heartbeat_file: Path
    watchlist_file: Path
    kill_switch_file: Path


class Config:
    """Main configuration class with all settings."""

    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = config_path or CONFIG_FILE
        self._raw: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        try:
            with open(self.config_path, "r") as f:
                self._raw = yaml.safe_load(f)
            logger.info(f"Config loaded from {self.config_path}")
        except FileNotFoundError:
            logger.warning(f"Config not found: {self.config_path}")
            self._raw = {}
        except yaml.YAMLError as e:
            logger.error(f"Config parse error: {e}")
            self._raw = {}

    @property
    def positions(self) -> PositionConfig:
        p = self._raw.get("positions", {})
        return PositionConfig(
            max_total=p.get("max_total", 5),
            max_stocks=p.get("max_stocks", 3),
            max_crypto=p.get("max_crypto", 3),
            max_position_pct=p.get("max_position_pct", 0.20)
        )

    @property
    def exit(self) -> ExitConfig:
        e = self._raw.get("exit", {})
        ts = e.get("trailing_stop", {})
        return ExitConfig(
            breakeven_pct=e.get("breakeven_pct", 0.75),
            trailing_stop=TrailingStopConfig(
                stock=ts.get("stock", 1.5),
                crypto=ts.get("crypto", 2.0),
                leveraged=ts.get("leveraged", 2.5)
            )
        )

    @property
    def sector_limits(self) -> SectorLimitsConfig:
        s = self._raw.get("sector_limits", {})
        return SectorLimitsConfig(
            max_per_sector=s.get("max_per_sector", 2),
            max_quantum=s.get("max_quantum", 2),
            max_leveraged=s.get("max_leveraged", 1)
        )

    @property
    def timing(self) -> TimingConfig:
        t = self._raw.get("timing", {})
        return TimingConfig(
            scan_interval_seconds=t.get("scan_interval_seconds", 60),
            cooldown_minutes=t.get("cooldown_minutes", 30),
            price_cache_seconds=t.get("price_cache_seconds", 30)
        )

    @property
    def paths(self) -> PathsConfig:
        p = self._raw.get("paths", {})
        return PathsConfig(
            data_dir=PROJECT_ROOT / p.get("data_dir", "data"),
            logs_dir=PROJECT_ROOT / p.get("logs_dir", "logs"),
            state_file=PROJECT_ROOT / p.get("state_file", "data/paper_trading_v3.json"),
            signals_file=PROJECT_ROOT / p.get("signals_file", "data/v3_signals.json"),
            decisions_file=PROJECT_ROOT / p.get("decisions_file", "data/v3_decisions.jsonl"),
            heartbeat_file=PROJECT_ROOT / p.get("heartbeat_file", "data/heartbeat_v3.json"),
            watchlist_file=PROJECT_ROOT / p.get("watchlist_file", "data/validated_watchlist.json"),
            kill_switch_file=PROJECT_ROOT / p.get("kill_switch_file", "STOP_TRADING")
        )

    @property
    def leveraged_etfs(self) -> List[str]:
        return self._raw.get("leveraged_etfs", [
            "SOXL", "SOXS", "LABD", "LABU", "TZA", 
            "TQQQ", "SQQQ", "UVXY", "BOIL", "JDST", "DUST"
        ])

    def get_entry_threshold(self, portfolio: str) -> tuple:
        e = self._raw.get("entry", {}).get(portfolio, {})
        return e.get("min_quality", "EXCELLENT"), e.get("min_score", 35)

    def get_commission_config(self, asset_type: str) -> CommissionRates:
        c = self._raw.get("commissions", {}).get(asset_type, {})
        return CommissionRates(
            rate_pct=c.get("rate_pct"),
            per_share=c.get("per_share"),
            min_usd=c.get("min_usd", 1.0),
            max_pct=c.get("max_pct"),
            spread_pct=c.get("spread_pct", 0.0),
            slippage_pct=c.get("slippage_pct", 0.0)
        )


_config: Optional[Config] = None


def get_config() -> Config:
    global _config
    if _config is None:
        _config = Config()
    return _config


def reload_config() -> Config:
    global _config
    _config = Config()
    return _config