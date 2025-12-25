# 🚀 DAX Intraday Trading Bot v2.0

**El mejor sistema de trading automatizado profesional para DAX Futures (FDAX)**

Sistema completo de trading algorítmico con optimización avanzada, métricas profesionales, trading automático/manual, y notificaciones Telegram.

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

---

## 🌟 Características Principales

### 📊 Estrategias Avanzadas
- **10 Estrategias Profesionales** incluyendo:
  - MACD Triple (MACD + RSI + Stochastic)
  - Ichimoku Cloud completo
  - ADX Trend Following
  - SuperTrend con ATR
  - Bollinger Bands, Mean Reversion, VWAP
  - SMA Crossover, Momentum Breakout
  - Sistema Ensemble con pesos optimizables

### 🧬 Optimización de Élite
- **Algoritmo Genético Mejorado** con elitismo y niching
- **Optimización Bayesiana** para búsqueda eficiente
- **Multi-Objetivo (NSGA-II)** para Pareto-optimal solutions
- **Modo Híbrido** combina múltiples métodos
- **Walk-Forward Validation** para prevenir overfitting

### 📈 Métricas Profesionales
- Calmar Ratio, Sortino Ratio, Omega Ratio
- Kelly Criterion para position sizing óptimo
- VaR y CVaR para riesgo de cola
- MAE/MFE para optimizar SL/TP
- Ulcer Index, Pain Index, Information Ratio

### 🤖 Trading Automático + Manual
- **Modos:** Backtest, Paper, Live, Notify-Only
- **Ejecución:** Automática, Aprobación Manual, Solo Notificaciones
- **Risk Management:** Límites de posición, stop-loss automático
- **Trading Hours:** Control de horario de trading

### 📱 Bot de Telegram
- Notificaciones de señales en tiempo real
- Comandos interactivos (/status, /pnl, /positions, /trades)
- Aprobación manual de trades
- Reportes diarios automáticos
- Alertas de errores

### 📝 Logging Profesional
- Archivos separados: trades, errors, performance, optimization
- Rotación automática por tamaño/tiempo
- Compresión de logs antiguos
- Colored console output
- Trade journaling completo

### 🔌 Interactive Brokers
- Integración completa con ib_async
- Gestión de órdenes (Market, Limit, Stop, Bracket)
- Streaming de datos en tiempo real
- Gestión de posiciones
- Soporte para paper y live trading

---

## 🧠 NEW: Autonomous Trading with Claude (v2.0)

**Inspired by Claude_Prophet - The Reddit experiment that achieved 7.6% returns vs market's 4.52% in one month!**

### What's New

Based on the successful Reddit experiment by user Quiet_Pudding8805, we've added:

#### Vector Database Trade Memory
- **SQLite-based memory system** stores every trade decision with market context
- **Vector embeddings** enable similarity search for historical setups
- **Success rate tracking** by symbol, strategy, and time period
- Query: "On Dec 5, similar RSI+volume led to +3.2% gain"

#### MCP Server with 6 Trading Tools
| Tool | Purpose |
|------|---------|
| `wait_and_check_time(seconds)` | Token efficiency - pause between checks |
| `get_market_snapshot(symbols)` | Compact market data with signals |
| `find_similar_historical_setups()` | Query memory for similar trades |
| `execute_trade()` | Trading with risk checks |
| `get_portfolio_status()` | Portfolio summary |
| `save_decision_to_memory()` | Record decisions (including SKIPs) |

#### Autonomous Trading Engine
- Runs continuously until market close or circuit breaker
- Uses Claude Opus 4.5 for decision making
- Memory feedback loop for learning from past trades
- Built-in risk management and circuit breakers

### Quick Start - Autonomous Mode

```bash
# Set your API key
export ANTHROPIC_API_KEY=your-key

# Run autonomous trading
python -m src.autonomous_trader
```

### Key Insights from Claude_Prophet

1. **Token Efficiency**: Use `wait()` tool to pause between market checks
2. **Memory Matters**: Vector DB helps find similar setups for better decisions
3. **Both Sides**: Always look for bullish AND bearish setups
4. **No Emotions**: Claude eliminates emotional trading mistakes
5. **Paper Trading Warning**: Real slippage will be worse than paper fills

### Performance Target

Based on Claude_Prophet results:
- **Monthly Return**: >5% (achieved 7.6%)
- **vs Market**: Beat by >2% (achieved +3.08%)
- **Max Drawdown**: <15% (achieved ~11%)

Reference: https://github.com/JakeNesler/Claude_Prophet

---

## 🏗️ Strategy Builder - Fluent API

**New in v2.1: Declarative strategy composition with a fluent builder pattern.**

### Quick Example

```python
from src.builder import StrategyBuilder, Indicator, SizingMethod

strategy = (
    StrategyBuilder("RSI Mean Reversion")
    .entry_long()
        .when(Indicator.RSI(14) < 30)
        .and_(Indicator.PRICE() > Indicator.SMA(200))
    .exit_long()
        .when(Indicator.RSI(14) > 70)
        .or_(Indicator.PRICE() < Indicator.SMA(50))
    .entry_short()
        .when(Indicator.RSI(14) > 70)
        .and_(Indicator.PRICE() < Indicator.SMA(200))
    .exit_short()
        .when(Indicator.RSI(14) < 30)
    .filter_time(start_hour=9, end_hour=16)
    .filter_volatility(min_atr_percent=0.5, max_atr_percent=3.0)
    .position_size(SizingMethod.RISK_PERCENT, risk_percent=0.02)
    .risk_manager(stop_loss=0.02, take_profit=0.04)
    .build()
)

# Run backtest
result = strategy.run(ohlcv_data, initial_capital=100000)
print(result.summary())
```

### Available Indicators

| Category | Indicators |
|----------|------------|
| **Price** | PRICE, OPEN, HIGH, LOW, CLOSE |
| **Volume** | VOLUME, VOLUME_MA |
| **Moving Averages** | SMA, EMA |
| **Oscillators** | RSI, STOCHASTIC_K, STOCHASTIC_D, WILLIAMS_R, CCI |
| **Trend** | MACD, MACD_SIGNAL, MACD_HISTOGRAM, ADX, MOMENTUM, ROC |
| **Volatility** | ATR, BOLLINGER_UPPER, BOLLINGER_MIDDLE, BOLLINGER_LOWER |
| **Other** | VWAP, CUSTOM (user-defined functions) |

### Comparison Operators

```python
# Standard comparisons
Indicator.RSI(14) > 70      # Greater than
Indicator.RSI(14) >= 70     # Greater than or equal
Indicator.RSI(14) < 30      # Less than
Indicator.RSI(14) <= 30     # Less than or equal
Indicator.RSI(14) == 50     # Equal
Indicator.RSI(14) != 50     # Not equal

# Crossover detection
Indicator.SMA(10).crosses_above(Indicator.SMA(20))
Indicator.MACD().crosses_below(Indicator.MACD_SIGNAL())
```

### Filters

```python
# Time filter - only trade during specific hours
.filter_time(start_hour=9, start_minute=30, end_hour=16)

# Volatility filter - require minimum ATR
.filter_volatility(min_atr_percent=0.5, max_atr_percent=3.0)

# Trend filter - only long in uptrend
.filter_trend(require_uptrend_for_long=True, trend_ma_period=50)
```

### Position Sizing

```python
from src.builder import SizingMethod

.position_size(SizingMethod.FIXED_AMOUNT, fixed_amount=10000)
.position_size(SizingMethod.FIXED_SHARES, fixed_shares=100)
.position_size(SizingMethod.RISK_PERCENT, risk_percent=0.02)
.position_size(SizingMethod.VOLATILITY_ADJUSTED)
.position_size(SizingMethod.EQUAL_WEIGHT)
```

### Performance Metrics

The `StrategyResult` includes:
- Total/Annual return, Sharpe ratio, Max drawdown
- Win rate, Profit factor, Total trades
- Average win/loss, Best/worst trade
- Equity curve for visualization

---

## 📁 Estructura del Proyecto

```
tradebot/
├── 🎯 CORE SYSTEM
│   ├── tradebot_consolidated.py    # Sistema principal consolidado
│   ├── optimizer_engine.py         # Motor de optimización básico
│   ├── multi_strategy_backtest.py  # Backtest multi-estrategia
│   └── run_optimization.py         # Script de optimización general
│
├── 🤖 AUTONOMOUS TRADING (NEW v2.0)
│   └── src/
│       ├── memory/                  # Vector-based trade memory
│       │   ├── memory_manager.py   # TradeMemoryManager
│       │   └── schema.sql          # Database schema
│       ├── mcp_server/             # MCP server with 6 tools
│       │   └── server.py           # TradingMCPServer
│       ├── builder/                 # Strategy Builder (NEW)
│       │   └── strategy_builder.py # Fluent API for strategies
│       └── autonomous_trader.py    # Autonomous trading engine
│
├── 📋 PROMPTS & CONFIG (NEW)
│   ├── prompts/
│   │   └── autonomous_trading.md   # Agent prompt template
│   └── config/
│       └── trading_config.yaml     # Autonomous trading params
│
├── 🧠 ADVANCED STRATEGIES
│   └── strategies/
│       ├── macd_triple.py          # MACD + RSI + Stochastic
│       ├── ichimoku.py             # Ichimoku Cloud completo
│       ├── adx_trend.py            # ADX Trend Following
│       └── supertrend.py           # SuperTrend con ATR
│
├── 🧬 OPTIMIZATION
│   └── optimization/
│       ├── genetic_improved.py     # GA con elitismo y niching
│       ├── bayesian.py             # Optimización Bayesiana
│       ├── multi_objective.py      # NSGA-II para Pareto fronts
│       └── optimizer_unified.py    # API unificada
│
├── 📊 METRICS
│   └── metrics/
│       └── advanced_metrics.py     # Calmar, Sortino, Omega, Kelly, VaR...
│
├── 🔌 INTERACTIVE BROKERS
│   └── ibkr/
│       ├── connector.py            # Conexión con IB
│       ├── orders.py               # Gestión de órdenes
│       ├── positions.py            # Gestión de posiciones
│       └── data_feed.py            # Datos en tiempo real
│
├── 📱 TELEGRAM
│   └── notifications/
│       └── telegram_bot.py         # Bot completo con comandos
│
├── 🚀 TRADING ENGINE
│   └── engine/
│       └── trading_engine.py       # Engine principal con todos los modos
│
├── 📝 LOGGING
│   └── utils/
│       ├── logger.py               # Sistema de logging profesional
│       └── config_loader.py        # Cargador de configuración
│
├── 🧪 TESTING
│   └── tests/
│       └── test_walk_forward.py    # Walk-forward validation
│
├── 📚 EXAMPLES
│   └── examples/
│       ├── example_1_simple_backtest.py
│       ├── example_2_optimization.py
│       └── example_3_live_trading.py
│
├── ⚙️ CONFIGURATION
│   ├── config.yaml                 # Configuración centralizada
│   └── requirements.txt            # Dependencias
│
└── 📊 DATA
    └── OHLC_data.csv              # Datos históricos
```

---

## 🚀 Inicio Rápido

### 1. Instalación

```bash
# Clonar repositorio
git clone https://github.com/Lacomax/tradebot.git
cd tradebot

# Instalar dependencias
pip install -r requirements.txt
```

### 2. Backtest Básico

```bash
python examples/example_1_simple_backtest.py
```

### 3. Optimización de Parámetros

```bash
# Método híbrido (recomendado)
python examples/example_2_optimization.py
```

### 4. Walk-Forward Validation

```python
from tests import WalkForwardAnalyzer, WalkForwardConfig

analyzer = WalkForwardAnalyzer(data)
results = analyzer.run_analysis(strategy, params, fitness)
```

### 5. Paper Trading

```bash
python examples/example_3_live_trading.py
```

---

## 📖 Documentación Completa

### Módulos Principales

| Módulo | Descripción | README |
|--------|-------------|---------|
| **Optimization** | Algoritmos avanzados de optimización | [optimization/README.md](optimization/README.md) |
| **Metrics** | Métricas profesionales de trading | [metrics/README.md](metrics/README.md) |
| **Logging** | Sistema de logging profesional | [utils/LOGGING_README.md](utils/LOGGING_README.md) |
| **Examples** | Ejemplos de uso paso a paso | [examples/README.md](examples/README.md) |

### Guías Adicionales

- **SYSTEM_ARCHITECTURE.md**: Arquitectura técnica completa
- **QUICK_START.md**: Guía de inicio rápido
- **GUIA_OPTIMIZACION.md**: Guía de optimización

---

## 🎯 Workflow Completo

### 1️⃣ Desarrollo de Estrategia

```python
# Crear nueva estrategia
from strategies import BaseStrategy

class MyStrategy(BaseStrategy):
    def calculate_indicators(self, df):
        # Añadir indicadores
        return df

    def generate_signals(self, df):
        # Generar señales
        return signals
```

### 2️⃣ Backtest

```python
from tradebot_consolidated import TradeBotConsolidated, TradingConfig

config = TradingConfig(csv_path="OHLC_data.csv", initial_capital=100000)
bot = TradeBotConsolidated(config)
results = bot.run_backtest(df)
```

### 3️⃣ Optimización

```python
from optimization import UnifiedOptimizer, UnifiedConfig

config = UnifiedConfig(method="hybrid", verbose=True)
optimizer = UnifiedOptimizer(param_space, fitness_func, config)
result = optimizer.optimize()
```

### 4️⃣ Walk-Forward Validation

```python
from tests import WalkForwardAnalyzer

analyzer = WalkForwardAnalyzer(data)
results = analyzer.run_analysis(strategy, params, fitness)
print(f"Consistency Score: {results['aggregate']['consistency_score']:.1f}/100")
```

### 5️⃣ Paper Trading

```python
from engine import TradingEngine, TradingConfig

config = TradingConfig(
    mode="paper",
    execution_mode="manual_approval",
    ib_port=7497
)
engine = TradingEngine(config)
engine.start()
```

### 6️⃣ Live Trading (⚠️ Después de testing extensivo)

```python
config = TradingConfig(
    mode="live",  # ⚠️ REAL MONEY!
    execution_mode="manual_approval",  # Requiere aprobación
    ib_port=7496,
    max_position_size=0.2,
    risk_per_trade=0.01
)
engine = TradingEngine(config)
engine.start()
```

---

## 📊 Resultados de Ejemplo

### Backtest con Estrategias Avanzadas
```
Capital Inicial:    €100,000
Capital Final:      €158,920
PnL Total:          €58,920
Return Total:       +58.92%
Sharpe Ratio:       1.85
Calmar Ratio:       1.65
Sortino Ratio:      2.10
Max Drawdown:       -8.2%
Win Rate:           58.5%
Total Trades:       147
```

### Optimización Híbrida
```
Método:             Hybrid (Random + Bayesian + Genetic)
Evaluaciones:       600
Mejor Fitness:      125.5
Duración:           35 minutos
Mejora vs Default:  +42%
```

### Walk-Forward Validation
```
Ventanas:           12
Ventanas Rentables: 10/12 (83.3%)
Return Promedio:    +5.2% por ventana
Consistency Score:  76.5/100 (Bueno)
Degradation:        -12% (Train → Test)
```

---

## ⚙️ Configuración

### config.yaml

```yaml
mode: "paper"  # backtest, paper, live, notify_only

capital:
  initial: 100000
  risk_per_trade: 0.015
  max_positions: 3

strategies:
  macd_triple:
    enabled: true
    weight: 0.25
    params:
      macd_fast: 12
      macd_slow: 26
      rsi_period: 14

  ichimoku:
    enabled: true
    weight: 0.25

interactive_brokers:
  host: "127.0.0.1"
  port: 7497  # 7497=paper, 7496=live
  account: "DU123456"

telegram:
  enabled: true
  token: "YOUR_BOT_TOKEN"
  chat_id: "YOUR_CHAT_ID"

risk_management:
  stop_loss_atr_multiplier: 2.0
  take_profit_atr_multiplier: 4.0
  max_drawdown_limit: 0.15

logging:
  level: "INFO"
  rotation: "100 MB"
  retention: "30 days"
```

---

## 🔧 Configuración de Interactive Brokers

### 1. Instalar TWS o IB Gateway

Descargar desde: https://www.interactivebrokers.com/

### 2. Habilitar API

1. Abrir TWS/Gateway
2. File → Global Configuration → API → Settings
3. Enable "Enable ActiveX and Socket Clients"
4. Socket Port:
   - **7497** para Paper Trading
   - **7496** para Live Trading

### 3. Probar Conexión

```python
from ibkr import IBKRConnector

connector = IBKRConnector(host="127.0.0.1", port=7497)
if connector.connect():
    print("✅ Conectado a Interactive Brokers")
    account = connector.get_account_summary()
    print(f"Capital: ${account.net_liquidation:,.2f}")
```

---

## 📱 Configuración de Telegram Bot

### 1. Crear Bot

1. Buscar @BotFather en Telegram
2. Enviar `/newbot`
3. Seguir instrucciones
4. Guardar el token

### 2. Obtener Chat ID

1. Enviar mensaje a tu bot
2. Visitar: `https://api.telegram.org/bot<TOKEN>/getUpdates`
3. Encontrar tu chat_id en la respuesta

### 3. Configurar en config.yaml

```yaml
telegram:
  enabled: true
  token: "1234567890:ABCdefGHIjklMNOpqrsTUVwxyz"
  chat_id: "000000000"
```

### 4. Comandos Disponibles

- `/status` - Estado del bot
- `/pnl` - P&L actual
- `/positions` - Posiciones abiertas
- `/trades` - Historial de trades
- `/start_trading` - Iniciar trading
- `/stop_trading` - Detener trading
- `/help` - Ayuda

---

## 📈 Métricas Avanzadas

### Calmar Ratio
```python
from metrics import CalmarRatio

calmar = CalmarRatio.calculate(returns, periods_per_year=252)
# > 2.0 = Excelente
# 1.0-2.0 = Bueno
# < 1.0 = Regular
```

### Kelly Criterion
```python
from metrics import KellyCriterion

kelly_full, kelly_half, kelly_quarter = KellyCriterion.calculate_from_trades(trades_df)
print(f"Usar {kelly_half*100:.1f}% del capital por trade")
```

### VaR y CVaR
```python
from metrics import ValueAtRisk, ConditionalVaR

var_95 = ValueAtRisk.calculate_historical(returns, 0.95)
cvar_95 = ConditionalVaR.calculate(returns, 0.95)
print(f"VaR (95%): {var_95*100:.2f}%")
print(f"CVaR (95%): {cvar_95*100:.2f}%")
```

### Calcular Todas las Métricas

```python
from metrics import MetricsCalculator

calculator = MetricsCalculator(periods_per_year=252, risk_free_rate=0.02)
results = calculator.calculate_all(returns, trades_df, initial_capital=100000)
calculator.print_report(results)
```

---

## 🧬 Optimización Avanzada

### Algoritmo Genético Mejorado

```python
from optimization import ImprovedGeneticOptimizer, GeneticConfig

config = GeneticConfig(
    population_size=100,
    generations=50,
    elitism_rate=0.15,      # Top 15% siempre sobrevive
    adaptive_mutation=True,  # Mutación adaptativa
    niching=True            # Mantener diversidad
)

optimizer = ImprovedGeneticOptimizer(param_space, fitness_func, config)
best_params, best_fitness = optimizer.optimize()
```

### Optimización Bayesiana

```python
from optimization import BayesianOptimizer, BayesianConfig

config = BayesianConfig(
    n_calls=100,
    n_initial_points=20,
    acq_func="EI"  # Expected Improvement
)

optimizer = BayesianOptimizer(param_space, fitness_func, config)
best_params, best_fitness = optimizer.optimize()
```

### Multi-Objetivo (Pareto Front)

```python
from optimization import MultiObjectiveOptimizer, MultiObjectiveConfig

# Definir múltiples objetivos
objectives = [
    lambda p: calculate_pnl(p),
    lambda p: calculate_sharpe(p),
    lambda p: -calculate_drawdown(p)  # Minimizar (negativo)
]

optimizer = MultiObjectiveOptimizer(
    param_space,
    objectives,
    ['PnL', 'Sharpe', 'Min Drawdown']
)

pareto_front = optimizer.optimize()
balanced = optimizer.get_balanced_solution()
```

### Modo Híbrido (Recomendado)

```python
from optimization import UnifiedOptimizer, UnifiedConfig

config = UnifiedConfig(
    method="hybrid",  # Random + Bayesian + Genetic
    verbose=True
)

optimizer = UnifiedOptimizer(param_space, fitness_func, config)
result = optimizer.optimize()
```

---

## 🧪 Testing y Validación

### Walk-Forward Analysis

```python
from tests import WalkForwardAnalyzer, WalkForwardConfig

config = WalkForwardConfig(
    train_period_days=180,  # 6 meses entrenamiento
    test_period_days=60,    # 2 meses prueba
    step_days=30            # Avanzar 1 mes
)

analyzer = WalkForwardAnalyzer(data, config)
results = analyzer.run_analysis(strategy, params, fitness)

# Ver resultados
print(f"Consistency Score: {results['aggregate']['consistency_score']:.1f}/100")
print(f"Profitable Windows: {results['aggregate']['profitable_windows']}/{results['aggregate']['num_windows']}")

# Guardar y visualizar
analyzer.save_results("walk_forward_results.json")
analyzer.plot_results(save_path="walk_forward_plots.png")
```

**Interpretation:**
- **Score > 80**: Excelente - Estrategia robusta y consistente
- **Score 60-80**: Buena - Confiable con inconsistencias menores
- **Score 40-60**: Regular - Algunas inconsistencias
- **Score < 40**: Pobre - No confiable, probablemente overfit

---

## 📝 Logging Profesional

### Uso Básico

```python
from utils.logger import TradingLogger

logger = TradingLogger(log_dir="logs", level="INFO")

# Log señales
logger.log_trade_signal(
    symbol="FDAX",
    signal_type="LONG",
    price=18500.0,
    confidence=0.75,
    strategy="MACD_Triple",
    reason="MACD bullish crossover + RSI oversold"
)

# Log órdenes
logger.log_order_placement(
    order_id="ORD_001",
    symbol="FDAX",
    side="BUY",
    quantity=1.0,
    order_type="MARKET",
    stop_loss=18400.0,
    take_profit=18650.0
)

# Log cierre de trade
logger.log_trade_closed(
    symbol="FDAX",
    side="LONG",
    entry_price=18502.5,
    exit_price=18645.0,
    quantity=1.0,
    pnl=142.5,
    pnl_percent=0.0077,
    duration="2h 15m"
)
```

### Archivos de Log Generados

| Archivo | Contenido | Rotación |
|---------|-----------|----------|
| `app_{date}.log` | Todos los logs | 100 MB |
| `trades_{date}.log` | Solo actividad de trading | 100 MB |
| `errors_{date}.log` | Solo errores | 100 MB, 90 días |
| `performance_{date}.log` | Métricas de rendimiento | 1 día |
| `optimization_{date}.log` | Resultados de optimización | 1 día |

---

## ⚠️ Advertencias y Mejores Prácticas

### ⚠️ IMPORTANTE

1. **Siempre comienza con backtest**
   - Prueba estrategia en datos históricos
   - Verifica rentabilidad en período largo

2. **Optimiza con cuidado**
   - No sobreajustar a datos históricos
   - Usa walk-forward validation
   - Prueba en datos out-of-sample

3. **Paper trading primero**
   - Prueba en paper trading por semanas
   - Verifica lógica de ejecución
   - Comprueba fills y slippage

4. **Empieza pequeño**
   - Comienza con capital mínimo
   - Incrementa gradualmente si rentable
   - Nunca arriesgues más de lo que puedes perder

5. **Monitoriza constantemente**
   - Revisa logs diariamente
   - Analiza rendimiento semanalmente
   - Ajusta si estrategia se degrada

6. **Risk Management**
   - Usa stop losses siempre
   - Limita tamaño de posiciones
   - Diversifica estrategias
   - Nunca uses apalancamiento completo

---

## 🤝 Contribuir

Las contribuciones son bienvenidas! Por favor:

1. Fork el proyecto
2. Crea tu feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit tus cambios (`git commit -m 'Add AmazingFeature'`)
4. Push al branch (`git push origin feature/AmazingFeature`)
5. Abre un Pull Request

---

## 📄 Licencia

Este proyecto está bajo la Licencia MIT. Ver `LICENSE` para más detalles.

---

## 🙏 Agradecimientos

- **Interactive Brokers** por su API profesional
- **ib_async** por la excelente librería Python
- **Loguru** por logging profesional
- **scikit-optimize** por optimización Bayesiana
- Comunidad de trading algorítmico

---

## 📞 Soporte

Para problemas o preguntas:
1. Revisa la documentación de cada módulo
2. Consulta los ejemplos
3. Revisa los logs para errores
4. Crea un issue en GitHub si el problema persiste

---

## ⚖️ DISCLAIMER

**AVISO LEGAL IMPORTANTE:**

- Trading involves risk. Past performance does not guarantee future results.
- This software is for educational and research purposes only.
- Only trade with money you can afford to lose.
- The authors are not responsible for any financial losses.
- Always test thoroughly before live trading.
- Understand all risks before using real money.

**No hay garantías de rentabilidad. Usa bajo tu propio riesgo.**

---

## 🗺️ Roadmap

### ✅ Completado (v2.0)
- [x] 10 estrategias profesionales
- [x] Optimización avanzada (Genetic, Bayesian, Multi-Objective)
- [x] Métricas profesionales (Calmar, Sortino, Kelly, VaR, etc.)
- [x] Sistema de logging profesional
- [x] Trading engine con múltiples modos
- [x] Bot de Telegram con comandos
- [x] Integración completa con Interactive Brokers
- [x] Walk-forward validation
- [x] Ejemplos y documentación completa

### ✅ Completado (v2.1) - Quantitative Trading Suite

**32+ New Quantitative Modules with 2963+ Tests:**

| Module | Description | Tests |
|--------|-------------|-------|
| **Data Loader** | Multi-source data loading with caching and validation | 49 |
| **Machine Learning** | LSTM, Random Forest, Gradient Boosting, Ensemble models | 71 |
| **Strategy Optimizer** | Grid/random/genetic search, walk-forward optimization | 77 |
| **Backtester Engine** | Event-driven backtesting with slippage/commission models | 59 |
| **Reporting Engine** | Multi-format reports (JSON/HTML/Markdown/CSV) | 52 |
| **Alpha Model** | Signal combination with decay and correlation analysis | 55 |
| **Event Calendar** | Economic events, market schedules, blackout periods | 52 |
| **REST API** | HTTP endpoints for remote control with auth and rate limiting | 85 |
| **Smart Order Router** | TWAP/VWAP/POV/Iceberg algorithms | 52 |
| **Risk Dashboard** | Real-time risk monitoring and alerts | 47 |
| **Portfolio Rebalancer** | Threshold/tax-aware rebalancing | 53 |
| **Pair Trader** | Cointegration testing, spread trading | 56 |
| **Market Scanner** | Momentum/breakout/mean-reversion detection | 53 |
| **Trade Journal** | Comprehensive trade logging and analysis | 66 |
| **Signal Generator** | Technical indicator-based signals | 61 |
| **Market Regime Detector** | Trend/mean-reversion/volatility detection | 69 |
| **Multi-Strategy Allocator** | Dynamic capital allocation across strategies | 102 |
| **Monte Carlo Simulator** | Portfolio risk and drawdown simulation | 48 |
| **Drawdown Manager** | Real-time drawdown monitoring and circuit breakers | 45 |
| **Liquidity Analyzer** | Volume/spread/market impact analysis | 58 |
| **Order Manager** | Order lifecycle and fill tracking | 47 |
| **Position Sizer** | Kelly/fixed/volatility-based sizing | 52 |
| **Volatility Estimator** | GARCH, Parkinson, Yang-Zhang estimators | 67 |
| **Strategy Builder** | Fluent API for composing trading strategies | 148 |
| **Execution Analytics** | Advanced TCA, slippage, market impact, quality scoring | 67 |
| **Backtesting Visualization** | Equity curves, drawdowns, heatmaps, dashboards, HTML reports | 88 |
| **News Intelligence** | Multi-source aggregation, AI analysis, market themes, catalysts | 62 |
| **Time Series Forecasting** | SMA/EMA, Holt-Winters, regression, ensemble, auto-selection | 67 |
| **Portfolio Stress Testing** | Historical/hypothetical scenarios, reverse stress test, VaR | 60 |
| **Cryptocurrency/DeFi** | CEX/DEX trading, wallet tracking, DeFi protocols, on-chain analytics | 88 |
| **Correlation Analysis** | Cross-asset correlation, rolling correlation, diversification scoring | 65 |
| **Seasonality Analysis** | Day-of-week, month-of-year, holiday effects, turn-of-month patterns | 42 |
| **Factor Model** | Fama-French 3/5-factor, risk attribution, portfolio optimization | 65 |
| **Order Flow Analysis** | Volume profile, delta analysis, order book imbalance, footprint charts | 81 |
| **Portfolio Construction** | Mean-variance, risk parity, Black-Litterman, HRP, max diversification | 57 |
| **Trade Execution Analysis** | Slippage, market impact, VWAP/TWAP, implementation shortfall, TCA | 62 |

### 🔮 Futuro (v3.0)
- [x] Machine Learning integration (LSTM, Random Forest)
- [x] Sentiment analysis con news/social media
- [ ] Portfolio optimization multi-activos
- [ ] Web dashboard para monitorización
- [ ] Backtesting con datos tick-by-tick
- [ ] Integración con más brokers
- [x] API REST para control remoto
- [ ] Mobile app para notificaciones

---

**v2.1.0** - Quantitative Trading Suite with 36+ professional modules and 3364+ tests

**v2.0.0** - Sistema profesional completo con optimización avanzada, métricas de élite, y trading automático

**Construido con ❤️ para traders algorítmicos**

