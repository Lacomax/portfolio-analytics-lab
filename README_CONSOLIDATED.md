# 🤖 TradeBot Consolidado v1.0

Sistema unificado de trading que combina lo mejor de todas las versiones anteriores del tradebot.

## 🎯 Características Principales

### ✅ Lo que hace AHORA

1. **Backtesting Robusto**
   - Lee datos OHLC de CSV (generado por `getOHLC.py`)
   - Backtesting completo con múltiples estrategias
   - Walk-forward analysis para validación
   - Optimización de parámetros automática

2. **Múltiples Estrategias Integradas**
   - ✅ Bollinger Bands (con sistema de alertas secuenciales)
   - ✅ Mean Reversion (RSI + SMA)
   - ✅ Momentum Breakout (MACD + volumen)
   - ✅ Gap Trading (para mercados que cierran)
   - ✅ VWAP Reversion
   - ✅ Ensemble (combina todas con pesos optimizados)

3. **Predicción en Tiempo Real**
   - Analiza el estado actual del mercado
   - Sugiere **LONG / SHORT / NEUTRAL**
   - Score de confianza (0-100%)
   - Calcula stop-loss y take-profit óptimos
   - Explica la razón de cada señal

4. **Risk Management Avanzado**
   - Posicionamiento basado en ATR
   - Stop-loss y take-profit dinámicos
   - Gestión de capital adaptativa
   - Control de drawdown

5. **Analytics y Visualización**
   - Dashboard completo de rendimiento
   - Equity curve y drawdown
   - Distribución de P&L
   - Métricas de riesgo (Sharpe, win rate, profit factor)

### 🚀 Preparado para FUTURO

- **Arquitectura modular** lista para integración con IBKR
- **ibkr_connector.py** con interfaces definidas
- **Trading automático** (implementación pendiente)

---

## 📋 Instalación

### 1. Instalar dependencias

```bash
pip install -r requirements.txt
```

Dependencias principales:
- `numpy` - Cálculos numéricos
- `pandas` - Manipulación de datos
- `matplotlib` - Visualización
- `scipy` - Optimización
- `scikit-learn` - Machine learning (opcional)

### 2. Verificar datos

Asegúrate de tener datos OHLC en formato CSV:

```csv
time,open,high,low,close
2024/04/05 14:11,18392.49,18403.99,18392.49,18403.49
2024/04/05 14:16,18404.49,18406.49,18394.49,18402.49
...
```

El sistema auto-detecta nombres de columnas (acepta `T/Time/Datetime`, `O/Open`, `H/High`, etc.)

---

## 🎮 Modos de Uso

### Modo 1: BACKTEST (Backtesting completo)

Ejecuta backtesting histórico con optimización de parámetros:

```bash
python tradebot_consolidated.py --mode backtest
```

**Salida:**
- Dashboard visual con equity curve, drawdown, P&L
- Archivo CSV con todos los trades
- Métricas JSON (Sharpe ratio, win rate, etc.)
- Evaluación del sistema (EXCELENTE/BUENO/ACEPTABLE/POBRE)

**Opciones:**
```bash
# Usar datos custom
python tradebot_consolidated.py --mode backtest --csv mi_data.csv

# Con capital diferente
python tradebot_consolidated.py --mode backtest --capital 50000

# Sin machine learning
python tradebot_consolidated.py --mode backtest --no-ml
```

### Modo 2: PREDICT (Predicción en tiempo real)

Analiza el mercado actual y sugiere acción:

```bash
python tradebot_consolidated.py --mode predict
```

**Salida:**
```
======================================================================
ANÁLISIS DEL MERCADO ACTUAL
======================================================================

⏰ Timestamp:        2024-04-05 17:30:00
💰 Precio Actual:    €18,450.00

🎯 RECOMENDACIÓN:    📈 LONG
📊 Confianza:        75.3% - 🟢 ALTA

💵 Precio Entrada:   €18,450.00
🛑 Stop Loss:        €18,350.00 (-0.54%)
🎯 Take Profit:      €18,650.00 (+1.08%)
⚖️ Risk/Reward:      1:2.00

📝 Razón: Bollinger Bands (0.82) | Mean Reversion RSI=28.5 (0.75)

======================================================================

💡 Nota: Esta es una sugerencia basada en análisis técnico.
         Siempre gestione su riesgo y consulte múltiples fuentes.
```

### Modo 3: MONITOR (Monitoreo continuo)

Monitorea el mercado cada minuto y actualiza recomendaciones:

```bash
python tradebot_consolidated.py --mode monitor
```

**Comportamiento:**
- Lee datos cada 60 segundos
- Analiza mercado y genera señal
- Muestra recomendación actualizada
- Continúa hasta Ctrl+C

**Uso típico:** Déjalo corriendo mientras operas para tener señales actualizadas.

---

## 📊 Interpretación de Resultados

### Confianza de Señal

- **🟢 ALTA (70-100%)**: Señal muy fuerte, múltiples estrategias coinciden
- **🟡 MEDIA (50-70%)**: Señal moderada, considerar contexto
- **🔴 BAJA (<50%)**: Señal débil, evitar o reducir posición

### Métricas de Backtesting

| Métrica | Bueno | Excelente | Malo |
|---------|-------|-----------|------|
| **Sharpe Ratio** | >1.0 | >1.5 | <0.5 |
| **Max Drawdown** | <15% | <10% | >25% |
| **Win Rate** | >50% | >60% | <45% |
| **Profit Factor** | >1.2 | >1.5 | <1.0 |
| **Total Return** | >10% | >20% | <5% |

### Evaluación del Sistema

El sistema automáticamente evalúa resultados:

- **🏆 EXCELENTE**: Sharpe >1.5 y DD <15% → Listo para considerar live
- **✅ BUENO**: Sharpe >1.0 y return >10% → Prometedor, optimizar
- **⚠️ ACEPTABLE**: Rentable pero bajo Sharpe → Necesita mejoras
- **❌ POBRE**: No rentable → Ajustar estrategias/parámetros

---

## ⚙️ Configuración Avanzada

### Modificar Parámetros

Edita `tradebot_consolidated.py` para ajustar:

```python
config = TradingConfig(
    # Datos
    csv_path="OHLC_data.csv",

    # Capital y riesgo
    initial_capital=100000.0,      # €100,000
    risk_per_trade=0.015,          # 1.5% riesgo por trade
    commission=0.0002,             # 0.02% comisión

    # Estrategias
    enable_bollinger_bands=True,
    enable_mean_reversion=True,
    enable_momentum=True,
    enable_gap_trading=True,
    enable_vwap=True,
    enable_ensemble=True,

    # Machine Learning
    enable_ml=True,
    ml_confidence_threshold=0.6,

    # Features avanzadas
    enable_regime_detection=True,
    enable_multi_timeframe=True,

    # Output
    save_results=True,
    output_dir="results",
)
```

### Ajustar Pesos de Estrategias

Por defecto:
```python
strategy_weights = {
    'bollinger_bands': 0.25,    # 25%
    'mean_reversion': 0.20,     # 20%
    'momentum': 0.25,           # 25%
    'gap_trading': 0.15,        # 15%
    'vwap': 0.15                # 15%
}
```

Puedes modificar estos pesos según resultados de backtesting.

---

## 🔌 Integración con IBKR (Futuro)

El sistema está **arquitectónicamente preparado** para trading automático con Interactive Brokers.

### Pasos para Integración Futura:

1. **Instalar ib_insync**
   ```bash
   pip install ib_insync
   ```

2. **Configurar TWS/IB Gateway**
   - Habilitar API en configuración
   - Usar puerto 7497 (paper) o 7496 (live)

3. **Usar ibkr_connector.py**
   ```python
   from ibkr_connector import IBKRConnector, IBKROrder, OrderType

   # Conectar
   connector = IBKRConnector(
       host='127.0.0.1',
       port=7497,  # Paper trading
       paper_trading=True
   )
   connector.connect()

   # Obtener señal del tradebot
   signal = bot.run_predict_mode()

   # Ejecutar orden si confianza alta
   if signal.confidence > 0.7:
       order = IBKROrder(
           symbol='DAX',
           action='BUY' if signal.signal_type == SignalType.LONG else 'SELL',
           quantity=1,
           stop_loss_price=signal.stop_loss,
           take_profit_price=signal.take_profit
       )
       connector.place_order(order)
   ```

4. **Trading Automático**
   ```python
   from ibkr_connector import IBKRTradingBot

   trading_bot = IBKRTradingBot(connector, risk_per_trade=0.015)
   trading_bot.start()  # Inicia loop automático
   ```

**Estado actual:** Interfaces definidas, implementación pendiente.

---

## 📁 Estructura del Proyecto

```
tradebot/
├── tradebot_consolidated.py     # ⭐ Sistema principal consolidado
├── ibkr_connector.py             # 🔌 Interfaz para IBKR (preparado)
├── getOHLC.py                    # 📊 Captura datos en tiempo real
│
├── OHLC_data.csv                 # 💾 Datos históricos
│
├── results/                      # 📁 Resultados de backtests
│   ├── trades_YYYYMMDD_HHMMSS.csv
│   ├── metrics_YYYYMMDD_HHMMSS.json
│   ├── equity_YYYYMMDD_HHMMSS.csv
│   └── performance_dashboard.png
│
├── requirements.txt              # 📦 Dependencias
└── README_CONSOLIDATED.md        # 📖 Esta documentación
```

### Archivos Legados (mantenidos por referencia)

```
├── main.py                       # Versión DAX v2.0 (ML + ensemble)
├── main_advanced.py              # Versión BB v3.1 (alertas secuenciales)
├── main_ultra.py                 # Versión ultra-optimizada
├── simple_working_system.py      # Versión simple mean reversion
│
├── config.py                     # Configuración DAX
├── data_manager.py               # Gestión de datos
├── backtesting_engine.py         # Motor de backtesting
├── advanced_strategies.py        # Estrategias DAX
├── ml_components.py              # Componentes ML
├── performance_analytics.py      # Analytics
└── risk_management.py            # Risk management
```

---

## 🎓 Ejemplos de Uso

### Ejemplo 1: Backtesting Rápido

```bash
# Ejecutar backtesting con datos por defecto
python tradebot_consolidated.py --mode backtest

# Ver resultados en results/
ls results/
```

### Ejemplo 2: Análisis de Mercado Actual

```bash
# ¿Qué hacer ahora?
python tradebot_consolidated.py --mode predict
```

### Ejemplo 3: Monitoreo Durante Sesión

```bash
# Terminal 1: Capturar datos en vivo
python getOHLC.py

# Terminal 2: Monitorear y recibir señales
python tradebot_consolidated.py --mode monitor
```

### Ejemplo 4: Backtesting con Capital Custom

```bash
python tradebot_consolidated.py \
    --mode backtest \
    --capital 50000 \
    --risk 0.02 \
    --csv OHLC_data.csv \
    --output-dir my_results
```

### Ejemplo 5: Usar Programáticamente

```python
from tradebot_consolidated import TradeBotConsolidated, TradingConfig

# Configurar
config = TradingConfig(
    csv_path="OHLC_data.csv",
    initial_capital=100000,
    risk_per_trade=0.015,
    enable_ml=True,
    verbose=True
)

# Crear bot
bot = TradeBotConsolidated(config)

# Ejecutar backtesting
result = bot.run_backtest_mode()

# Obtener métricas
print(f"Sharpe Ratio: {result['metrics']['sharpe_ratio']:.2f}")
print(f"Total Return: {result['metrics']['total_return_pct']:.2f}%")

# O predecir
signal = bot.run_predict_mode()
print(f"Señal: {signal.signal_type.name}")
print(f"Confianza: {signal.confidence*100:.1f}%")
```

---

## ⚠️ Consideraciones Importantes

### Antes de Usar en Vivo

1. **✅ Backtesting exhaustivo**
   - Mínimo 6-12 meses de datos
   - Walk-forward validation
   - Out-of-sample testing

2. **✅ Paper trading primero**
   - Probar en cuenta demo de IBKR
   - Validar ejecución de órdenes
   - Monitorear por 1-2 semanas

3. **✅ Empezar pequeño**
   - Capital mínimo al inicio
   - Aumentar gradualmente si funciona
   - Nunca arriesgar más del 2% por trade

4. **✅ Monitoreo activo**
   - Revisar trades diariamente
   - Ajustar si condiciones cambian
   - Tener plan de contingencia

5. **✅ Risk management**
   - Límite de pérdida diaria
   - Límite de pérdida semanal
   - Stop-loss en todas las posiciones

### Limitaciones

- **No es mágico**: Ningún sistema garantiza ganancias
- **Requiere supervisión**: No es 100% automático
- **Sensible a mercado**: Rendimiento varía según condiciones
- **Costos de trading**: Comisiones y slippage afectan resultados
- **Overfitting**: Optimizar demasiado puede arruinar adaptabilidad

### Disclaimer

⚠️ **IMPORTANTE**:
- Este software es para fines educativos e informativos
- No constituye asesoramiento financiero
- Trading con margen conlleva riesgo de pérdidas
- Past performance ≠ future results
- Usa bajo tu propio riesgo

---

## 🛠️ Troubleshooting

### Problema: "Archivo no encontrado"

```bash
❌ Error: Archivo no encontrado: OHLC_data.csv
```

**Solución:**
```bash
# Verificar que el archivo existe
ls -la OHLC_data.csv

# O especificar ruta completa
python tradebot_consolidated.py --mode backtest --csv /ruta/completa/OHLC_data.csv
```

### Problema: "No hay suficientes trades"

```bash
⚠️ No hay señales claras en este momento
```

**Solución:**
- Verificar que hay suficientes datos (>1000 barras)
- Ajustar umbrales de confianza (línea ~350 de tradebot_consolidated.py)
- Revisar que los datos tienen suficiente volatilidad

### Problema: "scikit-learn no disponible"

```bash
⚠️ scikit-learn not available. ML features disabled.
```

**Solución:**
```bash
pip install scikit-learn
# O usar sin ML
python tradebot_consolidated.py --mode backtest --no-ml
```

### Problema: Rendimiento malo

**Posibles causas:**
1. Datos de baja calidad (gaps, errores)
2. Overfitting en backtesting
3. Mercado cambió (estrategias obsoletas)
4. Costos de trading muy altos

**Soluciones:**
1. Limpiar y validar datos
2. Usar walk-forward analysis
3. Re-optimizar parámetros
4. Ajustar commission/slippage en config

---

## 📞 Soporte y Contribuciones

### Reportar Bugs

Si encuentras un error:
1. Describe el problema claramente
2. Incluye el comando exacto usado
3. Adjunta traceback si hay error
4. Especifica sistema operativo y versión de Python

### Mejoras Futuras

**En roadmap:**
- [ ] Integración completa con IBKR
- [ ] Optimización Bayesiana automática
- [ ] Múltiples timeframes simultáneos
- [ ] Machine learning profundo (LSTM, Transformers)
- [ ] Dashboard web interactivo
- [ ] Backtesting paralelo (multi-core)
- [ ] Trading de múltiples instrumentos
- [ ] Notificaciones (email, Telegram)

---

## 📚 Referencias

### Libros Recomendados
- "Algorithmic Trading" - Ernie Chan
- "Machine Learning for Asset Managers" - Marcos López de Prado
- "Quantitative Trading" - Ernest Chan

### Papers Académicos
- Moskowitz et al. (2012) - "Time Series Momentum"
- Jegadeesh & Titman (1993) - "Returns to Buying Winners"
- Lo & MacKinlay (1988) - "Stock Market Prices Do Not Follow Random Walks"

### Recursos Online
- [Interactive Brokers API](https://interactivebrokers.github.io/)
- [ib_insync Documentation](https://ib-insync.readthedocs.io/)
- [QuantConnect Learn](https://www.quantconnect.com/learning)

---

## 📄 Licencia

Este proyecto es para uso educativo y personal.

**NO HAY GARANTÍAS**. El software se proporciona "tal cual" sin garantías de ningún tipo.

El usuario asume toda la responsabilidad por el uso del software y cualquier pérdida financiera que pueda resultar.

---

## 🎉 Agradecimientos

Este sistema consolida y mejora múltiples versiones previas del tradebot:
- DAX Trading System v2.0 (main.py)
- Bollinger Bands Advanced v3.1 (main_advanced.py)
- Ultra Optimized v4.0 (main_ultra.py)
- Simple Working System (simple_working_system.py)

Gracias a todas las iteraciones previas que permitieron llegar a esta versión consolidada.

---

**TradeBot Consolidado v1.0** - Un sistema, múltiples estrategias, decisiones informadas. 🚀

*Última actualización: 2024*
