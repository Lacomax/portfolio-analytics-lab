#!/bin/bash
#
# Install Trader Daemon as a systemd service
# ==========================================
# This script sets up the trader daemon to run 24/7
#
# Usage:
#   ./scripts/install_daemon.sh          # Install with defaults
#   ./scripts/install_daemon.sh crypto   # Crypto only profile
#   ./scripts/install_daemon.sh stocks   # Stocks only profile
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PROFILE="${1:-all}"
SERVICE_NAME="trader-daemon"

echo "=========================================="
echo "Trader Daemon Installation"
echo "=========================================="
echo "Project:  $PROJECT_DIR"
echo "Profile:  $PROFILE"
echo ""

# Check if running as root for systemd installation
if [ "$EUID" -ne 0 ]; then
    echo "Note: Run with sudo for systemd installation"
    echo "Running in user mode..."
    USER_MODE=true
else
    USER_MODE=false
fi

# Create data directory
mkdir -p "$PROJECT_DIR/data"
mkdir -p "$PROJECT_DIR/logs"

# Create environment file
ENV_FILE="$PROJECT_DIR/.env.daemon"
if [ ! -f "$ENV_FILE" ]; then
    echo "Creating environment file..."
    cat > "$ENV_FILE" << 'EOF'
# Trader Daemon Environment
# =========================
# Uncomment and fill in for Telegram notifications

# TELEGRAM_BOT_TOKEN=your_bot_token_here
# TELEGRAM_CHAT_ID=your_chat_id_here

# Optional: Custom timezone (default: system timezone)
# TZ=America/New_York
EOF
    echo "Created $ENV_FILE - edit to add Telegram credentials"
fi

# Create systemd service file
SERVICE_FILE="/tmp/$SERVICE_NAME.service"
cat > "$SERVICE_FILE" << EOF
[Unit]
Description=Trader Daemon - 24/7 Market Scanner
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
Group=$USER
WorkingDirectory=$PROJECT_DIR
EnvironmentFile=$ENV_FILE
ExecStart=/usr/bin/python3 $PROJECT_DIR/trader_daemon.py --profile $PROFILE
Restart=always
RestartSec=30
StandardOutput=append:$PROJECT_DIR/logs/daemon.log
StandardError=append:$PROJECT_DIR/logs/daemon.log

# Security hardening
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$PROJECT_DIR/data $PROJECT_DIR/logs

[Install]
WantedBy=multi-user.target
EOF

if [ "$USER_MODE" = true ]; then
    # User mode installation
    mkdir -p ~/.config/systemd/user
    cp "$SERVICE_FILE" ~/.config/systemd/user/$SERVICE_NAME.service

    echo ""
    echo "Service installed in user mode."
    echo ""
    echo "Commands:"
    echo "  systemctl --user daemon-reload"
    echo "  systemctl --user start $SERVICE_NAME"
    echo "  systemctl --user enable $SERVICE_NAME  # Start on login"
    echo "  systemctl --user status $SERVICE_NAME"
    echo "  journalctl --user -u $SERVICE_NAME -f  # View logs"
else
    # System mode installation
    cp "$SERVICE_FILE" /etc/systemd/system/$SERVICE_NAME.service
    systemctl daemon-reload

    echo ""
    echo "Service installed system-wide."
    echo ""
    echo "Commands:"
    echo "  systemctl start $SERVICE_NAME"
    echo "  systemctl enable $SERVICE_NAME  # Start on boot"
    echo "  systemctl status $SERVICE_NAME"
    echo "  journalctl -u $SERVICE_NAME -f  # View logs"
fi

rm "$SERVICE_FILE"

echo ""
echo "=========================================="
echo "Installation complete!"
echo "=========================================="
echo ""
echo "Quick start:"
echo "  1. Edit .env.daemon for Telegram (optional)"
echo "  2. Start the service"
echo "  3. Review signals: python review_signals.py"
echo ""
echo "Logs: $PROJECT_DIR/logs/daemon.log"
echo "Database: $PROJECT_DIR/data/signals.db"
