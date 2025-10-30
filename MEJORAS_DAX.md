# Mejoras Específicas para FDAX (DAX Futures)

## 🎯 Características del DAX

El FDAX (DAX Futures) es un índice muy específico:

### Comportamiento
- **Altamente tendencial** durante sesión europea (8:00-17:30 CET)
- **Volátil**: Movimientos grandes y rápidos
- **News-driven**: Reacciona fuerte a noticias macro
- **Mean reversion NO funciona bien** en timeframes cortos (1min, 5min)
- **Momentum funciona mejor** durante tendencias fuertes

### Timeframes
- **1min**: Muy ruidoso, necesita filtros fuertes
- **5min**: Mejor para intraday, equilibrio entre señales y ruido
- **15min**: Menos señales pero más confiables

## 🔧 Optimizaciones Realizadas

### 1. Modo Quick Acelerado
- **Antes**: 48 minutos (80 backtests)
- **Ahora**: ~10 minutos (40 backtests)
- **Cambios**:
  - Reducido a 15 combinaciones grid search (antes 30)
  - Reducido a 25 iteraciones random (antes 50)
  - NO prueba inversiones durante búsqueda
  - Solo hace 1 inversión al final (peor vs mejor)

### 2. Fix Slippage Simétrico
- Corregido bug que favorecía shorts artificialmente
- Ahora longs y shorts tienen costos simétricos

### 3. Comparación Mejor vs Peor Invertido
- Automáticamente prueba si invertir la peor estrategia supera a la mejor
- Útil cuando todas las estrategias pierden dinero

## 🎯 Estrategias Recomendadas para DAX

### ❌ NO funcionan bien:
- **Mean Reversion (RSI)**: DAX es tendencial, no revierte rápido
- **Bollinger Bands**: Demasiado ruidoso en 1min/5min
- **VWAP**: Funciona mejor en acciones que en índices

### ✅ SÍ funcionan bien:
- **Momentum/Breakout**: Sigue tendencias fuertes
- **Moving Average Crossovers**: MA rápida vs MA lenta
- **Range Breakout**: Breakout de rangos de consolidación
- **Volatility Expansion**: Comprar en expansión de volatilidad

## 📊 Parámetros Sugeridos para DAX

### Timeframe 5min (recomendado):
```python
# Momentum
- Fast MA: 10-20 periodos
- Slow MA: 50-100 periodos
- ADX threshold: > 25 (filtrar solo tendencias)

# Stop Loss
- ATR multiplicador: 2.5-3.5x (DAX se mueve mucho)
- Trailing stop: 1.5x ATR

# Take Profit
- 2:1 o 3:1 ratio (risk:reward)
```

### Timeframe 1min (avanzado):
```python
# Necesita filtros más estrictos
- Solo tradear durante sesión europea
- ADX > 30 (tendencias muy fuertes)
- Stop loss más amplio: 4x ATR
```

## 🕐 Filtros de Horario (Importante para DAX)

### Mejores horas para tradear FDAX:
- **08:00 - 09:30 CET**: Apertura europea, alta volatilidad
- **14:30 - 16:00 CET**: Apertura USA, movimientos fuertes
- **16:00 - 17:30 CET**: Cierre europeo

### Evitar:
- **17:30 - 22:00 CET**: Baja liquidez después de cierre
- **22:00 - 08:00 CET**: Overnight, spreads amplios

## 🚀 Próximas Mejoras Sugeridas

### 1. Agregar estrategia de tendencia pura
```python
class TrendFollowingStrategy(BaseStrategy):
    """
    Estrategia específica para índices tendenciales como DAX
    - Usa ADX para detectar tendencias
    - Entra en pullbacks dentro de tendencia
    - Stop loss trailing
    """
```

### 2. Filtro de sesión
```python
def is_trading_session(timestamp):
    """Solo tradear durante sesión europea"""
    hour = timestamp.hour
    return 8 <= hour < 17
```

### 3. Filtro ADX
```python
# Solo entrar si ADX > 25 (tendencia fuerte)
if row['adx'] > 25:
    # Procesar señal
```

### 4. Tamaño de posición dinámico
```python
# Reducir size en baja volatilidad
# Aumentar size en alta volatilidad (pero con stops más amplios)
```

## 📈 Resultados Esperados

Con las optimizaciones actuales:
- **Modo Quick**: 10 minutos (era 48)
- **Backtests**: 40 en vez de 80
- **Precisión**: Similar (priorizamos los mejores candidatos)

Con estrategias de tendencia:
- **Esperado**: Mejor rendimiento en DAX
- **Win rate**: 40-45% es normal para tendencia (pero R:R > 2:1)
- **Drawdown**: Más alto pero aceptable en índices

## 💡 Comandos Rápidos

```bash
# Optimización rápida (10 min)
python run_optimization.py --quick

# Optimización estándar (20 min)
python run_optimization.py

# Optimización exhaustiva (60 min)
python run_optimization.py --thorough

# Analizar resultados
python analyze_json_results.py

# Test de simetría
python test_inversion_symmetry.py
```

## 🎓 Recursos para Trading DAX

- Correlación fuerte con EUR/USD
- Sigue movimientos del S&P500
- Reacciona a datos alemanes (IFO, PMI)
- Alta beta = movimientos amplificados
