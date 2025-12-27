#!/bin/bash
#
# Quick Start Trader Daemon
# =========================
# Runs the daemon in the foreground or background.
#
# Usage:
#   ./scripts/start_daemon.sh             # Foreground (Ctrl+C to stop)
#   ./scripts/start_daemon.sh background  # Background with nohup
#   ./scripts/start_daemon.sh crypto      # Crypto profile
#   ./scripts/start_daemon.sh stop        # Stop background daemon
#

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PROFILE="${1:-all}"
PID_FILE="$PROJECT_DIR/data/daemon.pid"
LOG_FILE="$PROJECT_DIR/logs/daemon.log"

cd "$PROJECT_DIR"
mkdir -p data logs

# Load environment if exists
if [ -f ".env.daemon" ]; then
    export $(grep -v '^#' .env.daemon | xargs)
fi

case "$1" in
    stop)
        if [ -f "$PID_FILE" ]; then
            PID=$(cat "$PID_FILE")
            if kill -0 "$PID" 2>/dev/null; then
                echo "Stopping daemon (PID: $PID)..."
                kill "$PID"
                rm "$PID_FILE"
                echo "Stopped."
            else
                echo "Daemon not running (stale PID file)"
                rm "$PID_FILE"
            fi
        else
            echo "No PID file found. Daemon may not be running."
        fi
        ;;

    background|bg)
        if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            echo "Daemon already running (PID: $(cat "$PID_FILE"))"
            exit 1
        fi

        PROFILE="${2:-all}"
        echo "Starting daemon in background (profile: $PROFILE)..."
        nohup python3 trader_daemon.py --profile "$PROFILE" >> "$LOG_FILE" 2>&1 &
        echo $! > "$PID_FILE"
        echo "Started (PID: $(cat "$PID_FILE"))"
        echo "Log: $LOG_FILE"
        echo "Stop: ./scripts/start_daemon.sh stop"
        ;;

    status)
        if [ -f "$PID_FILE" ]; then
            PID=$(cat "$PID_FILE")
            if kill -0 "$PID" 2>/dev/null; then
                echo "Daemon running (PID: $PID)"
                python3 review_signals.py --daemon
            else
                echo "Daemon not running (stale PID file)"
            fi
        else
            echo "Daemon not running"
        fi
        ;;

    logs)
        tail -f "$LOG_FILE"
        ;;

    *)
        # Foreground mode
        echo "Starting daemon in foreground (profile: $PROFILE)..."
        echo "Press Ctrl+C to stop"
        echo ""
        python3 trader_daemon.py --profile "$PROFILE"
        ;;
esac
