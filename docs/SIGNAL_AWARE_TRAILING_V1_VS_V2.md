# Signal-Aware Trailing - V1 vs V2 Explained

## Overview

Hay **dos versiones** de Signal-Aware Trailing con **lógica opuesta**:

- **V1 (RESET)**: Si trailing hit → Chequea señal → Si **favorable**, RESET stop
- **V2 (HOLD)**: Si trailing hit → Chequea señal → Si **NO opuesta**, HOLD posición

**Actualmente**: V2 está **DISABLED**, V1 está **ENABLED**

Pero según tu mensaje de Telegram, parece que V2 se activó para 005380.KS (HYBRID). Déjame explicar cómo funciona cada una.

---

## V1: Signal-Aware Trailing RESET (Agresivo)

### Lógica

```
Trailing stop hit
  ↓
¿Señal actual todavía favorable?
  ├─ SÍ (score alto, dirección correcta)
  │   ↓
  │   RESET trailing stop
  │   Continuar posición
  │   Resets: 1/2
  │
  └─ NO (señal débil o neutral)
      ↓
      EXIT normalmente
      Cerrar posición
```

### Ejemplo V1 (Posición LONG en BTC-USD)

**Situación**:
- Posición LONG @ $42,500
- Trailing stop @ $42,000
- Precio baja a $42,000 → **Trailing hit!**

**V1 Chequea**:
```python
# Genera señal fresca
signal = get_current_signal('BTC-USD')

# ¿Señal todavía LONG?
if signal.direction == 'long' and signal.score >= 20:
    # SÍ - Señal sigue siendo LONG con score 35
    # ✅ RESET stop de $42,000 → $41,500 (nuevo trailing)
    # Continúa holding
    return True  # Don't exit
else:
    # NO - Señal neutral (score 8) o SHORT
    # ❌ EXIT normalmente
    return False  # Exit position
```

**Parámetros V1**:
```yaml
signal_aware_trailing:
  enabled: true
  max_resets_per_position: 2      # Máximo 2 veces
  cooldown_minutes: 30            # Mínimo 30 min entre resets
  min_score_for_reset: 20         # Score mínimo para permitir reset
```

---

## V2: Signal-Aware Trailing HOLD (Defensivo)

### Lógica (INVERSA)

```
Trailing stop hit
  ↓
¿Hay señal OPUESTA clara?
  ├─ SÍ (señal SHORT fuerte con score < -25)
  │   ↓
  │   EXIT inmediatamente
  │   Cerrar posición
  │
  └─ NO (no hay señal opuesta fuerte)
      ↓
      HOLD posición
      Ignorar trailing hit
      Holds: 1/3
```

### Diferencia Clave: "OPPOSING Signal"

**Para posición LONG**:
- ✅ **HOLD** si: score > -25 (no hay SHORT fuerte)
- ❌ **EXIT** si: score <= -25 (SHORT confirmado)

**Para posición SHORT**:
- ✅ **HOLD** si: score < +25 (no hay LONG fuerte)
- ❌ **EXIT** si: score >= +25 (LONG confirmado)

### Ejemplo V2 (Tu Caso: 005380.KS SHORT)

**Situación**:
- Posición SHORT @ precio X
- Trailing stop hit
- Score actual: **-7.22** (ligeramente bearish, pero no fuerte)

**V2 Lógica**:
```python
# Posición SHORT - ¿Hay señal LONG opuesta?
min_opposing = 25  # Threshold para señal opuesta

if score >= 25:  # ¿Score LONG fuerte?
    # SÍ - Hay señal LONG clara
    # ❌ EXIT: Señal opuesta confirmada
    return False
else:
    # NO - Score -7.22 (no es LONG fuerte)
    # ✅ HOLD: No hay señal opuesta clara
    # Mensaje: "No opposing signal - keeping position"
    # Holds: 1/3
    return True
```

**En tu caso**:
- Score: -7.22 (ligeramente bearish)
- -7.22 < +25 → **NO hay señal LONG opuesta**
- V2 decide: **HOLD** (ignorar trailing stop hit)
- Contador: Holds 1/3

**Parámetros V2**:
```yaml
signal_aware_trailing_v2:
  enabled: false  # Debería estar disabled
  max_holds_per_position: 3       # Máximo 3 veces
  cooldown_minutes: 30            # Mínimo 30 min entre holds
  min_opposing_score: 25          # Score para considerar "opposing"
```

---

## V1 vs V2: Comparación Directa

### V1 (RESET - Agresivo)

| Aspecto | Comportamiento |
|---------|----------------|
| **Filosofía** | "Si señal sigue buena, dame otra oportunidad" |
| **Chequea** | Señal favorable en **misma dirección** |
| **Threshold** | Score >= 20 (relativamente bajo) |
| **Acción** | **RESET** trailing stop (mueve stop más cerca) |
| **Límite** | max_resets_per_position: 2 |
| **Ventaja** | Extiende winners durante pullbacks |
| **Desventaja** | Puede prolongar losing trades |

### V2 (HOLD - Defensivo)

| Aspecto | Comportamiento |
|---------|----------------|
| **Filosofía** | "Solo sal si hay señal OPUESTA clara" |
| **Chequea** | Señal opuesta en **dirección contraria** |
| **Threshold** | Score <= -25 o >= +25 (más alto) |
| **Acción** | **HOLD** posición (ignora trailing hit) |
| **Límite** | max_holds_per_position: 3 |
| **Ventaja** | Evita exits prematuros en laterales |
| **Desventaja** | Puede dar back más profit |

---

## Ejemplo Completo: BTC-USD LONG

### Escenario

- Posición: LONG @ $42,500
- Stop original: $41,000 (2x ATR)
- Trailing stop: $42,000 (movió con precio)
- Precio actual: $42,000 (**trailing hit!**)

### V1 Response

```
1. Trailing hit detectado
2. Generar señal fresca para BTC-USD
3. Resultado: LONG, score 35, GOOD quality

Chequeo V1:
  ✓ Señal LONG (matches posición)
  ✓ Score 35 >= 20 (min threshold)
  ✓ Quality GOOD (acceptable)
  ✓ Resets 0 < 2 (puede resetear)
  ✓ Cooldown OK (30 min desde último reset)

Decisión: ✅ RESET
  Nuevo stop: $41,500 (recalculado trailing)
  Mensaje: "🔄 TRAILING RESET"
  Continúa holding
```

### V2 Response (Para el Mismo Escenario)

```
1. Trailing hit detectado
2. Generar señal fresca para BTC-USD
3. Resultado: LONG, score 35, GOOD quality

Chequeo V2:
  Posición: LONG
  ¿Hay señal SHORT opuesta?
    Score 35 >= 25? NO (es positivo, no negativo)
    NO hay señal SHORT fuerte

Decisión: ✅ HOLD
  Stop NO se mueve (queda en $42,000)
  Mensaje: "⏸️ TRAILING HOLD (V2)"
  Mensaje: "No opposing signal - keeping position"
  Score: 35
  Holds: 1/3
```

---

## Tu Caso: 005380.KS SHORT (V2)

### Lo Que Pasó

```
Symbol: 005380.KS
Portfolio: HYBRID
Direction: SHORT
Trailing stop: HIT

Signal check:
  Score: -7.22 (ligeramente bearish)

V2 Logic para SHORT:
  ¿Hay señal LONG opuesta?
  if score >= 25:  # ¿LONG fuerte?
      EXIT
  else:
      HOLD

  -7.22 >= 25? → NO

Decisión: HOLD
  Razón: "No opposing signal"
  Score: -7.22 (sigue bearish, aunque débil)
  Holds: 1/3 (primera vez)
```

**Interpretación**:
- V2 mantiene tu posición SHORT porque no hay señal LONG clara (score -7.22, no +25)
- Incluso aunque el trailing stop fue hit
- Es **defensivo**: Solo sale si señal opuesta **confirmada**

---

## ¿Por Qué V2 se Activó si está Disabled?

**Pregunta importante**: Config dice `enabled: false` pero recibiste mensaje V2.

**Posibles causas**:

1. **Config reload pendiente**:
```bash
# Verifica config actual
grep "signal_aware_trailing_v2" -A 5 config.yaml
```

2. **Hot-reload activado**:
- ConfigWatcher puede haber recargado config
- V2 se habilitó dinámicamente

3. **State file override**:
- Posición cargada tiene `trailing_holds` counter
- V2 logic aplica si field existe

**Verificar**:
```bash
# Check config actual en memoria
cat data/paper_trading_v3.json | python -c "
import json, sys
state = json.load(sys.stdin)
hybrid = state['hybrid']['position_details']
for p in hybrid:
    if p['symbol'] == '005380.KS':
        print(f\"Trailing holds: {p.get('trailing_holds', 0)}\")
        print(f\"Last reset time: {p.get('last_reset_time')}\")
"
```

---

## Configuración Actual

### En config.yaml

```yaml
# V1: ENABLED (líneas 251-258)
signal_aware_trailing:
  enabled: true                    # ✅ V1 activo
  portfolios: [hybrid, smart, carver]
  max_resets_per_position: 2
  cooldown_minutes: 30
  min_score_for_reset: 20

# V2: DISABLED (líneas 260-267)
signal_aware_trailing_v2:
  enabled: false                   # ❌ V2 debería estar disabled
  portfolios: [hybrid, smart, carver]
  max_holds_per_position: 3
  cooldown_minutes: 30
  min_opposing_score: 25
```

**Si V2 está activo**, una de dos:
1. Config fue modificado (enabled: true)
2. Hot-reload cambió el valor
3. Hay un bug en precedencia V1/V2

---

## Cuál es Mejor: V1 o V2?

### V1 (RESET) - Para Mercados Trending

**Mejor cuando**:
- Mercados con tendencias fuertes
- Pullbacks temporales son normales
- Quieres maximizar P&L en winners

**Ejemplo**:
- BTC sube de $40k → $50k
- Pullback a $48k (trailing hit)
- Señal sigue LONG → V1 resetea stop
- BTC continúa a $55k ✅

**Riesgo**:
- Puede resetear en reversión real
- Da demasiadas oportunidades a losing trades

---

### V2 (HOLD) - Para Mercados Laterales

**Mejor cuando**:
- Mercados choppy/ranging
- Whipsaws frecuentes
- Quieres evitar exits prematuros

**Ejemplo**:
- BTC rango $40k-$42k
- Trailing hit en $41k
- No hay señal SHORT clara (score 5) → V2 holds
- BTC rebota a $42k ✅

**Riesgo**:
- Puede dar back mucho profit
- Ignora trailing hits incluso en reversiones moderadas

---

## Recomendación

### Para Tu Caso (005380.KS SHORT)

**Tu mensaje**:
```
⏸️ TRAILING HOLD (V2)
005380.KS [HYBRID]
No opposing signal - keeping position
Score: -7.22
Holds: 1/3
```

**Interpretación**:
- V2 mantuvo tu SHORT porque score -7.22 (no hay LONG opuesto fuerte)
- Esto es **defensivo** - evita salir en fluctuación pequeña
- Todavía tienes 2 holds más disponibles (1/3 usado)

**¿Es correcto?**:
- **Depende del contexto del mercado**
- Si 005380.KS está en rango lateral → V2 puede ser mejor
- Si está en reversión real → V1 hubiera salido (más seguro)

---

### Para Decidir V1 vs V2

**Usa V1 si**:
- Tradeas trending markets (crypto, momentum stocks)
- Quieres maximizar winners durante pullbacks
- Aceptas riesgo de prolongar losers

**Usa V2 si**:
- Tradeas ranging/choppy markets
- Quieres evitar whipsaws
- Prefieres protección contra exits prematuros

**Recomendación General**:
- **V1 para crypto** (trending markets) ✅
- **V2 para stocks** (más choppy)
- **O usar V1 por defecto** (más testing community)

---

## Cómo Verificar Cuál Está Activo

```bash
# 1. Check config.yaml
grep -A 1 "signal_aware_trailing:" config.yaml
grep -A 1 "signal_aware_trailing_v2:" config.yaml

# 2. Check logs
tail -50 logs/paper_trader_v3.log | grep "V1\|V2"

# 3. Check decision log
grep "TRAILING" data/v3_decisions.jsonl | tail -5
```

**Expected outputs**:
- V1 activo: `"type":"TRAILING_RESET"`
- V2 activo: `"type":"TRAILING_HOLD_V2"`

---

## Cómo Cambiar Entre V1 y V2

### Activar Solo V1 (Recomendado - Default)

```yaml
# config.yaml
signal_aware_trailing:
  enabled: true   # ✅ V1 ON

signal_aware_trailing_v2:
  enabled: false  # ❌ V2 OFF
```

### Activar Solo V2 (Experimental)

```yaml
# config.yaml
signal_aware_trailing:
  enabled: false  # ❌ V1 OFF

signal_aware_trailing_v2:
  enabled: true   # ✅ V2 ON
```

### Desactivar Ambos (Trailing Puro)

```yaml
# config.yaml
signal_aware_trailing:
  enabled: false

signal_aware_trailing_v2:
  enabled: false
```

**Después de cambiar**:
```bash
# Restart para aplicar
python daemon_watchdog.py --restart-all

# Verificar
tail -20 logs/paper_trader_v3.log | grep "Signal-aware"
```

---

## Parametric Test Results (Pendiente)

**Test E**: V1 performance
**Test F**: V2 performance

**Cuando completen**:
- Comparar WR: V1 vs V2 vs None
- Comparar P&L: V1 vs V2 vs None
- Decidir cuál usar basado en datos

**Hipótesis**:
- **V1**: Mayor P&L (extiende winners)
- **V2**: Mayor WR (evita exits prematuros)

---

## Debugging: Por Qué V2 se Activó

Si config dice `enabled: false` pero V2 está activo:

### Check 1: Config File

```bash
grep "signal_aware_trailing_v2" -A 10 config.yaml
```

**Debería mostrar**:
```yaml
signal_aware_trailing_v2:
  enabled: false  # Should be false
```

**Si muestra `enabled: true`** → Config fue modificado

---

### Check 2: Hot-Reload

```bash
# Check if ConfigWatcher reloaded
grep "ConfigWatcher" logs/paper_trader_v3.log | tail -5

# Check if config was reloaded mid-session
grep "Config.*reload" logs/paper_trader_v3.log
```

---

### Check 3: Code Logic

**Precedencia en código** (línea ~3550):
```python
# V2 tiene precedencia si ambos enabled (shouldn't happen)
if SIGNAL_AWARE_V2_ENABLED:
    # Use V2 logic
elif SIGNAL_AWARE_TRAILING_ENABLED:
    # Use V1 logic
```

Si **ambos** están enabled accidentalmente, **V2 tiene prioridad**.

---

## Recomendación Para Ti

### Opción A: Desactivar V2, Usar Solo V1

```yaml
# config.yaml
signal_aware_trailing:
  enabled: true   # V1

signal_aware_trailing_v2:
  enabled: false  # V2 OFF (asegurar)
```

**Razón**:
- V1 es el default, más testeado
- V2 es experimental
- Para crypto/trending markets, V1 mejor

---

### Opción B: Probar V2 Completamente

```yaml
# config.yaml
signal_aware_trailing:
  enabled: false  # V1 OFF

signal_aware_trailing_v2:
  enabled: true   # V2 ON (para probar)
```

**Monitorear 1 semana**:
- Check si V2 reduce exits prematuros
- Check si V2 mejora WR
- Comparar con V1 performance

---

### Opción C: Desactivar Ambos (Trailing Puro)

```yaml
# Ambos disabled
signal_aware_trailing:
  enabled: false

signal_aware_trailing_v2:
  enabled: false
```

**Cuándo usar**:
- Si signal-aware causa demasiados holds/resets
- Si prefieres trailing puro (price-based only)
- Más simple, más predecible

---

## Monitoreo de V2

Si decides usar V2:

```bash
# Count holds
grep "TRAILING_HOLD_V2" data/v3_decisions.jsonl | wc -l

# Analyze hold outcomes
grep "TRAILING_HOLD_V2" -A 50 data/v3_decisions.jsonl | grep "EXIT"
# ¿Los holds fueron correctos? (precio siguió en tu dirección)
# ¿O fueron incorrectos? (precio reversed y perdiste más)
```

**Success metric para V2**:
- Holds que evitaron exit prematuro > 70%
- Holds que prolongaron loser < 30%

---

## Resumen Visual

```
V1 (RESET - Agresivo):
═══════════════════════════════════════
Trailing hit → ¿Señal FAVORABLE?
                ├─ SÍ → RESET stop ↑
                └─ NO → EXIT ×

Threshold: Score >= 20 (bajo)
Max: 2 resets
Mejor: Trending markets


V2 (HOLD - Defensivo):
═══════════════════════════════════════
Trailing hit → ¿Señal OPUESTA?
                ├─ SÍ → EXIT ×
                └─ NO → HOLD ⏸️

Threshold: Score >= 25 (alto)
Max: 3 holds
Mejor: Ranging markets
```

---

**Tu Caso**: V2 held porque score -7.22 no es LONG opuesta (necesita +25).

**Recomendación**: Verifica config y decide si quieres V1 (default) o V2 (experimental).

**Monitoreo**: Si V2 está activo, observa si los holds fueron decisiones correctas después de que las posiciones cierren.
