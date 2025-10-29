# Guía de Velocidades de Optimización

## ⚡ Modos Disponibles

### 1. Modo ULTRA (--ultra)
```bash
python run_optimization.py --ultra
```

**Características:**
- ⏱️ Tiempo: 2-3 minutos
- 🔢 Backtests: ~15 (5 grid + 10 random)
- 🎯 Uso: Testing rápido, verificar que funciona
- ⚠️ Resultados: Preliminares, NO usar para producción

**Cuándo usar:**
- Verificar que el optimizador funciona
- Testing rápido de cambios
- Primeras iteraciones de desarrollo

---

### 2. Modo QUICK (--quick) ⭐ RECOMENDADO PARA ITERACIONES
```bash
python run_optimization.py --quick
```

**Características:**
- ⏱️ Tiempo: 5-10 minutos (antes 48 min!)
- 🔢 Backtests: ~40 (15 grid + 25 random)
- 🎯 Uso: Iteraciones rápidas, ajustes de parámetros
- ✅ Resultados: Buenos, útiles para desarrollo

**Optimizaciones aplicadas:**
- Solo prueba estrategias normales durante búsqueda
- Compara mejor vs peor invertido AL FINAL (1 backtest extra)
- Reducido de 80 backtests a 40
- **5x más rápido que antes**

**Cuándo usar:**
- Desarrollo iterativo
- Ajustar rangos de parámetros
- Testing de estrategias nuevas
- Uso diario para FDAX

---

### 3. Modo STANDARD (por defecto)
```bash
python run_optimization.py
```

**Características:**
- ⏱️ Tiempo: 15-20 minutos
- 🔢 Backtests: ~150 (50 grid + 100 random + genetic 30x10)
- 🎯 Uso: Optimización completa normal
- ✅ Resultados: Muy buenos, confiables

**Incluye:**
- Grid Search: 50 combinaciones
- Random Search: 100 iteraciones
- Genetic Algorithm: 30 individuos x 10 generaciones
- Comparación mejor vs peor invertido

**Cuándo usar:**
- Optimización semanal de parámetros
- Después de cambios significativos en estrategia
- Antes de paper trading
- Cuando tienes tiempo

---

### 4. Modo THOROUGH (--thorough)
```bash
python run_optimization.py --thorough
```

**Características:**
- ⏱️ Tiempo: 30-60 minutos
- 🔢 Backtests: ~400+ (100 grid + 200 random + genetic 50x20)
- 🎯 Uso: Exploración exhaustiva del espacio
- ✅ Resultados: Los mejores posibles

**Incluye:**
- Grid Search: 100 combinaciones
- Random Search: 200 iteraciones
- Genetic Algorithm: 50 individuos x 20 generaciones
- Comparación mejor vs peor invertido

**Cuándo usar:**
- Optimización mensual
- Antes de live trading
- Después de cambios grandes en código
- Validación final de estrategia

---

## 📊 Tabla Comparativa (FDAX 14k barras)

| Modo      | Tiempo    | Backtests | Calidad | Uso Recomendado |
|-----------|-----------|-----------|---------|-----------------|
| ULTRA     | 2-3 min   | ~15       | ⭐      | Testing        |
| QUICK     | 5-10 min  | ~40       | ⭐⭐⭐   | Desarrollo     |
| STANDARD  | 15-20 min | ~150      | ⭐⭐⭐⭐  | Normal         |
| THOROUGH  | 30-60 min | ~400      | ⭐⭐⭐⭐⭐ | Producción     |

---

## 🚀 Optimizaciones Aplicadas

### Antes (modo quick)
- Tiempo: **48 minutos** ❌
- Backtests: 80 (30 grid x2 + 50 random x2)
- Probaba inversión en CADA iteración

### Ahora (modo quick)
- Tiempo: **5-10 minutos** ✅
- Backtests: 40 (15 grid + 25 random) + 1 inversión final
- Solo prueba inversión del peor al final
- **5x más rápido**

### ¿Qué cambió?
```python
# ANTES
for cada_combinacion:
    backtest_normal()      # 1
    backtest_invertido()   # 2  <- Duplicaba tiempo

# AHORA
for cada_combinacion:
    backtest_normal()      # 1  <- Solo normal

# Al final:
backtest_peor_invertido()  # +1 extra al final
```

---

## 💡 Recomendaciones por Caso de Uso

### Durante Desarrollo
```bash
# Primera iteración: verificar que funciona
python run_optimization.py --ultra

# Iteraciones rápidas: ajustar parámetros
python run_optimization.py --quick

# Validar cambios importantes
python run_optimization.py
```

### Optimización Regular (FDAX)
```bash
# Lunes: optimización rápida para la semana
python run_optimization.py --quick

# Fin de mes: optimización completa
python run_optimization.py --thorough
```

### Antes de Producción
```bash
# Optimización exhaustiva
python run_optimization.py --thorough

# Validación en diferentes periodos
python run_optimization.py --thorough --csv OHLC_enero.csv
python run_optimization.py --thorough --csv OHLC_febrero.csv
python run_optimization.py --thorough --csv OHLC_marzo.csv
```

---

## 🎯 Específico para FDAX

### Timeframe 5min (Recomendado)
```bash
# Quick semanal: 5-10 min
python run_optimization.py --quick

# Standard mensual: 15-20 min
python run_optimization.py
```

### Timeframe 1min (Más datos = más lento)
```bash
# Ultra para testing: 3-4 min
python run_optimization.py --ultra

# Quick: 8-12 min
python run_optimization.py --quick

# Standard: 25-30 min
python run_optimization.py

# Thorough: 60-90 min
python run_optimization.py --thorough
```

---

## 🔍 Verificar Velocidad

```bash
# Con medición de tiempo
time python run_optimization.py --ultra
time python run_optimization.py --quick
time python run_optimization.py
time python run_optimization.py --thorough
```

---

## ⚙️ Factores que Afectan Velocidad

1. **Número de barras**: Más datos = más lento
   - 1k barras: muy rápido
   - 10k barras: normal
   - 50k+ barras: lento

2. **Timeframe**:
   - 1min: más barras, más lento
   - 5min: equilibrado ✅
   - 15min: menos barras, más rápido

3. **Número de estrategias**:
   - Actual: 5 estrategias
   - Más estrategias = más lento

4. **Hardware**:
   - CPU: más cores = más rápido (futuro: paralelización)
   - RAM: >4GB recomendado
   - SSD: más rápido que HDD

---

## 📈 Roadmap de Optimización Futura

### Corto Plazo
- [ ] Cachear indicadores técnicos (ATR, RSI, etc.)
- [ ] Paralelización de backtests (multiprocessing)
- [ ] Reducir overhead de pandas

### Medio Plazo
- [ ] Compilar con Cython partes críticas
- [ ] Usar NumPy puro en lugar de pandas donde sea posible
- [ ] Smart sampling: descartar rápido malos candidatos

### Largo Plazo
- [ ] GPU acceleration para backtests
- [ ] Distributed optimization (múltiples máquinas)
- [ ] Bayesian optimization inteligente

---

## ✅ Conclusión

**Para FDAX desarrollo diario:**
```bash
python run_optimization.py --quick  # 5-10 min ⭐
```

**Para FDAX producción:**
```bash
python run_optimization.py --thorough  # 30-60 min ⭐⭐
```

**Para testing:**
```bash
python run_optimization.py --ultra  # 2-3 min ⚡
```
