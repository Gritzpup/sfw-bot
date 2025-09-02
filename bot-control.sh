#!/bin/bash

# Bot control script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

case "$1" in
    start)
        echo "Starting NSFW Bot service..."
        systemctl --user start nsfw-bot-auto.service
        echo "✓ Service started"
        ;;
    stop)
        echo "Stopping NSFW Bot service..."
        systemctl --user stop nsfw-bot-auto.service
        echo "✓ Service stopped"
        ;;
    restart)
        echo "Restarting NSFW Bot service..."
        systemctl --user restart nsfw-bot-auto.service
        echo "✓ Service restarted"
        ;;
    status)
        echo "=== NSFW Bot Service Status ==="
        systemctl --user status nsfw-bot-auto.service --no-pager
        echo ""
        echo "=== Running Bot Processes ==="
        ps aux | grep -E "nsfw_bot|bot.py" | grep -v grep || echo "No bot processes running"
        echo ""
        echo "=== Redis Status ==="
        REDIS_RUNNING=$(pgrep -f "redis-server.*16379" | wc -l)
        if [ $REDIS_RUNNING -gt 0 ]; then
            echo "Redis server running on port 16379 (PID: $(pgrep -f 'redis-server.*16379' | tr '\n' ' '))"
        else
            echo "Redis server NOT running on port 16379"
        fi
        echo ""
        echo "=== Redis Instance Lock ==="
        source venv/bin/activate
        python3 -c "
import redis
import json
try:
    r = redis.Redis(host='127.0.0.1', port=16379, db=0, decode_responses=True)
    lock = r.get('bot:instance_lock')
    if lock:
        lock_data = json.loads(lock)
        print(f'Lock held by PID {lock_data.get(\"pid\")} since {lock_data.get(\"timestamp\")}')
    else:
        print('No instance lock present')
except Exception as e:
    print(f'Redis error: {e}')
"
        ;;
    logs)
        echo "=== Recent Bot Logs ==="
        journalctl --user -u nsfw-bot-auto.service -n 50 --no-pager
        ;;
    enable)
        echo "Enabling auto-start on boot..."
        systemctl --user enable nsfw-bot-auto.service
        loginctl enable-linger ubuntubox
        echo "✓ Auto-start enabled"
        ;;
    disable)
        echo "Disabling auto-start on boot..."
        systemctl --user disable nsfw-bot-auto.service
        echo "✓ Auto-start disabled"
        ;;
    clean)
        echo "Cleaning up all bot processes and locks..."
        ./cleanup_and_prepare.sh
        echo "✓ Cleanup complete"
        ;;
    *)
        echo "NSFW Bot Control Script"
        echo ""
        echo "Usage: $0 {start|stop|restart|status|logs|enable|disable|clean}"
        echo ""
        echo "Commands:"
        echo "  start    - Start the bot service"
        echo "  stop     - Stop the bot service"
        echo "  restart  - Restart the bot service"
        echo "  status   - Show service and bot status"
        echo "  logs     - Show recent bot logs"
        echo "  enable   - Enable auto-start on boot"
        echo "  disable  - Disable auto-start on boot"
        echo "  clean    - Clean up processes and locks"
        echo ""
        exit 1
        ;;
esac