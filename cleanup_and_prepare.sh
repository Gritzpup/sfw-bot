#!/bin/bash

# Pre-startup cleanup script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== NSFW Bot Pre-Startup Cleanup ==="

# Kill any existing bot processes (system-wide)
echo "Killing existing NSFW bot processes..."
pkill -f "nsfw_bot_redis.py" 2>/dev/null || true
pkill -f "nsfw_bot.py" 2>/dev/null || true
pkill -f "sync_with_tags.py" 2>/dev/null || true
pkill -f "bot.py" 2>/dev/null || true

# Wait for processes to die
sleep 5

# Force kill if still running
REMAINING=$(ps aux | grep -E "(nsfw_bot|sync_with_tags)" | grep -v grep | wc -l)
if [ $REMAINING -gt 0 ]; then
    echo "Force killing $REMAINING remaining processes..."
    pkill -9 -f "nsfw_bot_redis.py" 2>/dev/null || true
    pkill -9 -f "nsfw_bot.py" 2>/dev/null || true  
    pkill -9 -f "sync_with_tags.py" 2>/dev/null || true
    pkill -9 -f "bot.py" 2>/dev/null || true
    sleep 3
fi

# Kill existing Redis on port 16379 and restart it fresh
echo "Stopping existing Redis server on port 16379..."
pkill -f "redis-server.*16379" 2>/dev/null || true
sleep 3

# Force kill if still running
if pgrep -f "redis-server.*16379" > /dev/null; then
    echo "Force killing Redis server..."
    pkill -9 -f "redis-server.*16379" 2>/dev/null || true
    sleep 2
fi

# Ensure Redis data directory exists
mkdir -p ./redis_data

# Clean up Redis data files if needed
if [ -f "./redis_data/redis.pid" ]; then
    rm -f "./redis_data/redis.pid"
fi

# Start fresh Redis instance
echo "Starting fresh Redis server on port 16379..."
redis-server redis.conf --daemonize yes > /dev/null 2>&1 &
sleep 5

# Verify Redis is running
if ! pgrep -f "redis-server.*16379" > /dev/null; then
    echo "ERROR: Failed to start Redis server!"
    exit 1
fi

echo "✓ Fresh Redis server started on port 16379"

# Clear stale locks and prepare Redis
echo "Clearing stale Redis locks..."
source venv/bin/activate
python3 -c "
import redis
import json
from datetime import datetime
try:
    r = redis.Redis(host='127.0.0.1', port=16379, db=0, decode_responses=True)
    
    # Clear instance lock
    lock = r.get('bot:instance_lock')
    if lock:
        r.delete('bot:instance_lock')
        print('✓ Cleared stale instance lock')
    
    # Log startup
    startup_data = {
        'timestamp': datetime.now().isoformat(),
        'event': 'system_restart_cleanup'
    }
    r.lpush('bot:startup_log', json.dumps(startup_data))
    r.ltrim('bot:startup_log', 0, 99)  # Keep last 100 entries
    
    print('✓ Redis cleanup complete')
    
except Exception as e:
    print(f'Redis cleanup error: {e}')
    exit(1)
"

echo "✓ Pre-startup cleanup complete"