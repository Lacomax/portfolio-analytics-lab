#!/bin/bash
# =============================================================================
# Trading Bot Launcher
# =============================================================================
# Starts all components of the zero-cost trading system:
#   1. Daemon - Scans markets 24/7
#   2. Paper Trader - Executes signals
#   3. Alert Monitor - Watches for risks
#
# Usage:
#   ./scripts/launch_trading.sh              # Start all in foreground
#   ./scripts/launch_trading.sh background   # Start all in background
#   ./scripts/launch_trading.sh stop         # Stop all components
#   ./scripts/launch_trading.sh status       # Show component status
# =============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
LOG_DIR="$PROJECT_DIR/logs"
PID_DIR="$PROJECT_DIR/.pids"

# Ensure directories exist
mkdir -p "$LOG_DIR" "$PID_DIR"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Get Python path
PYTHON="${PYTHON:-python3}"

show_banner() {
    echo "============================================================"
    echo "  TRADING BOT LAUNCHER - Zero Cost 24/7 System"
    echo "============================================================"
    echo ""
}

start_daemon() {
    echo -e "${YELLOW}Starting daemon...${NC}"

    if [ -f "$PID_DIR/daemon.pid" ]; then
        pid=$(cat "$PID_DIR/daemon.pid")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "${GREEN}Daemon already running (PID: $pid)${NC}"
            return 0
        fi
    fi

    cd "$PROJECT_DIR"
    if [ "$1" == "background" ]; then
        nohup $PYTHON trader_daemon.py --profile all > "$LOG_DIR/daemon.log" 2>&1 &
        echo $! > "$PID_DIR/daemon.pid"
        echo -e "${GREEN}Daemon started in background (PID: $!)${NC}"
    else
        $PYTHON trader_daemon.py --profile all
    fi
}

start_paper_trader() {
    echo -e "${YELLOW}Starting paper trader...${NC}"

    if [ -f "$PID_DIR/paper_trader.pid" ]; then
        pid=$(cat "$PID_DIR/paper_trader.pid")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "${GREEN}Paper trader already running (PID: $pid)${NC}"
            return 0
        fi
    fi

    cd "$PROJECT_DIR"
    if [ "$1" == "background" ]; then
        nohup $PYTHON paper_trader.py --auto > "$LOG_DIR/paper_trader.log" 2>&1 &
        echo $! > "$PID_DIR/paper_trader.pid"
        echo -e "${GREEN}Paper trader started in background (PID: $!)${NC}"
    else
        $PYTHON paper_trader.py --auto
    fi
}

start_alerts() {
    echo -e "${YELLOW}Starting alert monitor...${NC}"

    if [ -f "$PID_DIR/alerts.pid" ]; then
        pid=$(cat "$PID_DIR/alerts.pid")
        if kill -0 "$pid" 2>/dev/null; then
            echo -e "${GREEN}Alert monitor already running (PID: $pid)${NC}"
            return 0
        fi
    fi

    cd "$PROJECT_DIR"
    if [ "$1" == "background" ]; then
        nohup $PYTHON portfolio_alerts.py --interval 300 > "$LOG_DIR/alerts.log" 2>&1 &
        echo $! > "$PID_DIR/alerts.pid"
        echo -e "${GREEN}Alert monitor started in background (PID: $!)${NC}"
    else
        $PYTHON portfolio_alerts.py --interval 300
    fi
}

stop_all() {
    echo -e "${YELLOW}Stopping all components...${NC}"

    for component in daemon paper_trader alerts; do
        if [ -f "$PID_DIR/${component}.pid" ]; then
            pid=$(cat "$PID_DIR/${component}.pid")
            if kill -0 "$pid" 2>/dev/null; then
                kill "$pid"
                echo -e "${GREEN}Stopped $component (PID: $pid)${NC}"
            fi
            rm -f "$PID_DIR/${component}.pid"
        fi
    done

    echo -e "${GREEN}All components stopped${NC}"
}

show_status() {
    echo ""
    echo "Component Status:"
    echo "-----------------"

    for component in daemon paper_trader alerts; do
        if [ -f "$PID_DIR/${component}.pid" ]; then
            pid=$(cat "$PID_DIR/${component}.pid")
            if kill -0 "$pid" 2>/dev/null; then
                echo -e "  $component: ${GREEN}RUNNING${NC} (PID: $pid)"
            else
                echo -e "  $component: ${RED}STOPPED${NC} (stale PID file)"
                rm -f "$PID_DIR/${component}.pid"
            fi
        else
            echo -e "  $component: ${RED}STOPPED${NC}"
        fi
    done

    echo ""
    echo "Log files:"
    echo "----------"
    for log in daemon paper_trader alerts; do
        if [ -f "$LOG_DIR/${log}.log" ]; then
            size=$(du -h "$LOG_DIR/${log}.log" | cut -f1)
            echo "  $LOG_DIR/${log}.log ($size)"
        fi
    done

    # Show portfolio status if available
    echo ""
    cd "$PROJECT_DIR"
    if [ -f "data/paper_trading.db" ]; then
        echo "Portfolio Quick Status:"
        echo "-----------------------"
        $PYTHON -c "
from src.paper_trading.portfolio import PaperPortfolio
p = PaperPortfolio()
s = p.get_state()
if s:
    pnl = s['equity'] - s['initial_capital']
    print(f\"  Equity: \${s['equity']:,.2f}\")
    print(f\"  P&L: \${pnl:+,.2f} ({pnl/s['initial_capital']*100:+.1f}%)\")
    print(f\"  Trades: {s['trade_count']} | Wins: {s['win_count']}\")
" 2>/dev/null || echo "  (No data yet)"
    fi
}

show_logs() {
    component="${1:-daemon}"
    if [ -f "$LOG_DIR/${component}.log" ]; then
        tail -f "$LOG_DIR/${component}.log"
    else
        echo "No log file found for $component"
    fi
}

# Main
show_banner

case "$1" in
    "background")
        start_daemon background
        sleep 2
        start_paper_trader background
        sleep 1
        start_alerts background
        echo ""
        show_status
        ;;
    "stop")
        stop_all
        ;;
    "status")
        show_status
        ;;
    "logs")
        show_logs "$2"
        ;;
    "daemon")
        start_daemon
        ;;
    "trader")
        start_paper_trader
        ;;
    "alerts")
        start_alerts
        ;;
    *)
        echo "Usage: $0 {background|stop|status|logs|daemon|trader|alerts}"
        echo ""
        echo "Commands:"
        echo "  background  - Start all components in background"
        echo "  stop        - Stop all running components"
        echo "  status      - Show status of all components"
        echo "  logs [name] - Tail log file (daemon, paper_trader, alerts)"
        echo "  daemon      - Start only the daemon (foreground)"
        echo "  trader      - Start only paper trader (foreground)"
        echo "  alerts      - Start only alert monitor (foreground)"
        ;;
esac
