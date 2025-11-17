# 🔬 Investigación de Estrategias DAX - 2024/2025

## 📊 Resumen de Investigación

Basado en research de las mejores fuentes de trading algorítmico de 2024-2025.

---

## 🎯 Hallazgos Clave para DAX Futures (FDAX)

### ✅ Lo Que Funciona MEJOR en DAX

1. **Estrategias de Momentum y Gap**
   - Funcionan MUCHO MEJOR en DAX que en S&P 500
   - DAX tiene movimientos más explosivos

2. **Estrategias de Reversión a la Media**
   - Resultados 2024: +€35,000 con estrategia multiday reversal
   - DAX tiende a revertir a la media más que otros índices
   - Bollinger Bands especialmente efectivos

3. **Stop Loss Óptimo**
   - Mínimo: 50 puntos (€1,250)
   - Recomendado: 100 puntos (€2,500)
   - DAX requiere stops más amplios que otros mercados

4. **Mejor Horario de Trading**
   - Evitar primeras 1-2 horas (alta volatilidad)
   - Mejor: 10:00 - 16:00 CET
   - Pre-trading: 07:00-08:00 (menor liquidez)

---

## 🔧 Parámetros Óptimos por Indicador (Research 2024)

### RSI (Relative Strength Index)

#### Para Intraday (5-15 min):
```python
# Ultra-corto plazo (Linda Raschke style)
rsi_period = 2
buy_signal = rsi < 15
sell_signal = rsi > 85

# Corto plazo estándar
rsi_period = 14
oversold = 30  # Era 25-35
overbought = 70  # Era 65-75
```

**Hallazgo 2024:** RSI de 2 períodos detecta reversiones más rápido en intraday.

#### Para Swing/Position (1h-4h):
```python
rsi_period = 14
oversold = 25
overbought = 75
```

### MACD (Moving Average Convergence Divergence)

#### Configuración Estándar (menos efectiva intraday):
```python
macd_fast = 12
macd_slow = 26
macd_signal = 9
```

#### **Configuración Linda Raschke (MEJOR para intraday DAX):**
```python
macd_fast = 3    # Más sensible
macd_slow = 10   # Detecta cambios rápido
macd_signal = 16 # Reduce falsas señales
# IMPORTANTE: Usar SMA en lugar de EMA
```

**Hallazgo 2024:** Configuración 3-10-16 supera a 12-26-9 en intraday.

#### Day Trading Agresivo:
```python
macd_fast = 5
macd_slow = 35
macd_signal = 5
```

### Bollinger Bands

#### Configuración Óptima (validada en research):
```python
bb_period = 20  # SMA de 20 períodos
bb_std = 2.0    # 2 desviaciones estándar
# En mercados muy volátiles: 2.5 std
# En mercados tranquilos: 1.5 std
```

**Señales:**
- Compra: Precio toca banda inferior Y RSI < 30
- Venta: Precio toca banda superior Y RSI > 70
- Breakout: Precio cierra fuera de banda CON volumen alto

### Stochastic Oscillator

#### Para DAX intraday:
```python
stoch_period = 14
stoch_smooth_k = 3
stoch_smooth_d = 3
oversold = 20   # Más conservador que 30
overbought = 80 # Más conservador que 70
```

### EMA (Exponential Moving Average)

#### Filtro de Tendencia:
```python
# Rápida
ema_fast = 12  # 0 20 para intraday

# Lenta
ema_slow = 50  # o 200 para tendencia mayor

# Solo operar cuando precio > EMA para LONGs
# Solo operar cuando precio < EMA para SHORTs
```

---

## 🏆 Mejores Combinaciones de Indicadores (2024 Study)

### 1. **RSI + MACD (Reduce 65% señales falsas)**
```python
# LONG Signal
macd_bullish = (macd > signal) AND macd_cross_up
rsi_ok = rsi < 55  # No sobrecomprado
entry = macd_bullish AND rsi_ok

# SHORT Signal
macd_bearish = (macd < signal) AND macd_cross_down
rsi_ok = rsi > 45  # No sobrevendido
entry = macd_bearish AND rsi_ok
```

### 2. **RSI + Bollinger Bands (Más Confiable según estudio 2025)**
```python
# LONG Signal
price_at_lower_band = close < bb_lower * 1.005  # Dentro del 0.5%
rsi_oversold = rsi < 30
volume_confirm = volume > avg_volume * 1.2
entry = price_at_lower_band AND rsi_oversold AND volume_confirm

# SHORT Signal
price_at_upper_band = close > bb_upper * 0.995
rsi_overbought = rsi > 70
volume_confirm = volume > avg_volume * 1.2
entry = price_at_upper_band AND rsi_overbought AND volume_confirm
```

### 3. **MACD Triple (MACD + RSI + Stochastic)**
```python
# LONG - Convergencia de 3 indicadores
macd_bullish = macd_cross_up
rsi_not_overbought = rsi < 55
stoch_oversold = stoch_k < 40
ema_trend_ok = close > ema_50
entry = macd_bullish AND rsi_not_overbought AND stoch_oversold AND ema_trend_ok

# Requiere 3 de 4 condiciones (más flexible)
conditions = [macd_bullish, rsi_not_overbought, stoch_oversold, ema_trend_ok]
entry = sum(conditions) >= 3
```

---

## 💡 Estrategias Específicas para DAX

### Estrategia 1: RSI Mean Reversion (Probada en DAX)

**Configuración:**
```python
timeframe = "5min"
rsi_period = 14
rsi_oversold = 25
rsi_overbought = 75
risk_reward = 3.0  # 1:3
max_trades_per_day = 1  # Solo 1 trade de alta probabilidad
```

**Lógica:**
```python
# LONG
if rsi drops below 25 and later closes above 25:
    entry = LONG
    stop_loss = 100 points
    take_profit = 300 points

# SHORT
if rsi rises above 75 and later closes below 75:
    entry = SHORT
    stop_loss = 100 points
    take_profit = 300 points
```

**Resultados esperados:** 1 trade/día, alta tasa de acierto

### Estrategia 2: Bollinger Bands Reversal (€35k+ en 2024)

**Configuración:**
```python
timeframe = "15min" o "1h"
bb_period = 20
bb_std = 2.0
rsi_period = 14
volume_multiplier = 1.5
```

**Lógica:**
```python
# LONG
price_touches_lower = close <= bb_lower * 1.01
rsi_confirms = rsi < 30
volume_spike = volume > avg_volume * 1.5
entry = price_touches_lower AND rsi_confirms AND volume_spike

# EXIT
exit_1 = close >= bb_middle  # Primera salida
exit_2 = close >= bb_upper   # Salida completa
```

### Estrategia 3: Gap Trading (DAX > S&P)

**Configuración:**
```python
min_gap_size = 50 points  # €1,250
max_gap_size = 200 points # €5,000
timeframe = "daily open"
```

**Lógica:**
```python
gap = open - previous_close

# Gap Up
if gap > 50 points:
    if first_5min_bar closes below open:
        entry = SHORT  # Fade the gap
        target = previous_close
        stop = high + 30 points

# Gap Down
if gap < -50 points:
    if first_5min_bar closes above open:
        entry = LONG  # Fade the gap
        target = previous_close
        stop = low - 30 points
```

### Estrategia 4: Momentum Breakout

**Configuración:**
```python
timeframe = "15min"
atr_period = 14
breakout_multiplier = 1.5
```

**Lógica:**
```python
# Detectar rango
high_20 = max(high, 20)  # Último 20 períodos
low_20 = min(low, 20)
atr = calculate_atr(14)

# LONG Breakout
if close > high_20 AND volume > avg_volume * 2:
    entry = LONG
    stop = close - (atr * 1.5)
    target = close + (atr * 3)
```

---

## 📐 Risk Management para DAX

### Position Sizing
```python
# Por Trade
risk_per_trade = 1.5%  # Del capital
max_risk = capital * 0.015

# Stop Loss en puntos
stop_loss_points = 100  # €2,500 por contrato

# Calcular contratos
contracts = max_risk / (stop_loss_points * 25)  # €25 por punto
contracts = max(1, int(contracts))  # Mínimo 1 contrato
```

### Límites Diarios
```python
max_trades_per_day = 5
max_consecutive_losses = 3  # Stop trading after 3 losses
daily_loss_limit = capital * 0.05  # 5% pérdida máxima diaria
```

### Stop Loss Dinámico (ATR-based)
```python
atr = calculate_atr(14)
stop_loss = entry_price - (atr * 2.0)  # LONG
stop_loss = entry_price + (atr * 2.0)  # SHORT

# Trailing Stop después de 1:1
if profit >= atr * 2:
    stop_loss = entry_price  # Move to breakeven
if profit >= atr * 3:
    stop_loss = entry_price + (atr * 1.5)  # Lock profits
```

---

## 🧪 Walk-Forward Optimization Óptima

### Configuración Recomendada
```python
# Ratio 3:1 (probado en DAX)
train_period = 180 days  # 6 meses
test_period = 60 days    # 2 meses
step_forward = 30 days   # Avanzar 1 mes

# Windows mínimas
min_windows = 10  # Para tener significancia estadística
```

### Métricas de Validación
```python
# Aceptar estrategia si:
consistency_score > 70  # De 100
profitable_windows > 0.70  # 70% de ventanas rentables
degradation < 20%  # Pérdida train→test < 20%
sharpe_ratio > 1.5  # En out-of-sample
max_drawdown < 15%
```

---

## 🎯 Estrategias Recomendadas para Implementar

### Priority 1: RSI + Bollinger Bands
- Más confiable según research 2025
- Ideal para DAX (mean-reverting)
- Win rate esperado: 60-65%

### Priority 2: Linda Raschke MACD (3-10-16)
- Probada específicamente para intraday
- Detecta reversiones rápido
- Menos falsas señales que estándar

### Priority 3: Gap Fade
- DAX tiene gaps frecuentes
- Funciona mejor en DAX que S&P
- Risk/Reward excelente

### Priority 4: Multiday Reversal
- Probada: €35k+ en 2024
- Aprovecha tendencia mean-revert de DAX
- Requiere gestión de posición overnight

---

## 📊 Parámetros Optimizados Finales

### Para MACD Triple (Actualizado)
```python
macd_fast = 3        # Linda Raschke style
macd_slow = 10       # Más sensible
macd_signal = 16     # Menos falsas señales
rsi_period = 14      # Estándar o 2 para ultra-corto
rsi_long_threshold = 55
rsi_short_threshold = 45
stoch_period = 14
stoch_long_threshold = 20   # Más conservador
stoch_short_threshold = 80  # Más conservador
ema_filter = 50
```

### Para RSI + Bollinger Bands (NUEVA - Priority 1)
```python
rsi_period = 14
rsi_oversold = 30
rsi_overbought = 70
bb_period = 20
bb_std = 2.0
volume_threshold = 1.2  # 20% sobre promedio
```

### Para Gap Trading (NUEVA)
```python
min_gap = 50   # puntos
max_gap = 200  # puntos
fade_window = 5  # minutos
stop_offset = 30  # puntos
```

---

## 📈 Expectativas Realistas

### Con Parámetros Optimizados:
- **Win Rate:** 55-65% (realista)
- **Sharpe Ratio:** 1.5-2.0
- **Max Drawdown:** 10-15%
- **Annual Return:** 30-50% (objetivo)
- **Trades por día:** 2-5

### Red Flags (indicadores de overfitting):
- Win rate > 80% 🚩
- Sharpe > 3.0 🚩
- Max DD < 5% 🚩
- Trades < 30 en backtest 🚩

---

## 🔍 Fuentes y Referencias

1. **QuantifiedStrategies.com** - DAX Trading Strategy Backtest (2024)
2. **Unger Academy** - Winning Trading Strategies for DAX Futures (€35k results)
3. **Linda Raschke** - MACD 3-10-16 Settings (Industry Standard)
4. **Interactive Brokers** - Walk Forward Analysis Guide
5. **Medium/Research** - RSI+MACD reduces 65% false signals
6. **2025 Study** - RSI+Bollinger most reliable over 100 years data

---

## ✅ Action Items

### Inmediato:
1. ✅ Actualizar MACD Triple con parámetros Linda Raschke (3-10-16)
2. ✅ Crear estrategia RSI + Bollinger Bands (Priority 1)
3. ✅ Crear estrategia Gap Trading
4. ✅ Ajustar thresholds de RSI (30/70 en lugar de 25/75)
5. ✅ Ajustar Stochastic (20/80 en lugar de 30/70)

### Mediano Plazo:
1. ⏳ Implementar Linda Raschke MACD como estrategia standalone
2. ⏳ Implementar Multiday Reversal strategy
3. ⏳ Añadir filtro de volumen a todas las estrategias
4. ⏳ Implementar trailing stops ATR-based

### Testing:
1. 🧪 Walk-forward con ratio 3:1 (6 meses train / 2 meses test)
2. 🧪 Validar cada estrategia individualmente primero
3. 🧪 Luego combinar las 3 mejores en ensemble
4. 🧪 Paper trading mínimo 30 días antes de live

---

**Última actualización:** Noviembre 2024
**Validez:** Los parámetros están basados en research reciente pero requieren validación con datos propios

