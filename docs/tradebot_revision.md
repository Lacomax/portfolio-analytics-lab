# 🔍 Revisión Completa del TradeBot

## 1. 🗑️ Eliminación de Portfolios AGGRESSIVE y REDDIT

### Análisis previo (antes de eliminar):
- [ ] Extraer **todas las estadísticas históricas** de ambos portfolios
- [ ] Identificar trades donde superaron a otros portfolios: ¿qué condiciones de mercado? ¿qué activos? ¿qué timeframes?
- [ ] Analizar si alguna ventaja es replicable en otros portfolios (ej: un filtro específico, un tipo de activo)

### Eliminación completa de:
- [ ] Código del tradebot (lógica, configuración)
- [ ] Documentación
- [ ] Comandos y mensajes de Telegram
- [ ] Daemons y cronjobs asociados
- [ ] Base de datos (tablas, registros históricos - ¿archivar antes?)

---

## 2. 📊 Estadísticas de Tiempo por Trade

Generar métricas de **duración promedio**:
| Tipo de Trade | Tiempo Promedio | Min | Max | Mediana |
|---------------|-----------------|-----|-----|---------|
| Ganadora (Win) | ? | ? | ? | ? |
| Perdedora (Loss) | ? | ? | ? | ? |
| Break-Even (BE) | ? | ? | ? | ? |
| **Global** | ? | ? | ? | ? |

- [ ] Desglosar por portfolio, activo (crypto/stock), y dirección (long/short)

---

## 3. 📱 Mejoras en Telegram

### 3.1 Comando `/status`
- [ ] ¿Qué representa la línea **"heat"**? Documentar o renombrar
- [ ] Evaluar qué estadísticas son más útiles: 
  - Win rate actual
  - PnL del día/semana
  - Posiciones abiertas vs. máximo permitido
  - Drawdown actual

### 3.2 Comando `/signals` - Mejoras

#### 3.2.1 Contador de símbolos escaneados
- [ ] Mostrar **cuántos símbolos se escanearon** en el último scan
- [ ] Este número debe ser **dinámico** según estado del mercado:
  - Mercado abierto → todos los símbolos activos
  - Pre-market/Lunch → símbolos activos (sin ejecutar trades)
  - Mercado cerrado/Fin de semana → **no se muestra** (filtrado en query a Yahoo)

#### 3.2.2 Mostrar señales en estados WAIT (Pre-market / Lunch)
- [ ] **Mostrar señales entrantes** aunque el bot no esté ejecutando trades
- [ ] Marcar visualmente que son señales "en espera":
```
🟡 PRE-MARKET (señales pendientes, no ejecutando)

🇪🇺 EUROPE (3) opens in 25m
├─ 🔸 SAP: LONG signal @ 185.20 (waiting)
├─ 🔸 ASML: LONG signal @ 890.50 (waiting)
└─ 🔸 SIE: SHORT signal @ 175.80 (waiting)
```

- [ ] Útil para:
  - Ver qué trades podrían ejecutarse al abrir
  - Preparar capital/posiciones
  - Validar que el sistema está funcionando

#### 3.2.3 Estado del mercado en título
Formato: `MERCADO (señales) próxima_acción en tiempo`

**Ejemplos en horario normal:**
```
📡 Últimas Señales (scan: 847 símbolos)

🇪🇺 EUROPE (5) closes in 1h 2m
├─ DAX: LONG signal @ 18,450
├─ SAP: Entry triggered
└─ ...

🇺🇸 USA (12) lunch ends in 15m
├─ 🔸 AAPL: LONG signal @ 182.30 (waiting)
├─ 🔸 NVDA: SHORT signal @ 875.00 (waiting)
└─ ...

🪙 CRYPTO (3) 24/7
├─ BTC: SHORT signal active
└─ ...
```

**Estados posibles y acciones:**

| Estado | Mensaje | ¿Muestra señales? | ¿Ejecuta trades? |
|--------|---------|-------------------|------------------|
| Mercado abierto | `closes in Xh Xm` | ✅ Sí | ✅ Sí |
| Pre-market | `opens in Xh Xm` | ✅ Sí (waiting) | ❌ No |
| Lunch/Pausa | `resumes in Xm` | ✅ Sí (waiting) | ❌ No |
| Post-market | `opens in Xh Xm` | ✅ Sí (waiting) | ❌ No |
| Cerrado/Finde | N/A | ❌ No (filtrado en query) | ❌ No |
| Crypto | `24/7` | ✅ Sí | ✅ Sí |

#### 3.2.4 Nota sobre filtrado
- [ ] Verificar que la query a Yahoo **filtra correctamente** mercados cerrados
- [ ] No deberíamos ver nunca `EUROPE (0) closed` porque esos símbolos no deberían llegar

### 3.3 Mensajes de EXIT por EOD
**Problemas actuales:**
1. Hora de cierre incorrecta (asume Munich en vez de timezone del mercado)
2. Mensaje redundante ("EOD", "cierre", etc.)

**Solución:**
- [ ] Usar timezone correcta del mercado (NYSE: ET, DAX: CET)
- [ ] Simplificar mensaje: `"EXIT {SYMBOL} | EOD 16:00 ET | PnL: +$XX"`

### 3.4 Nueva tabla de evolución diaria
```
📈 Evolución Últimos 7 Días
┌────────┬────────┬────────┬─────┬──────┬───────┬────────┐
│ Fecha  │  PnL   │ WinRate│Wins │Losses│Trades │ Tipo   │
├────────┼────────┼────────┼─────┼──────┼───────┼────────┤
│ 21-Ene │ +$120  │  67%   │  4  │  2   │  6    │ 5S/1C  │
│ 20-Ene │ -$45   │  40%   │  2  │  3   │  5    │ 4S/1C  │
│ ...    │        │        │     │      │       │        │
└────────┴────────┴────────┴─────┴──────┴───────┴────────┘
S=Stocks, C=Crypto
```

---

## 4. 🔧 Análisis Técnico - Librerías

### Pregunta: ¿TA-Lib vs. implementación propia?

- [ ] Listar indicadores actualmente usados
- [ ] Comparar precisión numérica (TA-Lib vs. custom)
- [ ] Evaluar performance/velocidad de cálculo
- [ ] **Recomendación**: Si los custom funcionan bien y no hay bugs, mantenerlos (menos dependencias)

---

## 5. 🪙 Gestión de Crypto: Límites Dinámicos

### Nueva regla:
| Período | Máx. Posiciones Crypto |
|---------|------------------------|
| Lunes-Viernes (mercados abiertos) | **2** |
| Fin de semana (sábado-domingo) | **Máximo disponible** |

### Análisis requerido:
- [ ] Estadísticas de trades cerrados en **fin de semana**
- [ ] Comparativa de rentabilidad: **Crypto vs. Stocks**
  - PnL promedio por trade
  - Contribución al 0.3% de media diaria
- [ ] Impacto del **bajo volumen** de fin de semana en crypto
- [ ] **Coste de oportunidad**: ¿El beneficio de crypto en 48h supera la rotación rápida de stocks el lunes?

---

## 6. 📋 Base de Símbolos

- [ ] ¿Existen **Futures o Índices** (ej: DAX, ES, NQ) en la base de señales?
- [ ] Si sí: ¿están activos? ¿generan trades?
- [ ] Si no: ¿tiene sentido añadirlos?

---

## 7. 🔺 Pyramiding

### Preguntas:
- [ ] ¿Usamos pyramiding actualmente?
- [ ] Si no: ¿tiene sentido implementarlo?

### Validación requerida:
- [ ] Ejecutar **backtests** con y sin pyramiding
- [ ] Comparar: PnL total, drawdown máximo, Sharpe ratio
- [ ] Definir reglas: ¿cuántas adiciones? ¿en qué condiciones?

---

## 8. ⏱️ Pre-cálculo de Señales en Estado WAIT

### Concepto:
Generar señales **sin ejecutar** cuando el mercado está abierto pero el bot está en WAIT, para tener el cálculo listo al momento de activar.

### Ventajas:
- Eliminar espera de 5 min hasta el siguiente scan
- Entrada más rápida = mejor precio de ejecución

### Consideraciones:
- [ ] ¿La señal puede "envejecer" y perder validez?
- [ ] ¿Cómo marcar señales pre-calculadas vs. ejecutables?
- [ ] Implementar cola de señales pendientes

---

## 9. 📈 Análisis Crypto vs. Stocks

| Métrica | Stocks | Crypto | Ganador |
|---------|--------|--------|---------|
| PnL promedio/trade | ? | ? | ? |
| Win rate | ? | ? | ? |
| Tiempo promedio en trade | ? | ? | ? |
| Contribución al 0.3% diario | ? | ? | ? |
| Rentabilidad fin de semana | N/A | ? | ? |
| Slippage promedio | ? | ? | ? |

---

## 10. ❄️ Cooldown Inteligente

### Regla actual (a revisar):
- [ ] ¿Cómo funciona el cooldown actualmente? Documentar

### Nueva regla propuesta:
**Activar cooldown SOLO si:**
- ✅ **3 o más trades perdedores consecutivos**
- ✅ Cada pérdida debe ser **> -$3** (en valor absoluto)
- ❌ **Break-evens NO cuentan** como pérdida
- ❌ Pérdidas pequeñas (≤ -$3) NO cuentan

### Lógica:
```
consecutiveLosses = 0

para cada trade cerrado (más reciente primero):
    si PnL < -$3:
        consecutiveLosses++
    si PnL >= -$3 (incluye BE y pequeñas pérdidas):
        consecutiveLosses = 0  # resetear contador
    
    si consecutiveLosses >= 3:
        activar_cooldown()
        break
```

### Ejemplos:

| Secuencia de trades | ¿Cooldown? | Razón |
|---------------------|------------|-------|
| -$5, -$4, -$6 | ✅ Sí | 3 pérdidas > -$3 seguidas |
| -$5, -$1, -$4, -$6 | ❌ No | -$1 rompe la racha |
| -$5, BE, -$4, -$6 | ❌ No | BE rompe la racha |
| -$2, -$2, -$2 | ❌ No | Ninguna > -$3 |
| -$5, -$4, BE, -$6, -$7, -$8 | ✅ Sí | Últimas 3 son > -$3 |

### Configuración sugerida (parametrizable):
```yaml
cooldown:
  enabled: true
  consecutive_losses_threshold: 3    # número de pérdidas seguidas
  min_loss_dollars: -3.0             # pérdidas menores no cuentan
  cooldown_duration_minutes: 30      # duración del cooldown
  exclude_breakeven: true            # BE no cuenta como pérdida
  breakeven_range: [-0.5, 0.5]       # rango en $ para considerar BE
```

### Consideraciones:
- [ ] ¿El cooldown aplica por **portfolio** o **global**?
- [ ] ¿El cooldown aplica por **mercado** (EU/US/Crypto)?
- [ ] ¿Notificar en Telegram cuando se activa/desactiva cooldown?
- [ ] ¿Mostrar contador de "strikes" en `/status`? Ej: `⚠️ Losses: 2/3`

---

## 📋 Orden de Prioridad Sugerido

| Prioridad | Tarea | Impacto |
|-----------|-------|---------|
| 🔴 Alta | Análisis portfolios AGGRESSIVE/REDDIT antes de eliminar | Evitar perder insights |
| 🔴 Alta | Estadísticas Crypto vs. Stocks | Informa decisiones de límites |
| 🔴 Alta | Cooldown inteligente | Protección contra rachas perdedoras |
| 🟡 Media | Fix mensajes Telegram (EOD timezone) | UX / Claridad |
| 🟡 Media | Implementar límites dinámicos crypto | Optimización capital |
| 🟡 Media | Pre-cálculo de señales en WAIT | Mejor ejecución |
| 🟡 Media | Mejoras comando `/signals` | UX / Visibilidad |
| 🟢 Baja | Tabla de evolución diaria en Telegram | Nice to have |
| 🟢 Baja | Evaluación TA-Lib vs. custom | Optimización técnica |
| 🟢 Baja | Análisis de Pyramiding | Feature nueva |
| 🟢 Baja | Revisar base de símbolos (Futures/Índices) | Expansión |

---

## 📝 Notas para Claude Code

1. **Antes de modificar código**: Siempre hacer backup o commit
2. **Tests**: Ejecutar backtests después de cada cambio significativo
3. **Documentar**: Actualizar README/docs con cada cambio
4. **Telegram**: Testear en entorno de desarrollo antes de producción
5. **Base de datos**: No eliminar datos históricos sin archivar primero
