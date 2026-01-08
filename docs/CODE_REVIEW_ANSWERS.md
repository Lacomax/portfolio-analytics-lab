# Code Review - Respuestas Completas

## 1. ARQUITECTURA Y DISENO (15 preguntas)

### 1.1 Estructura General

**1.1.1 Por que mantener V1 y V2 separados?**
- **Estado actual**: Separados intencionalmente para comparacion A/B en tiempo real
- **Recomendacion**: Si, seria mejor consolidar con perfiles configurables
- **Propuesta**: Un unico `PaperTrader` con `TradingProfile` (AGGRESSIVE, CONSERVATIVE, CUSTOM)
- **Prioridad**: Media - hacerlo despues de tener suficientes datos comparativos

**1.1.2 Consolidacion de 62 a ~25 subdirectorios?**
- **Impacto en tests**: Alto - muchos imports cambiarian
- **Plan**:
  1. Crear nueva estructura en rama separada
  2. Mover archivos con git mv (preserva historia)
  3. Actualizar imports automaticamente con `rope` o `bowler`
  4. Correr tests para verificar
- **Prioridad**: Baja - funcionalidad > estructura

**1.1.3 Patron Repository para abstraccion de datos?**
- **Estado actual**: No implementado
- **Beneficios**: Facilita testing, permite cambiar SQLite por PostgreSQL facilmente
- **Propuesta**:
```python
class TradeRepository(Protocol):
    def save_trade(self, trade: TradeRecord) -> int: ...
    def get_trades(self, symbol: str = None) -> List[TradeRecord]: ...

class SQLiteTradeRepository(TradeRepository): ...
class JSONTradeRepository(TradeRepository): ...
class MockTradeRepository(TradeRepository): ...  # Para tests
```
- **Prioridad**: Media

**1.1.4 Inyeccion de dependencias?**
- **Estado actual**: No - todo se instancia en `__init__`
- **Problema**: Testing dificil, acoplamiento alto
- **Propuesta**:
```python
def __init__(
    self,
    regime_detector: MarketRegimeDetector = None,
    calendar: TradingCalendar = None,
    ...
):
    self.regime_detector = regime_detector or MarketRegimeDetector()
```
- **Prioridad**: Media

**1.1.5 Acoplamiento alto?**
- **Estado actual**: Si, PaperTraderV2 conoce 10+ componentes directamente
- **Solucion**: Facade pattern o Service Locator
- **Prioridad**: Baja - funciona, pero dificulta mantenimiento

### 1.2 Flujo de Datos

**1.2.1 Validacion de datos de yfinance?**
- **Estado actual**: Minima - solo `if df is None or len(df) < 50`
- **Falta**:
  - Validar NaN/None values
  - Detectar outliers (precio 0 o negativo)
  - Verificar gaps temporales
- **Prioridad**: Alta - datos malos = decisiones malas

**1.2.2 Inconsistencias entre fuentes (Yahoo vs IB)?**
- **Estado actual**: No manejado - se usa solo Yahoo para paper trading
- **Impacto**: En produccion con IB, los precios pueden diferir 0.1-0.5%
- **Solucion**: Usar IB como fuente primaria en produccion
- **Prioridad**: Alta para produccion

**1.2.3 Flujo de senales unidireccional?**
- **Estado actual**: Si, unidireccional: Scanner -> Signal -> Validation -> Entry -> Management -> Exit
- **No hay ciclos**: Correcto

### 1.3 Separacion de Responsabilidades

**1.3.1 PaperTraderV2 hace demasiado?**
- **Estado actual**: Si, viola Single Responsibility Principle
- **Propuesta de division**:
  - `PositionManager`: entrada/salida de posiciones
  - `PriceService`: actualizacion de precios
  - `CostCalculator`: comisiones y slippage
  - `NotificationService`: Telegram
  - `TradeMemory`: persistencia de decisiones
- **Prioridad**: Media

**1.3.2 Logica de comisiones duplicada?**
- **Estado actual**: Si, duplicada en V1 y V2
- **Solucion**: Crear `src/costs/commission_calculator.py`
```python
class CommissionCalculator:
    def calculate(self, symbol: str, shares: float, price: float) -> float:
        if self._is_crypto(symbol):
            return price * shares * 0.0015  # 0.15%
        else:
            return max(1.0, shares * 0.005)  # $0.005/share, min $1
```
- **Prioridad**: Media

**1.3.3 Metodos en dataclasses?**
- **Estado actual**: Dataclasses son solo contenedores de datos
- **Propuesta**:
```python
@dataclass
class OpenPosition:
    ...
    def calculate_pnl(self, current_price: float) -> float:
        if self.direction == 'long':
            return (current_price - self.entry_price) * self.shares
        return (self.entry_price - current_price) * self.shares

    def calculate_pnl_pct(self, current_price: float) -> float:
        return self.calculate_pnl(current_price) / (self.entry_price * self.shares) * 100
```
- **Prioridad**: Baja - mejora legibilidad

### 1.4 Patrones de Diseno

**1.4.1 Patron Strategy para entrada/salida?**
- **Estado actual**: No implementado
- **Beneficio**: Intercambiar algoritmos sin modificar PaperTrader
```python
class EntryStrategy(Protocol):
    def should_enter(self, signal: Signal, context: TradingContext) -> bool: ...

class ConservativeEntry(EntryStrategy): ...
class AggressiveEntry(EntryStrategy): ...
```
- **Prioridad**: Media

**1.4.2 Sistema de eventos?**
- **Estado actual**: No existe
- **Beneficio**: Desacoplamiento total
```python
class EventBus:
    def publish(self, event: TradingEvent): ...
    def subscribe(self, event_type: Type, handler: Callable): ...

# Uso
event_bus.publish(PositionOpenedEvent(symbol="AAPL", direction="long"))
# Telegram, Logger, Memory todos reaccionan independientemente
```
- **Prioridad**: Baja - overengineering para el tamano actual

**1.4.3 State Machine para posiciones?**
- **Estado actual**: Implicito en el codigo
- **Propuesta**:
```python
class PositionState(Enum):
    PENDING = "pending"
    OPEN = "open"
    BREAKEVEN = "breakeven"
    TRAILING = "trailing"
    CLOSING = "closing"
    CLOSED = "closed"
```
- **Prioridad**: Baja

**1.4.4 Patron Observer para notificaciones?**
- **Estado actual**: Llamadas directas a Telegram
- **Propuesta**:
```python
class TradingObserver(Protocol):
    def on_position_opened(self, position: OpenPosition): ...
    def on_position_closed(self, trade: TradeRecord): ...

class TelegramObserver(TradingObserver): ...
class LoggingObserver(TradingObserver): ...
class MemoryObserver(TradingObserver): ...
```
- **Prioridad**: Media


## 2. GESTION DE RIESGOS (18 preguntas)

### 2.1 Position Sizing

**2.1.1 20% maximo por posicion - backtested?**
- **Estado actual**: Valor arbitrario conservador
- **Kelly Criterion**: No implementado
- **Recomendacion**: Implementar Kelly fraccional (Kelly/2 o Kelly/4)
```python
def kelly_size(win_rate: float, avg_win: float, avg_loss: float) -> float:
    kelly = (win_rate * avg_win - (1-win_rate) * avg_loss) / avg_win
    return min(kelly / 4, 0.20)  # Max 20%, Kelly/4 for safety
```
- **Prioridad**: Media

**2.1.2 Correlacion entre posiciones?**
- **Estado actual**: No se considera
- **Problema**: 3 crypto (BTC, ETH, SOL) correlacion ~0.8 = riesgo real ~2.4x
- **Solucion**:
```python
def get_portfolio_correlation_risk(positions: List[OpenPosition]) -> float:
    # Calcular correlacion rolling 30 dias
    # Ajustar position size si correlacion > 0.7
```
- **Prioridad**: Alta

**2.1.3 Ajuste de position sizing durante drawdown?**
- **Estado actual**: `size_mult` existe pero no se aplica consistentemente
- **Codigo actual**: Solo reduce 50% si health es WARNING
- **Prioridad**: Media

**2.1.4 Volatility targeting?**
- **Estado actual**: No implementado
- **Propuesta**: Target 2% volatility diaria por posicion
```python
def volatility_adjusted_size(symbol: str, base_size: float) -> float:
    vol = get_20d_volatility(symbol)
    target_vol = 0.02  # 2% daily
    return base_size * (target_vol / vol)
```
- **Prioridad**: Alta - especialmente para crypto vs stocks

### 2.2 Stop Loss y Trailing Stops

**2.2.1 Stop loss -8% para todos los activos?**
- **Estado actual**: Si, fijo para todos
- **Problema**: Crypto volatilidad 5-20%/dia, stocks 1-3%/dia
- **Solucion**: ATR-based stops
```python
def calculate_stop(symbol: str, entry: float, direction: str) -> float:
    atr = get_atr(symbol, period=14)
    multiplier = 2.0  # 2x ATR
    if direction == 'long':
        return entry - (atr * multiplier)
    return entry + (atr * multiplier)
```
- **Prioridad**: Alta

**2.2.2 Trailing stop contradictorio?**
- **Analisis**: Activar a +2% con 3% trail = stop en -1%
- **Es intencional?**: No parece logico
- **Correccion**: Trail desde highest, no desde entry
```python
# Actual (problematico):
trail_distance = position.entry_price * 0.03

# Corregido:
trail_distance = position.highest_price * 0.03
new_stop = position.highest_price - trail_distance
```
- **Prioridad**: Alta - BUG

**2.2.3 ATR-based stops?**
- **Estado actual**: No implementado
- **Prioridad**: Alta (ver 2.2.1)

**2.2.4 Breakeven considera comisiones?**
- **Estado actual**: No - breakeven a +1.5%
- **Comisiones reales**: ~0.35% round-trip
- **Breakeven real**: Deberia ser ~1.85%
- **Prioridad**: Media

**2.2.5 Gap protection?**
- **Estado actual**: No existe
- **Problema**: Apertura con gap -15%, stop en -8% se ejecuta a -15%
- **Solucion**: Max loss hard limit
```python
MAX_LOSS_PER_TRADE = 0.15  # 15% max loss even with gaps
actual_loss = min(calculated_loss, MAX_LOSS_PER_TRADE)
```
- **Prioridad**: Media

### 2.3 Circuit Breakers

**2.3.1 Timezone del circuit breaker?**
- **Estado actual**: No especificado claramente
- **Deberia ser**: ET (Eastern Time) para alinear con mercado US
- **Prioridad**: Media

**2.3.2 3 consecutive losses - duracion?**
- **Estado actual**: Pausa indefinida hasta intervencion manual
- **Recomendacion**: Auto-reset despues de 4 horas o nuevo dia de trading
- **Prioridad**: Media

**2.3.3 Revenge trading protection?**
- **Estado actual**: No existe cool-down
- **Propuesta**: 30 minutos minimo entre trades del mismo simbolo
- **Prioridad**: Media

**2.3.4 Alertas de circuit breakers?**
- **Estado actual**: Si, via Telegram
- **Prioridad**: OK

### 2.4 Exposicion y Concentracion

**2.4.1 Maximo drawdown teorico?**
- **Calculo**: 6 posiciones x 8% stop = 48% max
- **Peor caso con gaps**: 6 x 15% = 90%
- **Mitigacion**: Reducir max positions o max % por posicion
- **Prioridad**: Alta

**2.4.2 Exposicion por sector?**
- **Estado actual**: No se monitorea
- **Problema**: IONQ, RGTI, QBTS = 100% quantum computing
- **Solucion**: Max 2 posiciones por sector
- **Prioridad**: Media

**2.4.3 Limite de leveraged ETFs?**
- **Estado actual**: No hay limite especifico
- **Problema**: TZA, SOXS, LABD son 3x leverage
- **Propuesta**: Max 1 leveraged ETF a la vez, position size 50%
- **Prioridad**: Alta

**2.4.4 Black swan protection?**
- **Estado actual**: Minimal
- **Propuesta**:
  - Max 50% capital en posiciones totales
  - Stop limit orders en lugar de stop market
  - Hedging con opciones (futuro)
- **Prioridad**: Alta para produccion

**2.4.5 VaR del portfolio?**
- **Estado actual**: No implementado
- **Propuesta**: VaR 95% diario
```python
def calculate_var(positions: List, confidence: float = 0.95) -> float:
    portfolio_returns = calculate_portfolio_returns(positions, days=252)
    return np.percentile(portfolio_returns, (1 - confidence) * 100)
```
- **Prioridad**: Media


## 3. CALIDAD DEL CODIGO (15 preguntas)

### 3.1 Error Handling

**3.1.1 except Exception: pass en Telegram?**
- **Estado actual**: Silencia errores de notificacion
- **Problema**: No se sabe si Telegram falla
- **Solucion**:
```python
except Exception as e:
    logger.warning(f"Telegram notification failed: {e}")
```
- **Prioridad**: Media

**3.1.2 _get_current_price() devuelve None?**
- **Estado actual**: No hay retry ni fallback
- **Propuesta**:
```python
@retry(attempts=3, delay=1)
def _get_current_price(self, symbol: str) -> Optional[float]:
    # Primary: Yahoo Finance
    price = self._try_yahoo(symbol)
    if price:
        return price
    # Fallback: cached price
    return self._get_cached_price(symbol)
```
- **Prioridad**: Alta

**3.1.3 Rate limits de Yahoo Finance?**
- **Estado actual**: No se manejan
- **Limite**: ~2000 requests/hora
- **Solucion**: Rate limiter + caching
- **Prioridad**: Media

**3.1.4 Perdida de conexion a Internet?**
- **Estado actual**: Falla silenciosamente
- **Propuesta**: Health check periodico + alertas
- **Prioridad**: Media

**3.1.5 Distinguir errores de API vs logica?**
- **Estado actual**: No
- **Propuesta**: Excepciones custom
```python
class APIError(Exception): ...
class DataValidationError(Exception): ...
class TradingLogicError(Exception): ...
```
- **Prioridad**: Media

### 3.2 Logging

**3.2.1 print() vs logging module?**
- **Estado actual**: Mayormente print()
- **Propuesta**: Migrar a logging
```python
import logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Handlers
file_handler = logging.FileHandler('logs/trading.log')
telegram_handler = TelegramHandler()  # Custom
```
- **Prioridad**: Media

**3.2.2 Logs persistentes?**
- **Estado actual**: Parcial - algunos daemons tienen .log files
- **Propuesta**: Todos los daemons con rotating file logs
- **Prioridad**: Media

**3.2.3 Logging de decisiones?**
- **Estado actual**: Parcial
- **Propuesta**: Decision log estructurado
```python
logger.info(json.dumps({
    "event": "ENTRY_DECISION",
    "symbol": "AAPL",
    "decision": "ACCEPTED",
    "reasons": ["score=52", "quality=EXCELLENT", "regime=BULL"],
    "timestamp": datetime.now().isoformat()
}))
```
- **Prioridad**: Alta para auditoria

### 3.3 Type Hints y Documentacion

**3.3.1 Type hints incompletos?**
- **Estado actual**: Parcial
- **Prioridad**: Baja

**3.3.2 Docstrings?**
- **Estado actual**: Inconsistente
- **Prioridad**: Baja

**3.3.3 mypy/pyright?**
- **Estado actual**: No se usa
- **Propuesta**: Agregar a CI/CD
- **Prioridad**: Baja

### 3.4 Testing

**3.4.1 Coverage actual?**
- **Estado actual**: Desconocido, ~72 archivos de tests
- **Propuesta**: Correr `pytest --cov` y establecer minimo 70%
- **Prioridad**: Media

**3.4.2 Tests de integracion?**
- **Estado actual**: Algunos
- **Falta**: Flujo completo signal -> exit
- **Prioridad**: Alta

**3.4.3 Tests de circuit breakers?**
- **Estado actual**: Desconocido
- **Prioridad**: Alta - son criticos

**3.4.4 Tests con datos reales?**
- **Estado actual**: Algunos backtests
- **Prioridad**: Media


## 4. ESTRATEGIAS Y SENALES (12 preguntas)

### 4.1 Signal Generation

**4.1.1 Pesos de UnifiedSignalScorer optimizados?**
- **Estado actual**: Probablemente empiricos, no optimizados matematicamente
- **Propuesta**: Grid search o Bayesian optimization
- **Prioridad**: Media

**4.1.2 Umbral score > 40 backtested?**
- **Estado actual**: Si, validado con ~60% win rate
- **Prioridad**: OK

**4.1.3 EXCELLENT vs GOOD diferencia practica?**
- **Estado actual**: No hay datos comparativos
- **Propuesta**: Trackear win rate por quality level
- **Prioridad**: Media

**4.1.4 Rebalanceo de pesos?**
- **Estado actual**: No - pesos estaticos
- **Propuesta**: Rebalanceo mensual basado en performance
- **Prioridad**: Baja

### 4.2 Timeframes

**4.2.1 Stop loss en 4H tarda horas?**
- **Estado actual**: Si, solo se evalua cada scan (2-5 min)
- **Solucion para produccion**: Ordenes stop reales en el broker
- **Prioridad**: Alta para produccion

**4.2.2 Multi-timeframe analysis?**
- **Estado actual**: No implementado
- **Propuesta**: Confirmar 5m con 1H trend
- **Prioridad**: Media

**4.2.3 4H crypto overfitting?**
- **Estado actual**: Posible - solo validado in-sample
- **Propuesta**: Walk-forward validation
- **Prioridad**: Media

### 4.3 Market Regime

**4.3.1 Como se detecta el regimen?**
- **Indicadores**: EMA 20/50/200, ADX, VIX
- **BULL**: Price > EMA200, EMA20 > EMA50
- **BEAR**: Price < EMA200, EMA20 < EMA50
- **SIDEWAYS**: ADX < 25

**4.3.2 Frecuencia de actualizacion?**
- **Estado actual**: Cada scan (5 min)
- **Prioridad**: OK

**4.3.3 Lag en cambio de regimen?**
- **Estado actual**: Si, hay lag inherente en EMAs
- **Mitigacion**: Usar senales de confirmacion
- **Prioridad**: Media

### 4.4 Filtros Adicionales

**4.4.1 Fear & Greed "Extreme" umbral?**
- **Estado actual**: >75 = Extreme Greed, <25 = Extreme Fear
- **Prioridad**: OK

**4.4.2 Calendario actualizado para 2026?**
- **Estado actual**: Hardcoded algunas fechas
- **Propuesta**: API de calendario economico (investing.com, forexfactory)
- **Prioridad**: Media


## 5. SEGURIDAD (12 preguntas)

### 5.1 API Keys

**5.1.1 API keys en .env?**
- **Estado actual**: Si, .env en .gitignore
- **Falta**: pre-commit hook para detectar secrets
- **Prioridad**: Media

**5.1.2 Rotacion de API keys?**
- **Estado actual**: No se hace
- **Propuesta**: Recordatorio trimestral
- **Prioridad**: Baja

**5.1.3 Permisos minimos IB?**
- **Estado actual**: Si, solo trading, no withdrawal
- **Prioridad**: OK

**5.1.4 IP whitelisting?**
- **Estado actual**: No configurado
- **Prioridad**: Media para produccion

### 5.2 Datos Sensibles

**5.2.1 paper_trading_v2.json expuesto?**
- **Estado actual**: En directorio del proyecto
- **Propuesta**: Mover a ~/.tradebot/ con permisos 600
- **Prioridad**: Baja para paper trading

**5.2.2 Logs con info sensible?**
- **Estado actual**: Si, contienen balances
- **Prioridad**: Media

**5.2.3 Datos sanitizados para Telegram?**
- **Estado actual**: No se envian tokens/keys
- **Prioridad**: OK

### 5.3 Integridad

**5.3.1 Validacion de integridad del codigo?**
- **Estado actual**: No
- **Prioridad**: Baja

**5.3.2 Ordenes maliciosas?**
- **Estado actual**: No hay proteccion especifica
- **Mitigacion actual**: Paper trading, limites hardcoded
- **Prioridad**: Alta para produccion

**5.3.3 Inyeccion de simbolos en watchlist?**
- **Estado actual**: No hay validacion
- **Propuesta**: Whitelist de simbolos permitidos
- **Prioridad**: Media

**5.3.4 Replay attacks?**
- **Estado actual**: No aplica (no hay API expuesta)
- **Prioridad**: N/A

**5.3.5 Validacion de estado al cargar?**
- **Estado actual**: Minima
- **Propuesta**: Schema validation con pydantic
- **Prioridad**: Media


## 6. PERFORMANCE Y ESCALABILIDAD (10 preguntas)

### 6.1 Eficiencia

**6.1.1 Batching de llamadas API?**
- **Estado actual**: No, 1 llamada por simbolo
- **Propuesta**: yfinance.download() acepta multiples simbolos
```python
data = yf.download(['AAPL', 'GOOG', 'MSFT'], period='1d')
```
- **Prioridad**: Alta

**6.1.2 Caching de precios?**
- **Estado actual**: No
- **Propuesta**: Cache con TTL de 60 segundos
- **Prioridad**: Media

**6.1.3 Limites de scan arbitrarios?**
- **Estado actual**: 10 stocks, 8 crypto hardcoded
- **Razon**: Evitar rate limits
- **Prioridad**: OK

**6.1.4 Tiempo de ciclo?**
- **Estado actual**: ~30-60 segundos para scan completo
- **Intervalo**: 5 minutos
- **Estado**: OK

### 6.2 Recursos

**6.2.1 Memory leaks?**
- **Estado actual**: No monitoreado
- **Propuesta**: Profiling periodico con memory_profiler
- **Prioridad**: Baja

**6.2.2 Historial de trades ilimitado?**
- **Estado actual**: Si, self.trades crece indefinidamente
- **Propuesta**: Limitar a ultimos 1000 trades en memoria
- **Prioridad**: Baja

**6.2.3 DataFrames liberados?**
- **Estado actual**: Si, son variables locales
- **Prioridad**: OK

### 6.3 Concurrencia

**6.3.1 Single-threaded?**
- **Estado actual**: Si
- **Propuesta**: asyncio para llamadas API
- **Prioridad**: Media

**6.3.2 Lock en archivo de estado?**
- **Estado actual**: No hay lock
- **Problema**: Dos instancias pueden corromper estado
- **Propuesta**: File lock o PID file
- **Prioridad**: Media

**6.3.3 Paralelizar scans?**
- **Estado actual**: No
- **Propuesta**: concurrent.futures.ThreadPoolExecutor
- **Prioridad**: Baja


## 7. OPERACIONES Y MONITOREO (10 preguntas)

### 7.1 Deployment

**7.1.1 Como se despliega?**
- **Estado actual**: PowerShell Start-Process manual
- **Propuesta**: systemd service o Docker
- **Prioridad**: Media

**7.1.2 Health checks automaticos?**
- **Estado actual**: daemon_watchdog.py (nuevo)
- **Prioridad**: OK

**7.1.3 Monitoreo CPU/memoria?**
- **Estado actual**: No
- **Propuesta**: prometheus + grafana
- **Prioridad**: Baja

**7.1.4 Runbook para incidentes?**
- **Estado actual**: No existe
- **Propuesta**: Crear docs/RUNBOOK.md
- **Prioridad**: Media

### 7.2 Observabilidad

**7.2.1 Metricas en tiempo real?**
- **Estado actual**: Solo via Telegram commands
- **Propuesta**: Dashboard web
- **Prioridad**: Media

**7.2.2 A/B testing V1 vs V2?**
- **Estado actual**: Si, corriendo en paralelo con capital separado
- **Prioridad**: OK

**7.2.3 Alertas de anomalias?**
- **Estado actual**: Solo circuit breakers
- **Propuesta**: Alertas por P&L inusual, muchos trades, etc.
- **Prioridad**: Media

### 7.3 Disaster Recovery

**7.3.1 Restauracion tras reinicio?**
- **Estado actual**: Si, _load_state() en V2
- **Prioridad**: OK

**7.3.2 Backups?**
- **Estado actual**: Manuales (backup_*.db)
- **Propuesta**: Backup automatico diario
- **Prioridad**: Media

**7.3.3 Rollback de codigo?**
- **Estado actual**: Git
- **Prioridad**: OK


## 8. ASPECTOS FINANCIEROS Y REGULATORIOS (10 preguntas)

### 8.1 Costos Reales

**8.1.1 Comisiones IBKR completas?**
- **Estado actual**: Solo comision basica
- **Falta**: SEC fee ($0.000008/share), TAF fee ($0.000119/share)
- **Impacto**: ~$0.0001/share adicional
- **Prioridad**: Baja

**8.1.2 Spread bid-ask real?**
- **Estado actual**: 0.02% fijo
- **Realidad**: Puede ser 0.1-1% en activos iliquidos
- **Propuesta**: Usar bid-ask real de API
- **Prioridad**: Media

**8.1.3 Slippage realista?**
- **Estado actual**: 0.05% fijo
- **Realidad**: 0.1-1% en crypto volatil
- **Propuesta**: Slippage variable por volatilidad
- **Prioridad**: Media

**8.1.4 Costos de financiamiento?**
- **Estado actual**: No se consideran (posiciones intraday)
- **Prioridad**: Baja para estrategia actual

### 8.2 Tax Implications

**8.2.1 Reporte fiscal?**
- **Estado actual**: No genera reportes
- **Propuesta**: Export a CSV compatible con tax software
- **Prioridad**: Media para produccion

**8.2.2 Wash sale tracking?**
- **Estado actual**: No
- **Prioridad**: Media para produccion (USA)

**8.2.3 Short-term vs long-term gains?**
- **Estado actual**: Todas son short-term (< 1 ano)
- **Prioridad**: N/A

### 8.3 Compliance

**8.3.1 Regulaciones de trading automatizado?**
- **Estado actual**: Paper trading, no regulado
- **Para produccion**: Consultar con abogado
- **Prioridad**: Alta para produccion

**8.3.2 Pattern day trader?**
- **Estado actual**: No se monitorea
- **Regla**: 4+ day trades en 5 dias con cuenta < $25k
- **Propuesta**: Agregar contador de day trades
- **Prioridad**: Media para produccion USA

**8.3.3 Logs para auditoria?**
- **Estado actual**: Parcial
- **Prioridad**: Alta para produccion


## 9. MEJORAS FUTURAS (8 preguntas)

### 9.1 Features Potenciales

**9.1.1 Machine Learning?**
- **Estado actual**: No
- **Propuesta**: Empezar con Random Forest para clasificacion de senales
- **Prioridad**: Baja - necesita mas datos historicos

**9.1.2 Sentiment analysis Twitter/Reddit?**
- **Estado actual**: Solo Fear & Greed index
- **Propuesta**: VADER sentiment en r/wallstreetbets, crypto twitter
- **Prioridad**: Media

**9.1.3 Options trading?**
- **Estado actual**: No
- **Propuesta**: Covered calls para income, puts para hedging
- **Prioridad**: Baja

**9.1.4 Multi-account support?**
- **Estado actual**: No
- **Propuesta**: Config por cuenta
- **Prioridad**: Baja

### 9.2 Integraciones

**9.2.1 TradingView integration?**
- **Estado actual**: No
- **Propuesta**: Webhook receiver para alertas
- **Prioridad**: Media

**9.2.2 Webhooks adicionales?**
- **Estado actual**: Solo Telegram
- **Propuesta**: Discord, Slack, email
- **Prioridad**: Baja

**9.2.3 Dashboard web?**
- **Estado actual**: No
- **Propuesta**: Streamlit o Dash
- **Prioridad**: Media

**9.2.4 API REST propia?**
- **Estado actual**: No
- **Propuesta**: FastAPI para consultas externas
- **Prioridad**: Baja


## 10. PREGUNTAS ESPECIFICAS DEL CODIGO (10 preguntas)

**10.1 Linea 139: lowest_price = float('inf')**
- **Problema**: Si nunca se actualiza, trailing stop para shorts incorrecto
- **Solucion**: Inicializar con entry_price
```python
lowest_price: float = 0.0  # Se actualiza en enter_position
```
- **Prioridad**: Alta - BUG

**10.2 Linea 351: position_value += entry_value + unrealized**
- **Analisis**: Para shorts, entry_value es positivo (cash recibido), unrealized puede ser negativo
- **Estado**: Parece correcto, pero confuso
- **Propuesta**: Refactorizar para claridad
- **Prioridad**: Baja

**10.3 Linea 468: len(df) < 50**
- **Razon**: Indicadores (RSI 14, EMA 50) necesitan historia
- **Estado**: Correcto
- **Prioridad**: OK

**10.4 Linea 507: 'NEUTRAL' asume 'short'**
- **Problema**: Si signal.direction es 'NEUTRAL', retorna 'short' incorrectamente
- **Solucion**:
```python
if 'LONG' in signal.direction:
    direction = 'long'
elif 'SHORT' in signal.direction:
    direction = 'short'
else:
    return False, "Neutral signal", None
```
- **Prioridad**: Alta - BUG

**10.5 Linea 662-663: trail_distance fijo a entry_price**
- **Problema**: El trail no se ajusta dinamicamente
- **Solucion**:
```python
trail_distance = position.highest_price * 0.03  # Relativo al high
new_stop = position.highest_price - trail_distance
```
- **Prioridad**: Alta - BUG

**10.6 Linea 795-803: Loop limita scan**
- **Analisis**: Si hay 2 oportunidades en stocks, crypto si se escanea (son loops separados)
- **Estado**: Correcto - son loops independientes
- **Prioridad**: OK

**10.7 Linea 867-868: drawdown > 3% para cerrar longs en BEAR**
- **Razon**: Evitar cerrar posiciones ganadoras solo por cambio de regimen
- **Estado**: Logica razonable
- **Prioridad**: OK

**10.8 memory_trade_id puede ser None?**
- **Razon**: Memory system es opcional (puede fallar import)
- **Estado**: Acceptable - graceful degradation
- **Propuesta**: Logging cuando falla
- **Prioridad**: Baja

**10.9 refresh_prices() sin throttling?**
- **Problema**: Multiples llamadas generan spam de API
- **Solucion**:
```python
def refresh_prices(self, min_interval: int = 30):
    if self._last_refresh and (datetime.now() - self._last_refresh).seconds < min_interval:
        return  # Skip if refreshed recently
    # ... refresh logic
    self._last_refresh = datetime.now()
```
- **Prioridad**: Media

**10.10 save_state() puede corromper archivo?**
- **Problema**: Si muere durante escritura, archivo corrupto
- **Solucion**: Write to temp + atomic rename
```python
def save_state(self):
    temp_file = self.state_file.with_suffix('.tmp')
    with open(temp_file, 'w') as f:
        json.dump(state, f, indent=2)
    temp_file.replace(self.state_file)  # Atomic on POSIX
```
- **Prioridad**: Alta


## RESUMEN DE PRIORIDADES

### ALTA (Hacer ahora)
1. BUG: Trail distance fijo a entry_price (10.5)
2. BUG: lowest_price = inf (10.1)
3. BUG: NEUTRAL asume short (10.4)
4. Validacion de datos de yfinance (1.2.1)
5. Correlacion entre posiciones (2.1.2)
6. ATR-based stops (2.2.1)
7. Limite de leveraged ETFs (2.4.3)
8. Retry en _get_current_price (3.1.2)
9. Batching de llamadas API (6.1.1)
10. Atomic save_state (10.10)

### MEDIA (Proximas semanas)
- Inyeccion de dependencias
- Patron Repository
- Commission calculator compartido
- Logging estructurado
- Tests de integracion
- Dashboard web
- Backups automaticos

### BAJA (Futuro)
- Event system
- Machine learning
- Options trading
- Type hints completos
