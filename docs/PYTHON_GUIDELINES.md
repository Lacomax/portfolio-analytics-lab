# Python Guidelines - Trading Bot

Guía de código específica para este proyecto. Para reglas de trading, ver `CLAUDE.md`.

---

## Principios Core

1. **Claridad > Cleverness**: Código que se entiende en 6 meses
2. **Funciona > Perfecto**: No over-engineer, el bot debe tradear
3. **Consistencia**: Seguir patrones existentes del proyecto
4. **Seguridad primero**: Nunca exponer API keys o credenciales

---

## Herramientas del Proyecto

| Propósito | Herramienta | Notas |
|-----------|-------------|-------|
| Data Frames | `pandas` | Estándar del proyecto (NO migrar a Polars) |
| JSON | `json` (stdlib) | Suficiente para nuestro uso (pocos KB, pocas ops) |
| HTTP | `requests` | Para APIs simples |
| Async | `asyncio` + `aiohttp` | Solo donde ya existe |
| Market Data | `yfinance` | Gratis, suficiente para paper trading |
| Broker | `ib-async` | Solo para IB Gateway |
| Testing | `pytest` | Con `pytest-asyncio` para tests async |
| Formatting | `ruff` | Reemplaza black, isort, flake8 |
| Logging | `print()` en CLI, `logging` en daemons | Ver sección abajo |

### ¿Por qué NO usamos...?

| Librería | Razón |
|----------|-------|
| `orjson` | Over-engineering, guardamos JSON cada 5 min, no millones/seg |
| `polars` | Migración pausada, pandas funciona bien (excepción: `backtests/backtest_signals.py` legacy) |
| `uv` | No hay pyproject.toml, pip funciona |
| `numba` | No tenemos loops críticos que optimizar |

---

## Estructura de Archivos

```
tradebot/
├── cli/                 # Herramientas de línea de comandos
├── src/                 # Módulos core (importables)
├── strategies/          # Estrategias de trading
├── validation/          # Walk-forward validation
├── tests/               # Tests unitarios
├── data/                # SQLite, JSON state, heartbeats
├── logs/                # Logs de operación
├── config/              # YAML configs
├── paper_trader.py      # V1 executor
├── paper_trader_v2.py   # V2 integrated trader
├── trader_daemon.py     # V1 signal scanner
└── telegram_daemon.py   # Bot de Telegram
```

---

## Convenciones de Código

### Naming

| Tipo | Convención | Ejemplo |
|------|------------|---------|
| Funciones/Variables | snake_case | `calculate_position_size` |
| Clases | PascalCase | `PaperTraderV2` |
| Constantes | UPPER_CASE | `MAX_POSITIONS` |
| Archivos | snake_case | `paper_trader_v2.py` |

### Constantes de Trading (NUNCA hardcodear)

```python
# BIEN - constantes al inicio del archivo
MAX_POSITIONS = 5
BREAKEVEN_PCT = 1.85
KILL_SWITCH_DRAWDOWN = 15.0

def check_entry():
    if len(positions) >= MAX_POSITIONS:  # Usa constante
        return False

# MAL - número mágico
def check_entry():
    if len(positions) >= 6:  # ¿Por qué 6?
        return False
```

### Logging: print vs logging

```python
# CLI tools (paper_trader_v2.py --status) → print()
def show_status():
    print(f"Equity: ${equity:,.2f}")
    print(f"Positions: {len(positions)}")

# Daemons (trader_daemon.py, telegram_daemon.py) → logging
import logging
logger = logging.getLogger(__name__)

def scan_market():
    logger.info(f"Scanning {len(symbols)} symbols")
    try:
        signals = get_signals()
    except Exception as e:
        logger.error(f"Scan failed: {e}")

# Híbrido (paper_trader_v2.py en modo daemon) → ambos
def run_cycle():
    print(f"[{datetime.now()}] Cycle start")  # Console visible
    logger.info("Cycle start")                 # También a archivo
```

### Type Hints (recomendado, no obligatorio)

```python
# Funciones públicas: SÍ type hints
def calculate_position_size(
    equity: float,
    risk_pct: float,
    stop_distance: float
) -> int:
    """Calculate shares to buy."""
    ...

# Funciones internas/pequeñas: opcional
def _format_price(p):
    return f"${p:,.2f}"
```

### Docstrings (solo funciones públicas complejas)

```python
# BIEN - función compleja necesita explicación
def calculate_atr_trailing_stop(
    symbol: str,
    direction: str,
    highest_price: float
) -> float:
    """
    Calculate trailing stop using ATR.
    
    Multipliers by asset type:
    - Stocks: 1.5x ATR
    - Crypto: 2.0x ATR
    - Leveraged ETFs: 2.5x ATR
    
    Returns:
        Stop price (always positive)
    """
    ...

# NO NECESARIO - función obvia
def get_equity(self) -> float:
    """Get current equity."""  # Redundante
    return self.cash + self.positions_value
```

---

## Patrones Específicos del Proyecto

### Fetch de Datos con Retry

```python
# Patrón estándar para yfinance (puede fallar)
def get_price(symbol: str, max_retries: int = 3) -> float | None:
    for attempt in range(max_retries):
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="1d")
            if not data.empty:
                return float(data['Close'].iloc[-1])
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(0.5)
                continue
            print(f"[ERROR] Failed to get price for {symbol}: {e}")
    return None
```

### State Persistence (Atómico)

```python
# BIEN - escritura atómica (no corrompe si crash)
import tempfile
import shutil

def save_state(self):
    state = {...}
    
    # Escribir a archivo temporal primero
    fd, temp_path = tempfile.mkstemp(suffix='.json')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(state, f, indent=2, default=str)
        # Mover atómicamente
        shutil.move(temp_path, self.STATE_FILE)
    except Exception:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise

# MAL - puede corromper archivo si crash durante write
def save_state(self):
    with open(self.STATE_FILE, 'w') as f:
        json.dump(state, f)
```

### Position Entry (Pattern)

```python
def enter_position(self, signal: dict) -> bool:
    """Standard entry pattern."""
    symbol = signal['symbol']
    
    # 1. Pre-flight checks
    if symbol in self.positions:
        print(f"[SKIP] Already in {symbol}")
        return False
    
    can_enter, reason = self.check_entry_conditions(symbol)
    if not can_enter:
        print(f"[SKIP] {symbol}: {reason}")
        return False
    
    # 2. Execute
    try:
        position = Position(
            symbol=symbol,
            direction=signal['direction'],
            entry_price=signal['entry_price'],
            shares=signal['shares'],
            stop_loss=signal['stop_loss'],
            target=signal['target'],
        )
        self.positions[symbol] = position
        
        # 3. Persist
        self.save_state()
        
        # 4. Notify
        print(f"[ENTRY] {symbol} {signal['direction']} @ ${signal['entry_price']:.2f}")
        return True
        
    except Exception as e:
        print(f"[ERROR] Entry failed for {symbol}: {e}")
        return False
```

### Error Handling

```python
# BIEN - específico y con log
try:
    data = yf.Ticker(symbol).history(period="5d")
except requests.exceptions.ConnectionError as e:
    logger.error(f"Network error fetching {symbol}: {e}")
    return None
except Exception as e:
    logger.error(f"Unexpected error fetching {symbol}: {e}")
    raise

# MAL - silencia errores
try:
    data = yf.Ticker(symbol).history(period="5d")
except:
    pass

# MAL - bare except
try:
    data = yf.Ticker(symbol).history(period="5d")
except:
    print("Error")
```

---

## Cosas que NUNCA Hacer

### 1. Hardcodear credenciales
```python
# MAL
API_KEY = "sk-ant-12345..."
IB_PASSWORD = "mypassword"

# BIEN
import os
API_KEY = os.getenv("ANTHROPIC_API_KEY")
```

### 2. Modificar constantes de riesgo sin backtest
```python
# PELIGROSO - estos valores están validados
MAX_POSITIONS = 10          # Era 6, ¿por qué cambiar?
BREAKEVEN_PCT = 1.0         # Era 1.85, perdiendo dinero
KILL_SWITCH_DRAWDOWN = 25   # Era 15, más riesgo
```

### 3. Usar defaults mutables
```python
# MAL
def process(items=[]):
    items.append(x)
    return items

# BIEN
def process(items=None):
    if items is None:
        items = []
    items.append(x)
    return items
```

### 4. Ignorar errores de API
```python
# MAL - asume que siempre funciona
price = yf.Ticker(symbol).history()['Close'].iloc[-1]

# BIEN - valida respuesta
data = yf.Ticker(symbol).history(period="1d")
if data.empty:
    return None
price = float(data['Close'].iloc[-1])
```

### 5. Commits con archivos de estado
```python
# .gitignore debe incluir:
data/*.json
data/*.db
logs/
.env
*.pyc
__pycache__/
```

---

## Pandas Específico

### Evitar warnings comunes

```python
# FutureWarning: Series to dict
# MAL
prices = df['Close']  # Series
result = {k: v for k, v in prices.items()}

# BIEN
prices = df['Close'].to_dict()

# SettingWithCopyWarning
# MAL
df[df['score'] > 40]['signal'] = 'BUY'

# BIEN
df.loc[df['score'] > 40, 'signal'] = 'BUY'
```

### Validar DataFrames de yfinance

```python
def validate_dataframe(df: pd.DataFrame, symbol: str) -> bool:
    """Validate yfinance data before using."""
    if df is None or df.empty:
        print(f"[WARN] No data for {symbol}")
        return False
    
    if df['Close'].isna().sum() > len(df) * 0.1:
        print(f"[WARN] >10% NaN values for {symbol}")
        return False
    
    # Check for price jumps >50% (data error)
    pct_change = df['Close'].pct_change().abs()
    if (pct_change > 0.5).any():
        print(f"[WARN] Suspicious price jump in {symbol}")
        return False
    
    return True
```

---

## Testing

### Estructura de tests
```
tests/
├── test_paper_trader_v2.py    # Tests del trader principal
├── test_signals.py            # Tests de señales
├── test_risk.py               # Tests de risk management
└── conftest.py                # Fixtures compartidos
```

### Patrón básico
```python
import pytest
from unittest.mock import Mock, patch

class TestPaperTraderV2:
    def test_entry_respects_max_positions(self):
        """No debe entrar si ya tiene MAX_POSITIONS."""
        trader = PaperTraderV2(initial_capital=10000)
        
        # Arrange: llenar posiciones
        for i in range(MAX_POSITIONS):
            trader.positions[f"SYM{i}"] = Mock()
        
        # Act
        result = trader.enter_position({'symbol': 'NEW', ...})
        
        # Assert
        assert result is False
        assert 'NEW' not in trader.positions
    
    @patch('paper_trader_v2.yf.Ticker')
    def test_handles_api_failure(self, mock_ticker):
        """Debe manejar fallos de yfinance gracefully."""
        mock_ticker.return_value.history.side_effect = Exception("API down")
        
        trader = PaperTraderV2()
        price = trader.get_price("AAPL")
        
        assert price is None  # No crash
```

### Ejecutar tests
```bash
# Todos los tests
pytest tests/ -v

# Solo un archivo
pytest tests/test_paper_trader_v2.py -v

# Con coverage
pytest tests/ --cov=. --cov-report=html

# Tests que coincidan con patrón
pytest tests/ -k "entry" -v
```

---

## Checklist Pre-Commit

Antes de commitear cambios:

- [ ] ¿El bot sigue funcionando? (`python paper_trader_v2.py --status`)
- [ ] ¿No hay credenciales en el código?
- [ ] ¿No hay `except:` sin especificar excepción?
- [ ] ¿Las constantes de riesgo no cambiaron sin razón?
- [ ] ¿Los tests pasan? (`pytest tests/ -v`)
- [ ] ¿Linting pasa? (`ruff check .`)

---

## Quick Reference

### Comandos útiles
```bash
# Formatear código
ruff format .

# Lint
ruff check .

# Fix lint automático
ruff check . --fix

# Type check (opcional)
mypy paper_trader_v2.py

# Tests
pytest tests/ -v
```

### Imports ordenados
```python
# 1. Standard library
import json
import os
from datetime import datetime
from pathlib import Path

# 2. Third-party
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

# 3. Local
from src.signals.unified_scorer import UnifiedSignalScorer
from src.risk.monitor import RiskMonitor
```

---

*Última actualización: 2026-01-08*
*Versión del proyecto: 2.59.0*
