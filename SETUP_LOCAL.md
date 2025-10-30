# 🐍 Setup Local con Miniconda

Guía paso a paso para instalar y testear el TradeBot Consolidado en tu máquina local con Miniconda.

---

## 📋 Requisitos Previos

- ✅ Miniconda o Anaconda instalado
- ✅ Git instalado
- ✅ Python 3.8+ (incluido en Miniconda)

---

## 🚀 Instalación Paso a Paso

### 1️⃣ Clonar el Repositorio

```bash
# Navegar a tu carpeta de proyectos
cd ~/proyectos  # o donde quieras guardar el proyecto

# Clonar el repositorio
git clone https://github.com/Lacomax/tradebot.git
cd tradebot

# Cambiar al branch consolidado
git checkout claude/consolidate-tradebot-versions-011CUbAtcG72UZiJPpJ3bLL4
```

### 2️⃣ Crear Entorno Conda

```bash
# Crear entorno nuevo con Python 3.11
conda create -n tradebot python=3.11 -y

# Activar el entorno
conda activate tradebot
```

### 3️⃣ Instalar Dependencias

```bash
# Instalar paquetes necesarios
pip install pandas numpy matplotlib scipy scikit-learn

# O instalar desde requirements.txt (si existe)
pip install -r requirements.txt
```

**Paquetes instalados:**
- `pandas` - Manipulación de datos
- `numpy` - Cálculos numéricos
- `matplotlib` - Visualización
- `scipy` - Optimización
- `scikit-learn` - Machine learning

### 4️⃣ Verificar Instalación

```bash
# Verificar Python
python --version
# Debe mostrar: Python 3.11.x

# Verificar paquetes
python -c "import pandas; import numpy; import matplotlib; import scipy; import sklearn; print('✅ Todas las dependencias instaladas')"
```

---

## 🧪 Testear el Sistema

### Test 1: Modo PREDICT (Más Rápido)

```bash
# Analizar el mercado actual
python tradebot_consolidated.py --mode predict
```

**Salida esperada:**
```
======================================================================
TRADEBOT CONSOLIDADO v1.0
======================================================================
Estrategias activas: 5
ML habilitado: True
Capital inicial: €100,000
======================================================================

🎯 Ejecutando modo PREDICT...
✅ Datos cargados: 14,626 barras
   Período: 2024-04-05 14:16:00 a 2025-03-11 11:30:00
   Timeframe detectado: 5min

======================================================================
ANÁLISIS DEL MERCADO ACTUAL
======================================================================

⏰ Timestamp:        2025-03-11 11:30:00
💰 Precio Actual:    €22,764.64

🎯 RECOMENDACIÓN:     📈 LONG / 📉 SHORT / ➖ NEUTRAL
📊 Confianza:         XX.X% - 🟢 ALTA / 🟡 MEDIA / 🔴 BAJA
...
```

### Test 2: Modo BACKTEST (Test Completo)

```bash
# Ejecutar backtesting completo
python tradebot_consolidated.py --mode backtest
```

**Salida esperada:**
- Resumen de rendimiento en consola
- Archivo PNG con dashboard (en carpeta `results/`)
- Archivo CSV con trades (en carpeta `results/`)
- Archivo JSON con métricas (en carpeta `results/`)

### Test 3: Modo MONITOR (Opcional)

```bash
# Monitoreo continuo (actualiza cada 60 segundos)
python tradebot_consolidated.py --mode monitor

# Presiona Ctrl+C para detener
```

---

## 🔧 Opciones Avanzadas

### Usar Datos Custom

```bash
# Con tu propio archivo CSV
python tradebot_consolidated.py --mode predict --csv mi_data.csv

# Con capital diferente
python tradebot_consolidated.py --mode backtest --capital 50000
```

### Ajustar Riesgo

```bash
# Riesgo 2% por trade (más agresivo)
python tradebot_consolidated.py --mode backtest --risk 0.02

# Riesgo 1% por trade (más conservador)
python tradebot_consolidated.py --mode backtest --risk 0.01
```

### Deshabilitar ML

```bash
# Sin machine learning (más rápido)
python tradebot_consolidated.py --mode backtest --no-ml
```

---

## 📊 Verificar Resultados

Después de ejecutar el backtesting:

```bash
# Ver resultados generados
ls -la results/

# Abrir dashboard
# Windows:
start results/performance_dashboard.png

# macOS:
open results/performance_dashboard.png

# Linux:
xdg-open results/performance_dashboard.png

# Ver trades
cat results/trades_*.csv

# Ver métricas
cat results/metrics_*.json
```

---

## 🐛 Troubleshooting

### Problema 1: "ModuleNotFoundError: No module named 'pandas'"

**Solución:**
```bash
# Verificar que el entorno está activo
conda activate tradebot

# Reinstalar paquetes
pip install pandas numpy matplotlib scipy scikit-learn
```

### Problema 2: "FileNotFoundError: OHLC_data.csv"

**Solución:**
```bash
# Verificar que el archivo existe
ls -la OHLC_data.csv

# O especificar ruta completa
python tradebot_consolidated.py --mode predict --csv /ruta/completa/OHLC_data.csv
```

### Problema 3: Error al importar

```bash
# Limpiar cache de Python
find . -type d -name __pycache__ -exec rm -rf {} +
find . -type f -name "*.pyc" -delete

# Reinstalar paquetes
pip install --force-reinstall pandas numpy matplotlib scipy scikit-learn
```

### Problema 4: Error de permisos

```bash
# En Linux/macOS, dar permisos de ejecución
chmod +x tradebot_consolidated.py
```

### Problema 5: Gráficos no se muestran

**En servidor sin GUI:**
```python
# Editar tradebot_consolidated.py, línea ~30
# Cambiar backend de matplotlib
import matplotlib
matplotlib.use('Agg')  # Backend sin GUI
import matplotlib.pyplot as plt
```

---

## 🎯 Tests Rápidos

### Script de Test Completo

Crea un archivo `test_tradebot.sh`:

```bash
#!/bin/bash

echo "🧪 Testing TradeBot Consolidado"
echo "================================"

# Activar entorno
conda activate tradebot

# Test 1: Predict
echo "Test 1: Modo PREDICT..."
python tradebot_consolidated.py --mode predict
if [ $? -eq 0 ]; then
    echo "✅ Test PREDICT: PASSED"
else
    echo "❌ Test PREDICT: FAILED"
fi

# Test 2: Backtest
echo ""
echo "Test 2: Modo BACKTEST..."
python tradebot_consolidated.py --mode backtest --quiet
if [ $? -eq 0 ]; then
    echo "✅ Test BACKTEST: PASSED"
else
    echo "❌ Test BACKTEST: FAILED"
fi

# Verificar outputs
echo ""
echo "Test 3: Verificar outputs..."
if [ -f "results/performance_dashboard.png" ]; then
    echo "✅ Dashboard generado"
else
    echo "❌ Dashboard NO generado"
fi

if [ -f "results/trades_"*".csv" ]; then
    echo "✅ Archivo de trades generado"
else
    echo "❌ Archivo de trades NO generado"
fi

echo ""
echo "================================"
echo "✅ Testing completado!"
```

**Ejecutar:**
```bash
chmod +x test_tradebot.sh
./test_tradebot.sh
```

---

## 🐍 Test en Python Interactivo

```bash
# Abrir Python
conda activate tradebot
python
```

```python
# Test interactivo
from tradebot_consolidated import TradeBotConsolidated, TradingConfig

# Crear configuración
config = TradingConfig(
    csv_path="OHLC_data.csv",
    initial_capital=100000,
    verbose=True
)

# Crear bot
bot = TradeBotConsolidated(config)

# Test 1: Cargar datos
df = bot.data_loader.load_data()
print(f"✅ Datos cargados: {len(df)} barras")

# Test 2: Añadir features
df = bot.data_loader.add_features(df)
print(f"✅ Features añadidos: {len(df.columns)} columnas")

# Test 3: Generar señales
df_signals = bot.strategy_manager.generate_all_signals(df)
print(f"✅ Señales generadas")

# Test 4: Predicción
signal = bot.run_predict_mode()
print(f"✅ Predicción: {signal.signal_type.name} (confianza: {signal.confidence:.2%})")

# Test 5: Backtest
result = bot.run_backtest_mode()
print(f"✅ Backtest completado: {result['metrics']['num_trades']} trades")
```

---

## 📦 Estructura del Entorno

Después de la instalación, tu estructura debe verse así:

```
~/proyectos/tradebot/
├── tradebot_consolidated.py    # ⭐ Sistema principal
├── ibkr_connector.py            # 🔌 Conector IBKR
├── getOHLC.py                   # 📊 Captura de datos
├── OHLC_data.csv                # 💾 Datos históricos
├── README_CONSOLIDATED.md       # 📖 Documentación
├── QUICK_START.md               # 🚀 Guía rápida
├── SETUP_LOCAL.md               # 🐍 Esta guía
├── requirements.txt             # 📦 Dependencias
├── results/                     # 📁 Resultados (auto-generado)
│   ├── performance_dashboard.png
│   ├── trades_*.csv
│   ├── metrics_*.json
│   └── equity_*.csv
└── .gitignore
```

---

## 🎓 Entornos Conda - Cheat Sheet

```bash
# Activar entorno
conda activate tradebot

# Desactivar entorno
conda deactivate

# Listar entornos
conda env list

# Ver paquetes instalados
conda list
# o
pip list

# Actualizar paquetes
pip install --upgrade pandas numpy matplotlib scipy scikit-learn

# Eliminar entorno (si quieres empezar de cero)
conda deactivate
conda env remove -n tradebot

# Recrear entorno
conda create -n tradebot python=3.11 -y
conda activate tradebot
pip install pandas numpy matplotlib scipy scikit-learn
```

---

## ⚡ Tips de Performance

### 1. Usar Entorno Limpio

```bash
# Crear entorno solo con lo necesario
conda create -n tradebot_minimal python=3.11 pandas numpy matplotlib scipy scikit-learn -y
```

### 2. Cachear Datos

El sistema ya cachea features automáticamente. Para datos grandes:

```python
# En tradebot_consolidated.py
# Los features se calculan una vez y se reutilizan
```

### 3. Paralelizar (Futuro)

```bash
# Instalar joblib para paralelización
pip install joblib
```

---

## 🚀 Siguiente Paso: Integración con IBKR

Una vez que el sistema funciona en local:

```bash
# Instalar ib_insync
pip install ib_insync

# Verificar instalación
python -c "import ib_insync; print('✅ ib_insync instalado')"
```

Ver `ibkr_connector.py` para ejemplos de integración.

---

## 📝 Notas Importantes

1. **Entorno Virtual**: Siempre usa el entorno conda (`conda activate tradebot`)
2. **Datos**: Verifica que `OHLC_data.csv` existe antes de ejecutar
3. **Resultados**: Se guardan automáticamente en `results/`
4. **Memoria**: Para datasets grandes (>100k barras), considera usar Polars
5. **GPU**: Si tienes GPU NVIDIA, instala `cupy` para aceleración (opcional)

---

## ✅ Checklist de Verificación

Antes de considerar el setup completo:

- [ ] Entorno conda creado y activado
- [ ] Todas las dependencias instaladas sin errores
- [ ] `python tradebot_consolidated.py --mode predict` funciona
- [ ] `python tradebot_consolidated.py --mode backtest` funciona
- [ ] Dashboard PNG generado en `results/`
- [ ] CSV de trades generado en `results/`
- [ ] JSON de métricas generado en `results/`

---

## 🎉 ¡Listo!

Si todos los tests pasan, tu TradeBot Consolidado está funcionando correctamente en local.

**Próximos pasos:**
1. Ajustar parámetros según preferencias
2. Ejecutar backtests extensos
3. Validar con diferentes períodos
4. Considerar integración con IBKR

---

## 📞 Soporte

**Errores comunes:** Ver sección Troubleshooting arriba
**Documentación completa:** `README_CONSOLIDATED.md`
**Guía rápida:** `QUICK_START.md`

---

**TradeBot Consolidado v1.0** - Setup local completado! 🚀🐍
