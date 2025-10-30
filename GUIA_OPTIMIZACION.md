# 🎯 GUÍA DE OPTIMIZACIÓN AUTOMÁTICA

## ¿Qué hace el optimizador?

El optimizador **prueba miles de combinaciones** de parámetros automáticamente para encontrar la configuración que **maximiza el PnL**.

### Optimiza:
- ✅ Thresholds de RSI (oversold/overbought)
- ✅ Thresholds de Bollinger Bands
- ✅ Stop Loss (multiplier de ATR)
- ✅ Take Profit (multiplier de ATR)
- ✅ Confidence thresholds
- ✅ Ensemble thresholds
- ✅ **Inversión automática** (prueba estrategia normal e invertida)

### Métodos utilizados:
1. **Grid Search** - Prueba combinaciones sistemáticas
2. **Random Search** - Exploración aleatoria eficiente
3. **Genetic Algorithm** - Evolución de parámetros (inspirado en biología)

---

## 🚀 Uso Rápido

### Opción 1: Optimización Estándar (RECOMENDADO)
```bash
python run_optimization.py
```
**Tiempo:** ~15-20 minutos
**Mejor para:** Uso general, buen balance velocidad/calidad

### Opción 2: Optimización Rápida
```bash
python run_optimization.py --quick
```
**Tiempo:** ~5-10 minutos
**Mejor para:** Pruebas rápidas, exploración inicial

### Opción 3: Optimización Exhaustiva
```bash
python run_optimization.py --thorough
```
**Tiempo:** ~30-60 minutos
**Mejor para:** Búsqueda exhaustiva, máxima precisión

---

## 📊 Salida Esperada

```
======================================================================
🚀 OPTIMIZACIÓN AUTOMÁTICA DE PARÁMETROS
======================================================================
📊 Datos: OHLC_data.csv
💰 Capital: €100,000
⚙️ Modo: STANDARD
⏰ Inicio: 2024-10-29 10:30:00
======================================================================

📊 Cargando datos...
✅ Datos listos: 14,626 barras

🔍 FASE 1: GRID SEARCH
======================================================================
🔬 Probando 50 combinaciones...
   Progreso: 10/50 (20.0%)
   Mejor hasta ahora: PnL=1234.56, Fitness=89.23
   ...
✅ Grid Search completado: 100 resultados

🎲 FASE 2: RANDOM SEARCH
======================================================================
🔬 Probando 100 configuraciones aleatorias...
   ...
✅ Random Search completado: 200 resultados

🧬 FASE 3: GENETIC ALGORITHM
======================================================================
🔬 30 individuos, 10 generaciones
📊 Generación 1/10
   Mejor: PnL=2345.67, Fitness=123.45, Trades=156
   ...
✅ Genetic Algorithm completado

======================================================================
🏆 RESULTADO FINAL DE OPTIMIZACIÓN
======================================================================

📊 RENDIMIENTO:
   PnL Total:         €     5,234.56
   Return:                     5.23%
   Sharpe Ratio:               1.85
   Max Drawdown:               3.45%
   Profit Factor:              1.42

🎯 ESTADÍSTICAS:
   Total Trades:                189
   Win Rate:                   52.4%
   Fitness Score:             145.67

⚙️ PARÁMETROS ÓPTIMOS:
   rsi_oversold              = 35
   rsi_overbought            = 65
   bb_threshold_lower        = 0.250
   bb_threshold_upper        = 0.750
   confidence_threshold      = 0.300
   ensemble_threshold        = 0.150
   stop_loss_atr             = 2.500
   take_profit_atr           = 4.000

🔄 INVERSIÓN: ❌ NO - Estrategia normal

🔍 EVALUACIÓN:
   ✅ BUENO - Sistema rentable con riesgo aceptable

======================================================================
💾 Resultados guardados en: optimization_results.json
⏱️ Tiempo total: 18.5 minutos

✅ ¡Optimización completada!
```

---

## 📝 Cómo Usar los Resultados

Una vez que el optimizador encuentra los mejores parámetros:

### Opción A: Copiar manualmente

Edita `tradebot_consolidated.py` y actualiza:

```python
# Línea ~453 - MeanReversionStrategy
def __init__(self, config: TradingConfig, rsi_oversold: int = 35, rsi_overbought: int = 65):
    # Usar valores del optimizador ^^^^^                             ^^^^^

# Línea ~435 - BollingerBandsStrategy
if pos < 0.25:  # <- bb_threshold_lower del optimizador
    ...
elif pos > 0.75:  # <- bb_threshold_upper del optimizador
    ...

# Línea ~838 - BacktestEngine
if abs(signal) > 0 and confidence >= 0.30:  # <- confidence_threshold
    ...

# Línea ~733 - Ensemble threshold
if weighted_signal > 0.15:  # <- ensemble_threshold
    ...

# Línea ~858 - Stop/TP
stop_loss = position.entry_price - (2.5 * atr)  # <- stop_loss_atr
take_profit = position.entry_price + (4.0 * atr)  # <- take_profit_atr
```

### Opción B: Crear versión auto-configurada (próximamente)

Crearemos un script que aplique los parámetros automáticamente.

---

## 🎯 Interpretar Resultados

### Fitness Score
- **Fórmula:** `Return*100 + Sharpe*10 - Drawdown*50 + Bonus`
- **Mejor:** Más alto
- **>100:** Excelente
- **50-100:** Bueno
- **<50:** Necesita mejora

### PnL y Return
- **Positivo:** ✅ Estrategia rentable
- **>5%:** ✅ Buen rendimiento
- **>10%:** 🏆 Excelente rendimiento

### Sharpe Ratio
- **>1.5:** 🏆 Excelente (risk-adjusted return)
- **>1.0:** ✅ Bueno
- **<0.5:** ⚠️ Riesgo alto vs return

### Win Rate
- **>55%:** 🏆 Excelente
- **>50%:** ✅ Bueno
- **45-50%:** ⚠️ Aceptable (si R:R es bueno)
- **<45%:** ❌ Insuficiente

### Inversión
- **SÍ:** La estrategia funciona mejor invertida (LONG↔SHORT)
- **NO:** Usar señales normales

---

## ⚙️ Opciones Avanzadas

### Usar datos custom
```bash
python run_optimization.py --csv mi_data.csv
```

### Cambiar capital inicial
```bash
python run_optimization.py --capital 50000
```

### Guardar en archivo específico
```bash
python run_optimization.py --output mis_resultados.json
```

### Combinar opciones
```bash
python run_optimization.py --quick --csv EUR_USD.csv --capital 25000
```

---

## 🔧 Personalizar Espacio de Búsqueda

Para cambiar los rangos de parámetros, edita `optimizer_engine.py`:

```python
@dataclass
class ParameterSpace:
    # RSI
    rsi_oversold: Tuple[int, int, int] = (25, 45, 5)  # (min, max, step)
    rsi_overbought: Tuple[int, int, int] = (55, 75, 5)

    # Bollinger Bands
    bb_threshold_lower: Tuple[float, float, float] = (0.1, 0.4, 0.1)
    bb_threshold_upper: Tuple[float, float, float] = (0.6, 0.9, 0.1)

    # Stop Loss / Take Profit
    stop_loss_atr_multiplier: Tuple[float, float, float] = (1.5, 4.0, 0.5)
    take_profit_atr_multiplier: Tuple[float, float, float] = (2.0, 6.0, 1.0)

    # ... etc
```

---

## 💡 Tips y Mejores Prácticas

### 1. Empezar con optimización rápida
```bash
python run_optimization.py --quick
```
Para tener una idea inicial (~5 min)

### 2. Luego hacer optimización estándar
```bash
python run_optimization.py
```
Para encontrar parámetros sólidos (~15 min)

### 3. Si resultados son prometedores, optimización exhaustiva
```bash
python run_optimization.py --thorough
```
Para máximo refinamiento (~30-60 min)

### 4. Validar resultados
Una vez con parámetros óptimos:
1. Aplicar al tradebot
2. Ejecutar backtest de validación
3. Probar en out-of-sample data (si tienes)
4. Paper trading antes de live

### 5. Re-optimizar periódicamente
- Cada 1-3 meses
- Cuando cambian condiciones de mercado
- Si rendimiento degrada

---

## 🐛 Troubleshooting

### Error: "No module named optimizer_engine"
```bash
# Asegúrate de estar en el directorio correcto
cd /ruta/al/tradebot
python run_optimization.py
```

### Optimización muy lenta
```bash
# Usa modo rápido
python run_optimization.py --quick

# O reduce datos
head -5000 OHLC_data.csv > OHLC_subset.csv
python run_optimization.py --csv OHLC_subset.csv
```

### "No valid results found"
- Verifica que `OHLC_data.csv` tiene suficientes datos (>1000 barras)
- Intenta ampliar rangos en `ParameterSpace`
- Verifica formato de CSV

### Resultados todos negativos
- Normal al principio, el optimizador encontrará mejores
- Ampliar rangos de búsqueda
- Considerar estrategias diferentes
- Verificar calidad de datos

---

## 📚 Archivos Generados

### `optimization_results.json`
Contiene:
- Mejor resultado (parámetros + métricas)
- Top 100 resultados
- Timestamp
- Total de evaluaciones

Ejemplo:
```json
{
  "best_result": {
    "parameters": {
      "rsi_oversold": 35,
      "rsi_overbought": 65,
      ...
    },
    "pnl": 5234.56,
    "total_return": 0.0523,
    "sharpe_ratio": 1.85,
    ...
  },
  "all_results": [...],
  "timestamp": "2024-10-29T10:45:23",
  "total_evaluations": 350
}
```

---

## 🎓 Entendiendo los Métodos

### Grid Search
- **Qué hace:** Prueba todas las combinaciones sistemáticamente
- **Pros:** Exhaustivo, no pierde configuraciones obvias
- **Contras:** Lento con muchos parámetros
- **Mejor para:** Exploración inicial, pocos parámetros

### Random Search
- **Qué hace:** Prueba configuraciones aleatorias
- **Pros:** Rápido, encuentra "zonas prometedoras"
- **Contras:** Puede perder óptimo global
- **Mejor para:** Espacios grandes, exploración rápida

### Genetic Algorithm
- **Qué hace:** "Evoluciona" parámetros como biología
- **Pros:** Encuentra óptimos complejos, eficiente
- **Contras:** Puede converger a óptimo local
- **Mejor para:** Refinamiento, parámetros interdependientes

### Híbrido (Recomendado)
- Combina los 3 métodos
- Grid inicial → Random exploración → Genetic refinamiento
- Mejor balance entre velocidad y calidad

---

## 🚀 Próximos Pasos

1. **Ejecuta optimización:**
   ```bash
   python run_optimization.py
   ```

2. **Espera resultados** (~15-20 min)

3. **Copia parámetros óptimos** a `tradebot_consolidated.py`

4. **Valida con backtest:**
   ```bash
   python tradebot_consolidated.py --mode backtest
   ```

5. **Si es rentable:** Considera paper trading

6. **Si no:** Re-optimiza con opciones diferentes o más datos

---

## ❓ FAQs

**P: ¿Cuánto tiempo tarda?**
R: Rápido 5-10 min, Estándar 15-20 min, Exhaustivo 30-60 min

**P: ¿Garantiza rentabilidad?**
R: No. Optimiza en histórico, no predice futuro. Siempre validar.

**P: ¿Puedo parar y reanudar?**
R: Sí, Ctrl+C guarda progreso actual

**P: ¿Cuántos datos necesito?**
R: Mínimo 1000 barras, recomendado 5000+, óptimo 10000+

**P: ¿Cada cuánto re-optimizar?**
R: Cada 1-3 meses o cuando rendimiento baje

**P: ¿Funciona con cualquier instrumento?**
R: Sí, solo cambia el CSV

---

**¡Buena suerte con la optimización!** 🚀📈
