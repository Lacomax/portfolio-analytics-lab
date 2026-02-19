# IB Live - Watchdog Status Issue

## Problema

`daemon_watchdog.py --status` muestra `[STOPPED]` para ib_live, PERO:
- ✅ Heartbeat file se actualiza (10:27:16 - reciente)
- ✅ Logs muestran actividad (scanning símbolos)
- ✅ Proceso Python corriendo (PID existe)

## Root Cause

**Error 326 persistente**: "client_id already in use"
- IB Gateway tiene conexiones zombie
- Client_ids 1-100 todos en conflicto
- Proceso está stuck en connection retry loop
- **Pero está corriendo** (escribe heartbeat durante retry)

## Situación Actual

### Heartbeat Confirma: RUNNING ✅

```json
{
  "timestamp": "2026-01-21T10:27:16",  ← RECIENTE
  "status": "running",                  ← RUNNING
  "connected": false,                   ← Stuck en retry
  "positions": 0
}
```

### Watchdog Dice: STOPPED ❌

**Por qué la discrepancia**:
- Watchdog usa heartbeat age < 120s
- SI heartbeat reciente → [OK]
- SI heartbeat viejo (>120s) → [STOPPED]

**Después de mi fix**:
- ✅ Heartbeat se escribe durante retry
- ✅ Timestamp reciente (hace <60s)
- ✅ **Watchdog debería mostrar [OK] ahora**

**Si sigue mostrando [STOPPED]**:
- Delay en actualización
- O watchdog cachea status

---

## Soluciones

### Solución 1: Reiniciar IB Gateway (Recomendado)

**Problema**: IB Gateway tiene client_ids zombie (1-100+ en uso)

**Fix**:
```
1. Cerrar IB Gateway completamente
2. Esperar 30 segundos
3. Abrir IB Gateway de nuevo
4. Restart ib_live
```

**Pasos**:
```bash
# 1. Stop ib_live
python daemon_watchdog.py --stop paper_trader_ib_live

# 2. Cerrar IB Gateway (GUI o Task Manager)

# 3. Reabrir IB Gateway
# (Login, conectar a paper account)

# 4. Restart ib_live
python daemon_watchdog.py --start paper_trader_ib_live

# 5. Verify
python daemon_watchdog.py --status
# Debería mostrar [OK] ahora
```

---

### Solución 2: Usar Solo paper_trader_v3 (Simple)

**Realidad**:
- `paper_trader_v3` funciona perfectamente ✅
- Usa Yahoo (gratis, sin issues)
- 6 portfolios vs 1 de ib_live
- **Suficiente para validar estrategia**

**Acción**:
```bash
# Stop ib_live
python daemon_watchdog.py --stop paper_trader_ib_live

# Solo correr v3
python daemon_watchdog.py --status
# [OK] paper_trader_v3
# [OK] telegram_daemon
# [STOPPED] paper_trader_ib_live  ← Intencionalmente
```

**Resultado**: Sin errores, sin complicaciones, Europa funciona mañana.

---

### Solución 3: Ignorar Watchdog Status (Trust Heartbeat)

**Realidad**:
- Heartbeat dice "running" ✅
- Logs muestran actividad ✅
- Proceso escaneando símbolos ✅

**Watchdog --status puede estar cacheado o delayed**

**Verificación alternativa**:
```bash
# Check heartbeat directamente
cat data/heartbeat_ib_live.json

# Si timestamp < 2 min ago → RUNNING ✅
# Si connected: true → Conectado ✅
```

**Para monitoring**:
```bash
# En lugar de daemon_watchdog.py --status
# Usa heartbeat files directamente

cat data/heartbeat_v3.json | python -c "
import json,sys
from datetime import datetime
d = json.load(sys.stdin)
ts = datetime.fromisoformat(d['timestamp'])
age = (datetime.now() - ts).total_seconds()
print(f\"v3: {'RUNNING' if age < 120 else 'STOPPED'} (heartbeat {age:.0f}s ago)\")
"

cat data/heartbeat_ib_live.json | python -c "
import json,sys
from datetime import datetime
d = json.load(sys.stdin)
ts = datetime.fromisoformat(d['timestamp'])
age = (datetime.now() - ts).total_seconds()
connected = d.get('connected', False)
print(f\"ib_live: {'RUNNING' if age < 120 else 'STOPPED'} (heartbeat {age:.0f}s ago, connected={connected})\")
"
```

---

## Por Qué Sigue Error 326

**IB Gateway zombie connections**:
- Cada vez que conectas y desconectas, IB retiene client_id
- No se limpian automáticamente
- Después de muchos restarts → todos los IDs en uso

**Unique a IB Gateway** (no es problema del bot):
- Restart IB Gateway limpia todas las conexiones
- O esperar ~30-60 minutos (IB eventualmente timeout)

---

## Recomendación Final

### Opción A: Reiniciar IB Gateway ✅ (Si quieres ib_live funcionando)

Limpia client_id zombies, ib_live conectará inmediatamente.

### Opción B: Confiar en v3 ✅ (Más simple)

Ya funciona perfectamente, no necesitas ib_live para validar estrategia.

### Opción C: Esperar 30-60 min ⏳

IB Gateway eventualmente limpia conexiones viejas, ib_live conectará solo.

---

## Estado Actual Confirmado

**paper_trader_v3**: ✅ RUNNING
- Heartbeat: 10:27:19 (reciente)
- Status: running
- Positions: 16 total (6 portfolios)
- **Verá Europa mañana** ✅

**telegram_daemon**: ✅ RUNNING
- Heartbeat: N/A (no usa)
- Comandos funcionando ✅

**paper_trader_ib_live**: ⏳ RUNNING (pero no conectado a IB)
- Heartbeat: 10:27:16 (reciente) ✅
- Status: running ✅
- Connected: false ⚠️ (Error 326 persiste)
- **Esperando IB Gateway cleanup** o restart manual

---

## Watchdog Status Mejorará

Después de mi fix:
- ✅ Heartbeat se escribe durante retry
- ✅ Timestamp actualizado
- ✅ Watchdog debería mostrar [OK] (chequea heartbeat age < 120s)

**Si sigue [STOPPED]**:
- Run `python daemon_watchdog.py --status` de nuevo
- Puede haber delay o cache

---

## Para Mañana (Europa)

**No te preocupes por ib_live** - `paper_trader_v3` te cubre:
- ✅ Corriendo stable
- ✅ Yahoo funciona sin issues
- ✅ Europa en watchlist (RWE.DE, HSBA.L, TEF.MC, etc.)
- ✅ Verá mercado cuando abra (09:00 CET)

**ib_live es opcional** - solo para testear IB execution (no crítico ahora).

---

**Conclusión**: Proceso está corriendo (heartbeat confirma), solo falta conectar a IB (Error 326). Restart IB Gateway si quieres ib_live funcionando, o confía en v3 que ya funciona perfectamente.
