
## Pending Features

### CPI/NFP Filter Visibility (Option D)
**Priority:** Medium
**Added:** 2026-01-13

Currently when CPI/NFP events are active, the Conservative portfolio blocks new entries but this isn't visible in `/signals` or `/status`. Implement:

1. **In `/signals`**: Show `[WAIT CPI 16:00]` next to affected symbols
   ```
   BTC-USD    LONG +45  A - H S K  [WAIT CPI 16:00]
   ```

2. **In `/calendar`**: Show which markets are affected
   ```
   EVENTOS
     [CPI] 14:30 - esperar 16:00
     Afecta: US stocks, Crypto (CON only)
   ```

This helps the user understand why Conservative isn't entering trades during these events.
