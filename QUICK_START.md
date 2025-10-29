# 🚀 TradeBot Consolidado - Guía Rápida

## ✅ Instalación (Ya completada)

```bash
# Las dependencias ya están instaladas
python --version  # Python 3.8+
```

## 🎯 Uso Básico

### 1. Análisis Rápido del Mercado Actual

**Pregunta: ¿Debo entrar LARGO o CORTO ahora?**

```bash
python tradebot_consolidated.py --mode predict
```

Esto te dirá:
- 📈 **LONG** / 📉 **SHORT** / ➖ **NEUTRAL**
- Nivel de confianza (0-100%)
- Precio de entrada, stop-loss y take-profit
- Razón de la señal

### 2. Backtesting Histórico

**Pregunta: ¿Cómo hubiera funcionado en el pasado?**

```bash
python tradebot_consolidated.py --mode backtest
```

Esto te mostrará:
- Equity curve y drawdown
- Total de trades y win rate
- Sharpe ratio y profit factor
- Dashboard visual (PNG)

### 3. Monitoreo Continuo

**Pregunta: ¿Cómo monitoreo el mercado en vivo?**

```bash
python tradebot_consolidated.py --mode monitor
```

Actualiza la señal cada 60 segundos.

## ⚙️ Ajustar Configuración

Si el sistema no genera trades o genera demasiados:

### Editar `tradebot_consolidated.py`

Buscar línea ~350:
```python
# Filtro de confianza mínima
if abs(signal) > 0 and confidence >= 0.5:  # <-- Cambiar este umbral
```

**Opciones:**
- **Más conservador**: `confidence >= 0.7` (solo señales muy fuertes)
- **Más agresivo**: `confidence >= 0.3` (más trades)
- **Moderado**: `confidence >= 0.5` (default)

Buscar línea ~595:
```python
# Convertir a señal discreta
if weighted_signal > 0.3:  # <-- Cambiar este umbral
```

**Opciones:**
- Reducir a `0.2` para más señales
- Aumentar a `0.4` para menos señales

## 📊 Interpretar Resultados

### Señal de Predicción

```
🎯 RECOMENDACIÓN: 📈 LONG
📊 Confianza: 75.3% - 🟢 ALTA
```

| Confianza | Acción Sugerida |
|-----------|----------------|
| 🟢 >70% | Señal fuerte - considerar entrada |
| 🟡 50-70% | Señal moderada - esperar confirmación |
| 🔴 <50% | Señal débil - mejor no operar |

### Resultados de Backtest

```
📊 RENDIMIENTO:
   Retorno Total:     15.34%
   Sharpe Ratio:      1.45
   Max Drawdown:      8.2%
   Win Rate:          58.5%
```

| Sharpe | Evaluación |
|--------|------------|
| >1.5 | 🏆 Excelente |
| >1.0 | ✅ Bueno |
| >0.5 | ⚠️ Aceptable |
| <0.5 | ❌ Pobre |

## 🔧 Solución de Problemas

### Problema: "No genera trades"

**Causa:** Señales demasiado restrictivas

**Solución:**
1. Reducir threshold de confianza a 0.3
2. Reducir threshold de ensemble a 0.2
3. Verificar que tienes suficientes datos (>5000 barras)

### Problema: "Demasiados trades perdedores"

**Causa:** Señales muy agresivas

**Solución:**
1. Aumentar threshold de confianza a 0.7
2. Habilitar más filtros
3. Ajustar stops más conservadores

### Problema: "Señal siempre NEUTRAL"

**Causa:** Mercado sin tendencia clara o umbrales muy altos

**Solución:**
1. Verificar que datos tienen volatilidad
2. Reducir thresholds
3. Probar en diferentes períodos de mercado

## 📈 Datos Requeridos

### Formato CSV Esperado

```csv
time,open,high,low,close
2024/04/05 14:11,18392.49,18403.99,18392.49,18403.49
```

### Columnas Auto-Detectadas

El sistema acepta variantes de nombres:
- **Time**: `T`, `Time`, `Datetime`, `Date`, `Timestamp`
- **Open**: `O`, `Open`
- **High**: `H`, `High`
- **Low**: `L`, `Low`
- **Close**: `C`, `Close`
- **Volume**: `V`, `Volume`, `Vol` (opcional)

### Mínimo de Datos

- **Recomendado**: 5,000+ barras (~1 año en 5min)
- **Mínimo**: 1,000 barras
- **Óptimo**: 10,000+ barras

## 🚀 Próximos Pasos

### 1. Para Backtesting

```bash
# Ejecutar backtest con diferentes capitales
python tradebot_consolidated.py --mode backtest --capital 50000

# Ver resultados en carpeta results/
ls results/
```

### 2. Para Trading en Vivo (Futuro)

1. **Probar en Paper Trading primero**
   ```python
   # En ibkr_connector.py - completar implementación
   connector = IBKRConnector(paper_trading=True)
   ```

2. **Validar señales manualmente** durante 2 semanas

3. **Empezar con capital pequeño**

4. **Monitorear activamente**

## 📚 Documentación Completa

Ver `README_CONSOLIDATED.md` para:
- Explicación detallada de estrategias
- Configuración avanzada
- Integración con IBKR
- Troubleshooting completo
- Referencias y papers académicos

## ⚠️ Disclaimers

- ✅ **Solo backtesting**: Sistema probado y funcional
- ⚠️ **Paper trading**: Requiere implementación de IBKR
- ❌ **Live trading**: No usar sin supervisión y validación extensa
- 💡 **Educacional**: No es consejo de inversión

---

**¿Dudas?** Revisa `README_CONSOLIDATED.md` para documentación completa.

**¿Problemas?** Verifica que:
1. Datos tienen formato correcto
2. Suficientes barras históricas (>1000)
3. Thresholds de confianza apropiados
4. Estrategias habilitadas en config

---

*TradeBot Consolidado v1.0 - Sistema unificado de trading algorítmico* 🤖
