# 🤖 TradeBotConsolidated v2.0

Sistema de trading automatizado optimizado para DAX Futures (FDAX) con arquitectura limpia y modular.

## 📁 Estructura del Proyecto

```
tradebot/
├── 🎯 CORE SYSTEM
│   ├── tradebot_consolidated.py    # Sistema principal (TODO integrado)
│   ├── optimizer_engine.py         # Motor de optimización híbrido
│   ├── run_optimization.py         # Optimización general (todas estrategias)
│   └── optimize_fdax_trend.py      # Optimización tendencias únicamente
│
├── 🔧 UTILIDADES
│   ├── getOHLC.py                  # Obtener datos OHLC
│   ├── ibkr_connector.py           # Conexión Interactive Brokers
│   └── tvdatafeedOHLC.py           # Datos TradingView
│
└── 📊 DATOS
    └── OHLC_data.csv               # Datos históricos DAX 1min
```

## 🚀 Uso Rápido

### 1. Optimización General (Todas las Estrategias)
```bash
# Ultra rápido (3 min, 15 backtests)
python run_optimization.py --ultra

# Rápido (10 min, 40 backtests)
python run_optimization.py --quick

# Standard (20 min, 150+ backtests)
python run_optimization.py

# Exhaustivo (60 min, 400+ backtests)
python run_optimization.py --thorough
```

### 2. Optimización Solo Tendencias (Momentum + SMA)
```bash
# Ultra rápido (3 min)
python optimize_fdax_trend.py ultra

# Rápido (10 min)
python optimize_fdax_trend.py quick

# Standard (20 min)
python optimize_fdax_trend.py standard
```

### 3. Backtesting con Parámetros Óptimos
```bash
python tradebot_consolidated.py --mode backtest
```

### 4. Predicción en Tiempo Real
```bash
python tradebot_consolidated.py --mode predict
```

## 📊 Estrategias Incluidas

### Estrategias de Tendencia
- ✅ **Momentum Breakout** - Captura rupturas con momento
- ✅ **SMA Crossover** - Cruces de medias móviles

### Estrategias de Mean Reversion
- ✅ **Bollinger Bands** - Reversión en bandas
- ✅ **Mean Reversion** - Reversión a la media
- ✅ **VWAP** - Reversión en VWAP

### Sistema Ensemble
- ✅ **Ensemble Voting** - Combina todas las estrategias con pesos

## 📈 Resultados Preliminares

**Optimización Tendencias (quick mode):**
- PnL: -€447 (cerca de breakeven)
- Win Rate: 40.2%
- Trades: 102
- **Conclusión:** Mercado favorece mean-reversion vs tendencias

## 🔧 Instalación

```bash
pip install -r requirements.txt
```

## 📚 Documentación Adicional

- `QUICK_START.md` - Guía de inicio rápido
- `GUIA_OPTIMIZACION.md` - Guía completa de optimización

## 🎯 Próximos Pasos

1. Ejecutar optimización exhaustiva: `python run_optimization.py --thorough`
2. Comparar tendencias vs mean-reversion
3. Optimizar estrategias híbridas con pesos dinámicos
4. Backtesting con datos más recientes
5. Paper trading antes de live

## 📊 Arquitectura

Todo el código está consolidado en `tradebot_consolidated.py`:
- DataLoader
- StrategyManager (6 estrategias)
- BacktestEngine
- SignalGenerator
- RiskManager

El sistema es **modular**, **mantenible** y **escalable**.

---

**v2.0** - Arquitectura limpia consolidada (7 scripts core, -71% código obsoleto)
