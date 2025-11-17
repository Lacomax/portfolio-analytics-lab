# 🚀 INTRADAY TRADEBOT - ARQUITECTURA DEL SISTEMA

## 📋 Resumen Ejecutivo

Sistema de trading automatizado de última generación que combina:
- **Múltiples estrategias** (clásicas + avanzadas)
- **Optimización con IA** (Algoritmos Genéticos, Random Search, Bayesian)
- **Conexión real con Interactive Brokers**
- **Notificaciones Telegram en tiempo real**
- **Backtesting robusto** con walk-forward validation

---

## 🏗️ Componentes Principales

### 1. **Motor de Estrategias** (`strategies/`)

#### Estrategias Clásicas (Ya implementadas):
- ✅ **Bollinger Bands** - Reversión en bandas extremas
- ✅ **Mean Reversion** - RSI + desviación de SMA
- ✅ **Momentum** - Breakout con volumen
- ✅ **VWAP** - Reversión a precio promedio ponderado
- ✅ **SMA Crossover** - Cruce de medias móviles (15/60)
- ✅ **SMI** - Stochastic Momentum Index con pullback

#### Estrategias Avanzadas (A implementar):
- 🔄 **MACD Triple** - MACD + RSI + Stochastic combinado
- 🔄 **Ichimoku Cloud** - Sistema completo Ichimoku
- 🔄 **ADX Trend** - ADX + DI para identificar tendencias fuertes
- 🔄 **SuperTrend** - Seguimiento de tendencia con ATR
- 🔄 **EMA Rainbow** - Múltiples EMAs (8, 13, 21, 34, 55, 89)
- 🔄 **Price Action** - Patrones de velas japonesas
- 🔄 **Volume Profile** - Análisis de volumen por precio
- 🔄 **Market Microstructure** - Order flow y tape reading simulado

### 2. **Motor de Optimización** (`optimizer_engine.py`)

#### Métodos Implementados:
- ✅ **Grid Search** - Exploración exhaustiva del espacio
- ✅ **Random Search** - Muestreo aleatorio eficiente
- ✅ **Genetic Algorithm** - Evolución de parámetros
- ✅ **Hybrid Mode** - Combinación de todos los métodos
- ✅ **Estrategia Invertida** - Prueba automática de inversión de señales

#### Mejoras Pendientes:
- 🔄 **Elitismo** - Preservar mejores individuos entre generaciones
- 🔄 **Niching** - Mantener diversidad genética
- 🔄 **Adaptive Mutation** - Tasa de mutación variable
- 🔄 **Multi-Objective Optimization** - Optimizar PnL + Sharpe + Drawdown simultáneamente
- 🔄 **Bayesian Optimization** - Usando gaussian processes
- 🔄 **Particle Swarm Optimization** - PSO como alternativa a GA

### 3. **Conexión Interactive Brokers** (`ibkr_connector.py`)

#### Estado Actual:
- ✅ Interfaz definida (IBKRConnector, IBKROrder, IBKRPosition)
- ❌ Implementación pendiente (usa ib_insync archivado)

#### Plan de Implementación:
- 🔄 Migrar a **ib_async** (sucesor oficial de ib_insync)
- 🔄 Implementar conexión TWS/Gateway
- 🔄 Gestión de órdenes (Market, Limit, Stop, Bracket)
- 🔄 Streaming de datos en tiempo real
- 🔄 Gestión de posiciones y cuenta
- 🔄 Reconexión automática en caso de desconexión
- 🔄 Paper trading vs Live trading (configurable)

#### Librerías Necesarias:
```bash
pip install ib_async  # Sucesor de ib_insync
pip install asyncio   # Para operaciones asíncronas
```

### 4. **Sistema de Notificaciones** (`telegram_notifier.py`)

#### Características:
- 🔄 **Notificaciones de Señales** - Avisos cuando se detecta entrada/salida
- 🔄 **Alertas de Trades** - Confirmaciones de órdenes ejecutadas
- 🔄 **Reportes Diarios** - Resumen de PnL, trades, rendimiento
- 🔄 **Comandos Interactivos**:
  - `/status` - Estado del bot
  - `/pnl` - PnL actual
  - `/positions` - Posiciones abiertas
  - `/stop` - Detener trading
  - `/start` - Iniciar trading
  - `/config` - Ver/cambiar configuración

#### Librería:
```bash
pip install python-telegram-bot[async]
```

### 5. **Sistema de Configuración** (`config.yaml`)

```yaml
# ============================================================================
# CONFIGURACIÓN GENERAL
# ============================================================================
mode: "backtest"  # backtest | paper | live | notify_only

capital:
  initial: 100000
  risk_per_trade: 0.015  # 1.5%
  max_positions: 3

# ============================================================================
# ESTRATEGIAS
# ============================================================================
strategies:
  bollinger_bands:
    enabled: true
    weight: 0.15
    params:
      period: 20
      std_dev: 2.0

  mean_reversion:
    enabled: true
    weight: 0.15

  momentum:
    enabled: true
    weight: 0.15

  vwap:
    enabled: true
    weight: 0.15

  sma_crossover:
    enabled: true
    weight: 0.20
    params:
      fast: 15
      slow: 60

  smi:
    enabled: true
    weight: 0.10

  macd_triple:
    enabled: true
    weight: 0.10

# ============================================================================
# OPTIMIZACIÓN
# ============================================================================
optimization:
  method: "hybrid"  # grid | random | genetic | hybrid
  population_size: 50
  generations: 20
  test_inversion: true

# ============================================================================
# INTERACTIVE BROKERS
# ============================================================================
ibkr:
  enabled: false
  host: "127.0.0.1"
  port: 7497  # 7497 = paper, 7496 = live
  client_id: 1
  paper_trading: true
  auto_reconnect: true

# ============================================================================
# TELEGRAM
# ============================================================================
telegram:
  enabled: false
  bot_token: "YOUR_BOT_TOKEN"
  chat_id: "YOUR_CHAT_ID"
  notifications:
    signals: true
    trades: true
    daily_report: true
    errors: true

# ============================================================================
# TRADING MODE
# ============================================================================
trading:
  auto_execute: false  # true = trading automático, false = solo avisos
  confirmation_required: true  # Requiere confirmación antes de ejecutar

# ============================================================================
# RISK MANAGEMENT
# ============================================================================
risk:
  stop_loss_atr_multiplier: 2.0
  take_profit_atr_multiplier: 3.0
  max_drawdown_percent: 10.0  # Parar si drawdown > 10%
  daily_loss_limit: 5000  # EUR

# ============================================================================
# BACKTESTING
# ============================================================================
backtest:
  commission: 2.0  # EUR
  slippage: 0.0001  # 0.01%
  spread_points: 1.0
  walk_forward:
    enabled: true
    train_ratio: 0.7

# ============================================================================
# LOGGING
# ============================================================================
logging:
  level: "INFO"  # DEBUG | INFO | WARNING | ERROR
  file: "logs/tradebot.log"
  console: true
```

### 6. **Métricas Avanzadas** (`metrics.py`)

#### Implementadas:
- ✅ Total Return
- ✅ Sharpe Ratio
- ✅ Max Drawdown
- ✅ Win Rate
- ✅ Profit Factor
- ✅ Average Win/Loss

#### A Implementar:
- 🔄 **Calmar Ratio** - Return / Max Drawdown
- 🔄 **Sortino Ratio** - Return / Downside Deviation
- 🔄 **Omega Ratio** - Probability-weighted ratio of gains vs losses
- 🔄 **Information Ratio** - Excess return / Tracking error
- 🔄 **Max Consecutive Wins/Losses**
- 🔄 **Recovery Factor** - Net Profit / Max Drawdown
- 🔄 **Payoff Ratio** - Avg Win / Abs(Avg Loss)
- 🔄 **Kelly Criterion** - Optimal position sizing
- 🔄 **Value at Risk (VaR)** - Maximum loss at X% confidence
- 🔄 **Conditional VaR (CVaR)** - Expected loss beyond VaR

### 7. **Backtesting Engine** (`backtest_engine.py`)

#### Características:
- ✅ Simulación realista con slippage y comisiones
- ✅ Stop Loss y Take Profit dinámicos (basados en ATR)
- ✅ Gestión de posiciones (una a la vez)
- ✅ Equity curve tracking
- ✅ Trade logging detallado

#### Mejoras:
- 🔄 **Position Sizing Avanzado** - Kelly Criterion, Martingale, Anti-Martingale
- 🔄 **Simulación de Liquidez** - Modelar slippage basado en volumen
- 🔄 **Monte Carlo Simulation** - Análisis de robustez con bootstrap
- 🔄 **Out-of-Sample Testing** - Validación en datos no vistos

---

## 🔄 Flujo de Trabajo

### Modo BACKTEST:
```
1. Cargar datos históricos
2. Calcular indicadores técnicos
3. Generar señales de todas las estrategias
4. Combinar señales (ensemble)
5. Ejecutar backtest con gestión de riesgo
6. Calcular métricas de rendimiento
7. Generar visualizaciones y reportes
```

### Modo OPTIMIZATION:
```
1. Definir espacio de parámetros
2. Ejecutar optimización (Grid/Random/Genetic/Hybrid)
3. Evaluar cada combinación con backtest
4. Guardar mejores y peores resultados
5. Probar inversión de peor resultado
6. Validar con walk-forward analysis
7. Guardar parámetros óptimos
```

### Modo LIVE/PAPER (con IB):
```
1. Conectar con Interactive Brokers
2. Subscribirse a datos en tiempo real
3. Calcular indicadores continuamente
4. Generar señales de trading
5. Si auto_execute = true:
   - Ejecutar órdenes automáticamente
6. Si auto_execute = false:
   - Enviar notificación por Telegram
   - Esperar confirmación del usuario
7. Gestionar posiciones abiertas (SL/TP)
8. Enviar reportes periódicos
```

### Modo NOTIFY_ONLY:
```
1. Analizar mercado continuamente
2. Generar señales
3. Enviar notificaciones por Telegram
4. NO ejecutar ninguna orden
5. Usuario opera manualmente
```

---

## 📊 Arquitectura de Archivos

```
tradebot/
├── config.yaml                    # Configuración centralizada
├── requirements.txt               # Dependencias
├── README.md                      # Documentación
├── SYSTEM_ARCHITECTURE.md         # Este archivo
│
├── main.py                        # Punto de entrada principal
├── tradebot_consolidated.py       # Sistema principal (ya existe)
├── optimizer_engine.py            # Motor de optimización (ya existe)
│
├── strategies/                    # Estrategias de trading
│   ├── __init__.py
│   ├── base.py                    # BaseStrategy (ya existe)
│   ├── bollinger.py               # BollingerBandsStrategy
│   ├── mean_reversion.py          # MeanReversionStrategy
│   ├── momentum.py                # MomentumStrategy
│   ├── vwap.py                    # VWAPStrategy
│   ├── sma_crossover.py           # SMA_CrossoverStrategy
│   ├── smi.py                     # SMI Strategy
│   ├── macd_triple.py             # MACD + RSI + Stochastic (NUEVO)
│   ├── ichimoku.py                # Ichimoku Cloud (NUEVO)
│   ├── adx_trend.py               # ADX Trend (NUEVO)
│   ├── supertrend.py              # SuperTrend (NUEVO)
│   └── ensemble.py                # Combinación de estrategias
│
├── ibkr/                          # Integración Interactive Brokers
│   ├── __init__.py
│   ├── connector.py               # IBKRConnector (ib_async)
│   ├── orders.py                  # Gestión de órdenes
│   ├── positions.py               # Gestión de posiciones
│   └── data_feed.py               # Streaming de datos
│
├── notifications/                 # Sistema de notificaciones
│   ├── __init__.py
│   ├── telegram_bot.py            # Bot de Telegram (NUEVO)
│   └── templates.py               # Plantillas de mensajes
│
├── optimization/                  # Optimización avanzada
│   ├── __init__.py
│   ├── genetic.py                 # Algoritmo Genético mejorado
│   ├── random_search.py           # Random Search
│   ├── bayesian.py                # Bayesian Optimization (NUEVO)
│   └── multi_objective.py         # Multi-objective optimization (NUEVO)
│
├── metrics/                       # Métricas de rendimiento
│   ├── __init__.py
│   ├── basic.py                   # Sharpe, Return, Drawdown
│   └── advanced.py                # Calmar, Sortino, Omega (NUEVO)
│
├── utils/                         # Utilidades
│   ├── __init__.py
│   ├── config_loader.py           # Cargar config.yaml (NUEVO)
│   ├── data_loader.py             # Cargar datos
│   ├── indicators.py              # Indicadores técnicos
│   └── logger.py                  # Sistema de logging (NUEVO)
│
├── backtest/                      # Motor de backtesting
│   ├── __init__.py
│   ├── engine.py                  # BacktestEngine
│   ├── position_sizing.py         # Kelly, Martingale, etc. (NUEVO)
│   └── monte_carlo.py             # Monte Carlo simulation (NUEVO)
│
├── visualization/                 # Visualización
│   ├── __init__.py
│   ├── dashboard.py               # Dashboard de rendimiento
│   └── charts.py                  # Gráficos técnicos
│
├── data/                          # Datos
│   ├── OHLC_data.csv              # Datos históricos
│   └── cache/                     # Cache de datos
│
├── results/                       # Resultados
│   ├── backtests/                 # Resultados de backtests
│   ├── optimizations/             # Resultados de optimizaciones
│   └── reports/                   # Reportes generados
│
└── logs/                          # Logs
    ├── tradebot.log               # Log principal
    ├── trades.log                 # Log de trades
    └── errors.log                 # Log de errores
```

---

## 🚀 Hoja de Ruta de Implementación

### Fase 1: Mejoras Core (PRIORIDAD ALTA) ✅
- [x] Investigar proyectos GitHub
- [ ] Crear config.yaml
- [ ] Implementar config_loader.py
- [ ] Añadir estrategias avanzadas (MACD Triple, Ichimoku, ADX)
- [ ] Mejorar Genetic Algorithm (elitismo, diversidad)
- [ ] Añadir métricas avanzadas (Calmar, Sortino, Omega)

### Fase 2: Integración IB (PRIORIDAD ALTA) 🔄
- [ ] Migrar a ib_async
- [ ] Implementar conexión TWS/Gateway
- [ ] Gestión de órdenes real
- [ ] Streaming de datos en tiempo real
- [ ] Paper trading mode

### Fase 3: Notificaciones Telegram (PRIORIDAD MEDIA) 🔄
- [ ] Implementar bot de Telegram
- [ ] Notificaciones de señales
- [ ] Comandos interactivos
- [ ] Reportes diarios

### Fase 4: Trading Automático (PRIORIDAD MEDIA) 🔄
- [ ] Modo auto_execute
- [ ] Modo notify_only
- [ ] Sistema de confirmación
- [ ] Gestión de riesgo en tiempo real

### Fase 5: Testing y Validación (PRIORIDAD ALTA) 🔄
- [ ] Walk-forward analysis completo
- [ ] Monte Carlo simulation
- [ ] Out-of-sample testing
- [ ] Stress testing

### Fase 6: Documentación (PRIORIDAD BAJA) 📝
- [ ] README completo
- [ ] Guía de instalación
- [ ] Tutoriales
- [ ] API documentation

---

## 🔧 Instalación de Dependencias

```bash
# Crear entorno virtual
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows

# Instalar dependencias
pip install -r requirements.txt
```

### requirements.txt:
```
# Data & Analysis
pandas>=2.0.0
numpy>=1.24.0
scipy>=1.10.0
matplotlib>=3.7.0
seaborn>=0.12.0

# Trading & Backtesting
ib_async>=1.0.0          # Interactive Brokers (sucesor de ib_insync)
backtrader>=1.9.78       # Opcional: framework alternativo

# Optimization
scikit-learn>=1.3.0      # Machine Learning
scikit-optimize>=0.9.0   # Bayesian Optimization

# Notifications
python-telegram-bot[async]>=20.0

# Configuration
PyYAML>=6.0
python-dotenv>=1.0.0

# Utilities
tqdm>=4.65.0             # Progress bars
loguru>=0.7.0            # Logging mejorado
click>=8.1.0             # CLI interface

# Data providers (opcional)
tvDatafeed>=2.1.0        # TradingView data
yfinance>=0.2.0          # Yahoo Finance data
```

---

## 📈 Estrategias de Trading Implementadas

### 1. Bollinger Bands
**Lógica:** Reversión en zonas extremas (<10% o >90%)
- LONG: Precio toca banda inferior
- SHORT: Precio toca banda superior

### 2. Mean Reversion (RSI)
**Lógica:** RSI oversold/overbought + desviación de SMA
- LONG: RSI < 40 AND precio < SMA - 0.3%
- SHORT: RSI > 60 AND precio > SMA + 0.3%

### 3. Momentum Breakout
**Lógica:** Momentum fuerte + volumen alto + MACD
- LONG: Momentum > 0.2% AND volumen > 1.2x promedio AND MACD > 0
- SHORT: Similar pero inverso

### 4. VWAP Reversion
**Lógica:** Desviación extrema de VWAP
- LONG: Precio < VWAP - 1.5%
- SHORT: Precio > VWAP + 1.5%

### 5. SMA Crossover
**Lógica:** Cruce de medias móviles
- LONG: SMA rápida cruza hacia arriba SMA lenta
- SHORT: SMA rápida cruza hacia abajo SMA lenta

### 6. SMI (Stochastic Momentum Index)
**Lógica:** SMI overbought/oversold + pullback
- LONG: SMI cruza -57 hacia abajo, luego precio baja X puntos
- SHORT: SMI cruza +57 hacia arriba, luego precio sube X puntos

### 7. MACD Triple (NUEVO)
**Lógica:** Combinación de MACD + RSI + Stochastic
- LONG: MACD cruce alcista AND RSI < 45 AND Stochastic < 30
- SHORT: Similar pero inverso

### 8. Ichimoku Cloud (NUEVO)
**Lógica:** Sistema completo Ichimoku
- LONG: Precio > Kumo AND Tenkan > Kijun AND Chikou > precio
- SHORT: Similar pero inverso

### 9. ADX Trend (NUEVO)
**Lógica:** ADX para identificar tendencias fuertes
- LONG: ADX > 25 AND +DI > -DI
- SHORT: ADX > 25 AND -DI > +DI

### 10. SuperTrend (NUEVO)
**Lógica:** Seguimiento de tendencia con ATR
- LONG: Precio > SuperTrend
- SHORT: Precio < SuperTrend

---

## 🎯 Objetivos de Rendimiento

### Benchmarks Mínimos:
- **Sharpe Ratio:** > 1.5
- **Win Rate:** > 50%
- **Profit Factor:** > 1.5
- **Max Drawdown:** < 15%
- **Calmar Ratio:** > 1.0

### Benchmarks Ideales:
- **Sharpe Ratio:** > 2.0
- **Win Rate:** > 55%
- **Profit Factor:** > 2.0
- **Max Drawdown:** < 10%
- **Calmar Ratio:** > 2.0

---

## ⚠️ Gestión de Riesgos

### Límites:
- Riesgo máximo por trade: 1.5% del capital
- Máximo 3 posiciones simultáneas
- Pérdida máxima diaria: €5,000
- Max drawdown permitido: 10% → PARAR TRADING

### Position Sizing:
- Basado en ATR (2x ATR stop loss)
- Kelly Criterion opcional
- Anti-martingale (reducir size después de pérdidas)

---

## 📞 Soporte y Contacto

Para dudas o sugerencias, consultar el README principal.

---

**Versión:** 2.0
**Última actualización:** 2025-01-17
**Estado:** En desarrollo activo 🚧
