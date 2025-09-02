#!/bin/bash

# Clean stop script for systemd
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== NSFW Bot Clean Stop ==="

# Kill all bot processes
echo "Stopping all bot processes..."
pkill -f "nsfw_bot_redis.py" 2>/dev/null || true
pkill -f "run_bot_forever.sh" 2>/dev/null || true

# Wait for graceful shutdown
sleep 5

# Force kill if needed
pkill -9 -f "nsfw_bot_redis.py" 2>/dev/null || true
pkill -9 -f "run_bot_forever.sh" 2>/dev/null || true

# Clear Redis locks
echo "Clearing Redis locks..."
source venv/bin/activate
python3 -c "
import redis
import json
from datetime import datetime
try:
    r = redis.Redis(host='127.0.0.1', port=16379, db=0, decode_responses=True)
    r.delete('bot:instance_lock')
    
    # Log shutdown
    shutdown_data = {
        'timestamp': datetime.now().isoformat(),
        'event': 'clean_shutdown'
    }
    r.lpush('bot:startup_log', json.dumps(shutdown_data))
    r.ltrim('bot:startup_log', 0, 99)
    
    print('✓ Clean shutdown complete')
except Exception as e:
    print(f'Shutdown cleanup error: {e}')
"

# Stop Redis server on port 16379
echo "Stopping Redis server on port 16379..."
pkill -f "redis-server.*16379" 2>/dev/null || true
sleep 2
pkill -9 -f "redis-server.*16379" 2>/dev/null || true

# Clean up Redis PID file
if [ -f "./redis_data/redis.pid" ]; then
    rm -f "./redis_data/redis.pid"
fi

echo "✓ NSFW Bot and Redis stopped cleanly"