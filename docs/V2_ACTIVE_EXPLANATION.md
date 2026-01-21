# Signal-Aware Trailing V2 - Active Configuration

## Current Status

**V2 está ACTIVO** en tu sistema ✅

```yaml
# config.yaml línea 834-842
signal_aware_trailing_v2:
  enabled: true  # ← V2 ENABLED desde 2026-01-18
  portfolios: [hybrid, smart, carver]
  max_holds_per_position: 3
  cooldown_minutes: 30
  min_opposing_score: 25  # Threshold para señal "opuesta"
```

**Razón**: Backtest mostró **+$2,849** vs trailing standard (nota en config línea 835)

---

## Tu Mensaje Explicado

```
⏸️ TRAILING HOLD (V2)
005380.KS [HYBRID]
No opposing signal - keeping position
Score: -7.220095245078548
Holds: 1/3
```

### ¿Qué Significa Cada Línea?

**⏸️ TRAILING HOLD (V2)**:
- V2 decidió **HOLD** (mantener) la posición
- Ignoró el trailing stop hit

**005380.KS [HYBRID]**:
- Símbolo: 005380.KS (Korean stock - Samsung Electronics)
- Portfolio: HYBRID

**No opposing signal - keeping position**:
- No hay señal OPUESTA confirmada
- Por tanto, mantiene la posición abierta

**Score: -7.22**:
- Señal actual es ligeramente bearish (-7.22)
- Pero **NO es suficientemente LONG** para considerarse "opuesta"
- Threshold para opuesta es: +25 (LONG) o -25 (SHORT)

**Holds: 1/3**:
- Primera vez que V2 hace hold en esta posición
- Puede hacer hold hasta 3 veces máximo
- Si trailing hit otra vez y pasa cooldown (30 min), puede hold de nuevo

---

## Lógica V2 Para Tu Posición

### Si es Posición SHORT (Probable)

```python
# Posición SHORT @ precio X
# Trailing stop hit

# V2 chequea: ¿Hay señal LONG opuesta?
score = -7.22

if score >= 25:  # ¿LONG fuerte?
    # SÍ → Señal opuesta confirmada
    EXIT posición
else:
    # NO → Score -7.22 < 25
    # No hay LONG opuesto claro
    HOLD posición
    Mensaje: "No opposing signal"
```

**-7.22 < 25** → **NO hay señal LONG opuesta** → **HOLD** ✅

---

### Si es Posición LONG (Menos Probable)

```python
# Posición LONG @ precio X
# Trailing stop hit

# V2 chequea: ¿Hay señal SHORT opuesta?
score = -7.22

if score <= -25:  # ¿SHORT fuerte?
    # SÍ → Señal opuesta confirmada
    EXIT posición
else:
    # NO → Score -7.22 > -25
    # No hay SHORT opuesto suficientemente fuerte
    HOLD posición
    Mensaje: "No opposing signal"
```

**-7.22 > -25** → **NO hay señal SHORT opuesta clara** → **HOLD** ✅

**Conclusión**: En ambos casos, -7.22 está en "zona neutral" (-25 a +25), así que V2 hace HOLD.

---

## ¿Es Buena Decisión?

### V2 Está Siendo Defensivo

**Filosofía V2**: "Solo salgo si hay **confirmación clara** de reversión"

**En tu caso**:
- Score -7.22 = Ligeramente bearish
- Pero **NO es fuerte** (-25 o menos para SHORT, +25 o más para LONG)
- V2 interpreta: "Fluctuación menor, no reversión confirmada"
- Decisión: **Mantener posición**

### ¿Es Correcto?

**Depende del resultado**:

**Si 005380.KS sigue en tu dirección** (precio mejora):
- ✅ V2 **acertó** - Evitó exit prematuro
- Salvó la posición de whipsaw
- Hold fue decisión correcta

**Si 005380.KS revierte contra ti** (precio empeora):
- ❌ V2 **falló** - Debió haber salido
- Prolongó una losing trade
- Hold fue decisión incorrecta

**Monitoreo**:
```bash
# Después de que cierre esta posición
grep "005380.KS.*EXIT" data/v3_decisions.jsonl

# Check: ¿El hold fue correcto?
# Si P&L final > P&L en momento de hold → Hold correcto
# Si P&L final << P&L en momento de hold → Hold incorrecto
```

---

## Backtest Results (De config.yaml)

**Nota en línea 835**: "Backtest showed +$2,849 vs standard"

Esto sugiere que **V2 fue testeado** y mostró mejor performance (+$2,849) vs trailing standard.

**Implicación**: V2 probablemente está funcionando bien si backtest lo validó.

---

## Configuración V1 vs V2

### Tu Config Actual

**V1**:
```yaml
signal_aware_trailing:
  enabled: false  # ← V1 DISABLED (verificar)
  max_resets_per_position: 2
  min_score_for_reset: 20
```

**V2**:
```yaml
signal_aware_trailing_v2:
  enabled: true   # ← V2 ENABLED ✅
  max_holds_per_position: 3
  min_opposing_score: 25  # Threshold alto (defensivo)
```

**Estado Actual**: **Solo V2 activo** (V1 disabled)

---

## Recomendación Para Ti

### Opción 1: Mantener V2 (Si Backtest Validó)

```yaml
# Keep as is
signal_aware_trailing_v2:
  enabled: true  # Backtest: +$2,849
```

**Pro**:
- Backtest mostró +$2,849 mejora
- Evita exits prematuros (bueno para Korean stocks que pueden ser choppy)

**Con**:
- Puede dar back profit en reversiones reales
- Necesitas monitorear efectividad

**Monitoreo**:
```bash
# Track V2 holds
grep "TRAILING_HOLD_V2" data/v3_decisions.jsonl | wc -l

# Analizar outcomes
# ¿Holds fueron correctos o incorrectos?
```

---

### Opción 2: Cambiar a V1 (Más Agresivo)

```yaml
# config.yaml
signal_aware_trailing:
  enabled: true   # V1 ON

signal_aware_trailing_v2:
  enabled: false  # V2 OFF
```

**Pro**:
- V1 más agresivo (resetea stop en favorable)
- Mejor para trending markets
- Menos chance de dar back profit

**Con**:
- Puede exit prematuramente en whipsaws

---

### Opción 3: A/B Test (Dividir Portfolios)

```yaml
# V1 para algunos
signal_aware_trailing:
  enabled: true
  portfolios: [smart, carver]  # V1 para estos

# V2 para otros
signal_aware_trailing_v2:
  enabled: true
  portfolios: [hybrid]  # V2 para HYBRID solo
```

**Comparar después de 1 mes**: ¿Cuál tiene mejor WR y P&L?

---

## Interpretación de Tu Caso

**005380.KS** (Samsung Electronics - Korean stock):

**Contexto**:
- Korean market puede ser choppy/ranging
- Trailing hit sugiere pullback
- Score -7.22 (casi neutral, ligeramente bearish)

**V2 Decisión**: HOLD
- No hay señal LONG fuerte (+25) que confirme reversión
- Score -7.22 está en "zona neutral"
- Decisión defensiva: Mantener hasta señal opuesta clara

**Outcome dependerá de**:
- Si Samsung rebota → V2 acertó ✅
- Si Samsung continúa cayendo/subiendo contra ti → V2 falló ❌

**Next Hold** (si trailing hit de nuevo):
- Holds: 2/3
- Si hit tercera vez: Holds 3/3 (último hold permitido)
- Si hit cuarta vez: EXIT forzado (max holds alcanzado)

---

## Documentación Actualizada

Creé `docs/SIGNAL_AWARE_TRAILING_V1_VS_V2.md` con explicación completa.

**Recomendación**: Lee ese doc para entender diferencias en detalle.

**Quick Answer**: V2 es **defensivo** - solo sale si hay señal **opuesta clara** (score +25 o -25). Tu caso: score -7.22 (neutral) → HOLD es correcto según V2 logic.
