#!/bin/bash
# Monitor loop: check logs for errors/warnings + CARVER IB positions
# Runs 20 iterations, 30 minutes apart

LOGDIR="/c/Users/user/OneDrive/Dokumente/13_Claude.ai/tradebot"
REPORT_FILE="$LOGDIR/data/monitor_report.log"

echo "========================================" >> "$REPORT_FILE"
echo "MONITOR START: $(date '+%Y-%m-%d %H:%M:%S')" >> "$REPORT_FILE"
echo "========================================" >> "$REPORT_FILE"

for i in $(seq 1 20); do
    echo "" >> "$REPORT_FILE"
    echo "╔══════════════════════════════════════════════════════════════╗" >> "$REPORT_FILE"
    echo "║  CHECK #$i/20 — $(date '+%Y-%m-%d %H:%M:%S')                        ║" >> "$REPORT_FILE"
    echo "╚══════════════════════════════════════════════════════════════╝" >> "$REPORT_FILE"

    # --- IB Live CARVER positions ---
    echo "" >> "$REPORT_FILE"
    echo "── IB CARVER POSITIONS ──" >> "$REPORT_FILE"
    python "$LOGDIR/ib_live_v4.py" --status 2>/dev/null | head -30 >> "$REPORT_FILE" 2>&1
    echo "" >> "$REPORT_FILE"

    # --- Paper trader positions ---
    echo "── PAPER TRADER POSITIONS ──" >> "$REPORT_FILE"
    python "$LOGDIR/paper_trader_v4.py" --status 2>/dev/null | head -40 >> "$REPORT_FILE" 2>&1
    echo "" >> "$REPORT_FILE"

    # --- IB Live ERRORS (last 30 min) ---
    echo "── IB LIVE ERRORS (last 30 min) ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/logs/ib_live_v4.log" ]; then
        CUTOFF=$(date -d '30 minutes ago' '+%Y-%m-%d %H:%M' 2>/dev/null || date -v-30M '+%Y-%m-%d %H:%M' 2>/dev/null || echo "")
        if [ -n "$CUTOFF" ]; then
            grep -E "\[ERROR\]" "$LOGDIR/logs/ib_live_v4.log" | awk -v cutoff="$CUTOFF" '$0 >= cutoff' | tail -20 >> "$REPORT_FILE"
        else
            tail -500 "$LOGDIR/logs/ib_live_v4.log" | grep -E "\[ERROR\]" | tail -20 >> "$REPORT_FILE"
        fi
    else
        echo "  (log file not found)" >> "$REPORT_FILE"
    fi
    echo "" >> "$REPORT_FILE"

    # --- IB Live WARNINGS (last 30 min) ---
    echo "── IB LIVE WARNINGS (last 30 min) ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/logs/ib_live_v4.log" ]; then
        if [ -n "$CUTOFF" ]; then
            grep -E "\[WARNING\]" "$LOGDIR/logs/ib_live_v4.log" | awk -v cutoff="$CUTOFF" '$0 >= cutoff' | tail -20 >> "$REPORT_FILE"
        else
            tail -500 "$LOGDIR/logs/ib_live_v4.log" | grep -E "\[WARNING\]" | tail -20 >> "$REPORT_FILE"
        fi
    fi
    echo "" >> "$REPORT_FILE"

    # --- Paper Trader ERRORS (last 30 min) ---
    echo "── PAPER TRADER ERRORS (last 30 min) ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/logs/paper_trader_v4.log" ]; then
        if [ -n "$CUTOFF" ]; then
            grep -E "\[ERROR\]" "$LOGDIR/logs/paper_trader_v4.log" | awk -v cutoff="$CUTOFF" '$0 >= cutoff' | tail -20 >> "$REPORT_FILE"
        else
            tail -500 "$LOGDIR/logs/paper_trader_v4.log" | grep -E "\[ERROR\]" | tail -20 >> "$REPORT_FILE"
        fi
    fi
    echo "" >> "$REPORT_FILE"

    # --- Paper Trader WARNINGS (last 30 min) ---
    echo "── PAPER TRADER WARNINGS (last 30 min) ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/logs/paper_trader_v4.log" ]; then
        if [ -n "$CUTOFF" ]; then
            grep -E "\[WARNING\]" "$LOGDIR/logs/paper_trader_v4.log" | awk -v cutoff="$CUTOFF" '$0 >= cutoff' | tail -20 >> "$REPORT_FILE"
        else
            tail -500 "$LOGDIR/logs/paper_trader_v4.log" | grep -E "\[WARNING\]" | tail -20 >> "$REPORT_FILE"
        fi
    fi
    echo "" >> "$REPORT_FILE"

    # --- IB CARVER new entries/exits (last 30 min) ---
    echo "── IB DECISIONS (last 30 min) ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/data/ib_live_v4_decisions.jsonl" ]; then
        tail -200 "$LOGDIR/data/ib_live_v4_decisions.jsonl" | python -c "
import sys, json
from collections import Counter
lines = []
for l in sys.stdin:
    try: lines.append(json.loads(l.strip()))
    except: pass
entries = [l for l in lines if l.get('type') == 'ENTRY']
skips = Counter(l.get('reason','')[:60] for l in lines if l.get('type') == 'SKIP')
print(f'  ENTRY decisions: {len(entries)}')
for e in entries: print(f'    -> {e.get(\"symbol\")} score={e.get(\"score\",\"?\")}')
print(f'  SKIP reasons (top 10):')
for k,v in skips.most_common(10): print(f'    {v:>3}x {k}')
" >> "$REPORT_FILE" 2>&1
    fi
    echo "" >> "$REPORT_FILE"

    # --- Paper Trader new entries (last 30 min) ---
    echo "── PAPER DECISIONS (last 30 min) ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/data/v4_decisions.jsonl" ]; then
        tail -300 "$LOGDIR/data/v4_decisions.jsonl" | python -c "
import sys, json
from collections import Counter
lines = []
for l in sys.stdin:
    try: lines.append(json.loads(l.strip()))
    except: pass
entries = [l for l in lines if l.get('type') == 'ENTRY']
skips = Counter(l.get('reason','')[:60] for l in lines if l.get('type') == 'SKIP')
print(f'  ENTRY decisions: {len(entries)}')
for e in entries: print(f'    -> [{e.get(\"portfolio\",\"?\")}] {e.get(\"symbol\")} score={e.get(\"score\",\"?\")}')
print(f'  SKIP reasons (top 10):')
for k,v in skips.most_common(10): print(f'    {v:>3}x {k}')
" >> "$REPORT_FILE" 2>&1
    fi
    echo "" >> "$REPORT_FILE"

    # --- Heartbeat check ---
    echo "── HEARTBEAT ──" >> "$REPORT_FILE"
    if [ -f "$LOGDIR/data/heartbeat_v4.json" ]; then
        python -c "
import json
h = json.load(open('$LOGDIR/data/heartbeat_v4.json'))
print(f'  Status: {h.get(\"status\")} | PID: {h.get(\"pid\")} | TS: {h.get(\"timestamp\",\"\")[:19]}')
for pf in ['conservative','hybrid','smart','carver','max']:
    p = h.get(pf, {})
    print(f'  {pf:>12}: {p.get(\"positions\",0)} pos, \${p.get(\"equity\",0):,.2f}')
" >> "$REPORT_FILE" 2>&1
    fi

    echo "" >> "$REPORT_FILE"
    echo "────────────────────────────────────────" >> "$REPORT_FILE"

    # Wait 30 minutes (except after last iteration)
    if [ $i -lt 20 ]; then
        echo "  [Monitor] Check #$i done. Sleeping 30 min until check #$((i+1))..."
        sleep 1800
    else
        echo "  [Monitor] Final check #20 done. Monitor complete."
    fi
done

echo "" >> "$REPORT_FILE"
echo "========================================" >> "$REPORT_FILE"
echo "MONITOR END: $(date '+%Y-%m-%d %H:%M:%S')" >> "$REPORT_FILE"
echo "========================================" >> "$REPORT_FILE"
