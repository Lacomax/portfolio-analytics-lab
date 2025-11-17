# 🚀 Inicio Rápido - Interactive Brokers + FDAX

Guía paso a paso para conectar tu cuenta de paper trading con FDAX.

## 📋 Tu Configuración

**Cuenta de Paper Trading:**
- Usuario: `gelaaassen`
- Password: `gelaaassen0`
- Modo: Paper Trading
- Instrumento: FDAX (DAX Future)

---

## ⚙️ Paso 1: Instalar TWS o IB Gateway

### Opción A: TWS (Trader Workstation) - Recomendado para principiantes
1. Descargar desde: https://www.interactivebrokers.com/en/trading/tws.php
2. Instalar (Next, Next, Finish)
3. Ejecutar TWS

### Opción B: IB Gateway - Más ligero, solo API
1. Descargar desde: https://www.interactivebrokers.com/en/trading/ibgateway-stable.php
2. Instalar
3. Ejecutar Gateway

---

## 🔐 Paso 2: Login en TWS/Gateway

1. **Abrir TWS o Gateway**

2. **Hacer Login:**
   ```
   Usuario: gelaaassen
   Password: gelaaassen0
   ```

3. **Seleccionar modo: "Paper Trading"** (muy importante!)

4. **Aceptar** disclaimers si aparecen

---

## 🔧 Paso 3: Habilitar API

1. En TWS/Gateway, ir a:
   ```
   File → Global Configuration → API → Settings
   ```

2. **Habilitar:**
   - ✅ Enable ActiveX and Socket Clients
   - ✅ Allow connections from localhost only (127.0.0.1)

3. **Verificar puerto:**
   ```
   Socket Port: 7497  (para paper trading)
   ```
   Si estás en live (NO RECOMENDADO AÚN), sería 7496

4. **Click en "Apply" y luego "OK"**

5. **Reiniciar TWS/Gateway** si pide

---

## 📦 Paso 4: Instalar Dependencias Python

```bash
# En el directorio del proyecto
cd /home/user/tradebot

# Instalar todas las dependencias
pip install -r requirements.txt

# Verificar que ib-async está instalado
pip show ib-async
```

---

## ✅ Paso 5: Ejecutar Tests

### Test Automático Completo

```bash
python test_ib_fdax.py
```

Este script verificará automáticamente:
1. ✅ Conexión a IB
2. ✅ Información de cuenta
3. ✅ Contrato FDAX
4. ✅ Datos de mercado
5. ✅ Orden de prueba (con confirmación)
6. ✅ Datos históricos

**Ejemplo de output esperado:**
```
🚀 INICIANDO BATERÍA COMPLETA DE TESTS - FDAX PAPER TRADING
======================================================================

TEST 1: CONEXIÓN A INTERACTIVE BROKERS
======================================================================
📡 Conectando a 127.0.0.1:7497...
✅ CONEXIÓN EXITOSA!

TEST 2: INFORMACIÓN DE CUENTA
======================================================================
✅ Cuentas disponibles: ['DU123456']
📊 Usando cuenta: DU123456

💰 RESUMEN DE CUENTA:
   NetLiquidation              1000000.00 USD
   TotalCashValue              1000000.00 USD
   BuyingPower                 4000000.00 USD
   ...

📊 RESUMEN DE TESTS
======================================================================
   CONNECTION           ✅ PASS
   ACCOUNT              ✅ PASS
   CONTRACT             ✅ PASS
   MARKET_DATA          ✅ PASS
   ORDER                ✅ PASS
   HISTORICAL           ✅ PASS

RESULTADO FINAL: 6/6 tests pasados (100%)
🎉 ¡PERFECTO! Todo funciona correctamente con FDAX
```

---

## 🕐 Paso 6: Horarios de Trading

**IMPORTANTE:** FDAX solo tiene datos cuando el mercado está abierto.

### Horarios EUREX (DAX Future):
- **Lunes a Viernes:** 08:00 - 22:00 CET/CEST
- **Pre-trading:** 07:00 - 08:00 CET/CEST
- **Mercado cerrado:** Fines de semana y festivos

Si ejecutas tests fuera de horario:
- ✅ Conexión funcionará
- ✅ Cuenta funcionará
- ✅ Contrato funcionará
- ⚠️ Market data puede no tener datos
- ⚠️ Órdenes pueden ser rechazadas

---

## 🎯 Paso 7: Ejemplo de Uso Básico

### Ejemplo 1: Verificar Conexión Simple

```python
from ibkr import IBKRConnector

# Conectar
connector = IBKRConnector(
    host="127.0.0.1",
    port=7497,
    client_id=1
)

if connector.connect():
    print("✅ Conectado a IB!")

    # Ver resumen de cuenta
    account = connector.get_account_summary()
    print(f"Capital: ${account.net_liquidation:,.2f}")

    # Desconectar
    connector.disconnect()
```

### Ejemplo 2: Obtener Datos FDAX

```python
from ibkr import IBKRConnector, DataFeed
from ib_async import Contract

# Conectar
connector = IBKRConnector(host="127.0.0.1", port=7497)
connector.connect()

# Crear contrato FDAX
contract = Contract()
contract.symbol = "DAX"
contract.secType = "FUT"
contract.exchange = "EUREX"
contract.currency = "EUR"
contract.lastTradeDateOrContractMonth = "202412"

# Obtener datos
data_feed = DataFeed(connector.ib)
data_feed.subscribe(contract)

# Ver datos actuales
latest = data_feed.get_latest_data("DAX")
print(f"Precio actual FDAX: {latest['last']}")

connector.disconnect()
```

### Ejemplo 3: Paper Trading con Aprobación Manual

```python
from engine import TradingEngine, TradingConfig

# Configurar
config = TradingConfig(
    mode="paper",
    execution_mode="manual_approval",  # Requiere aprobación
    initial_capital=100000,
    ib_host="127.0.0.1",
    ib_port=7497,
    telegram_enabled=False,  # Habilitar cuando tengas bot configurado
    log_dir="logs"
)

# Crear engine
engine = TradingEngine(config)

# Ver estado
status = engine.get_status()
print(f"Estado: {status}")

# Iniciar (CTRL+C para detener)
# engine.start()
```

---

## ⚠️ Troubleshooting Común

### Error: "Connection refused" o "Connection failed"

**Problema:** No se puede conectar a IB

**Soluciones:**
1. ✅ Verifica que TWS/Gateway está ejecutándose
2. ✅ Verifica que has hecho login
3. ✅ Verifica que API está habilitada
4. ✅ Verifica puerto 7497 (paper) o 7496 (live)
5. ✅ Firewall: permite conexiones localhost

### Error: "No market data permissions"

**Problema:** No se reciben datos de mercado

**Soluciones:**
1. ✅ Verifica horario de trading (08:00-22:00 CET)
2. ✅ En paper trading, datos pueden ser delayed
3. ✅ Acepta "Market Data Subscriptions" en TWS

### Error: "Cannot qualify contract"

**Problema:** No se puede cualificar contrato FDAX

**Soluciones:**
1. ✅ Verifica fecha de vencimiento del contrato
2. ✅ Usa contrato más cercano (ej: 202412 para Dic 2024)
3. ✅ Verifica permisos de trading para FDAX
4. ✅ En TWS: Account → Trading Permissions

### Error: "Insufficient margin" al colocar orden

**Problema:** No hay margen suficiente

**Soluciones:**
1. ✅ En paper trading, verifica capital asignado
2. ✅ FDAX requiere ~€25,000 de margen por contrato
3. ✅ Reduce cantidad de contratos

---

## 📊 Datos de FDAX

### Características del Contrato:
- **Símbolo:** DAX (o FDAX en algunas plataformas)
- **Exchange:** EUREX
- **Currency:** EUR
- **Contract Size:** €25 × DAX Index
- **Tick Size:** 0.5 points = €12.50
- **Vencimientos:** Mar, Jun, Sep, Dec (quarterly)

### Ejemplo de Valores:
```
DAX Index = 18,500
1 Contrato FDAX = €25 × 18,500 = €462,500
Margen típico ≈ €25,000 (5-6%)
Movimiento 10 puntos = €250
```

---

## 🚀 Siguiente Paso: Backtesting

Una vez que hayas verificado que todo funciona:

```bash
# 1. Backtest básico
python examples/example_1_simple_backtest.py

# 2. Optimización
python examples/example_2_optimization.py

# 3. Walk-forward validation
# ... (ver examples/README.md)
```

---

## 📱 Configurar Telegram (Opcional)

Si quieres recibir notificaciones:

1. **Crear bot:**
   - Buscar @BotFather en Telegram
   - `/newbot` y seguir instrucciones
   - Guardar token

2. **Obtener chat_id:**
   - Enviar mensaje a tu bot
   - Visitar: `https://api.telegram.org/bot<TOKEN>/getUpdates`
   - Copiar tu chat_id

3. **Configurar en .env:**
   ```
   TELEGRAM_BOT_TOKEN=tu_token_aqui
   TELEGRAM_CHAT_ID=tu_chat_id_aqui
   ```

---

## ✅ Checklist Final

Antes de paper trading:

- [ ] TWS/Gateway ejecutándose
- [ ] Login con gelaaassen
- [ ] API habilitada (puerto 7497)
- [ ] Tests pasados (python test_ib_fdax.py)
- [ ] Horario de mercado verificado
- [ ] Backtest completado
- [ ] Parámetros optimizados
- [ ] Walk-forward validation OK
- [ ] Risk management configurado

---

## 🎓 Recursos Adicionales

- **IB API Docs:** https://interactivebrokers.github.io/tws-api/
- **ib_async Docs:** https://ib-insync.readthedocs.io/
- **EUREX FDAX:** https://www.eurex.com/ex-en/markets/idx/dax/DAX-Futures-174618

---

## 📞 Soporte

Si tienes problemas:
1. Ejecuta `python test_ib_fdax.py` y revisa errores
2. Verifica logs en `logs/` directory
3. Consulta documentación de cada módulo
4. Crea issue en GitHub con logs

---

**¡Listo para empezar! 🚀**

Recuerda: **SIEMPRE** testea extensivamente en paper trading antes de considerar live trading.
