#!/bin/bash

# Safe startup script for NSFW Bot that prevents multiple instances

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Function to cleanup on exit
cleanup() {
    echo "Cleaning up..."
    # Kill any remaining processes
    pkill -f "nsfw_bot_redis.py" 2>/dev/null || true
    pkill -f "sync_with_tags.py" 2>/dev/null || true
    exit 0
}

# Set up signal handlers
trap cleanup SIGINT SIGTERM

echo "=== NSFW Bot Safe Startup ==="
echo "Checking for existing instances..."

# Kill any existing bot processes
echo "Stopping existing bot processes..."
pkill -f "nsfw_bot_redis.py" 2>/dev/null || true
pkill -f "sync_with_tags.py" 2>/dev/null || true

# Wait a moment for processes to die
sleep 3

# Verify they're gone
RUNNING_BOTS=$(ps aux | grep -E "(nsfw_bot_redis\.py|sync_with_tags\.py)" | grep -v grep | wc -l)
if [ $RUNNING_BOTS -gt 0 ]; then
    echo "Warning: $RUNNING_BOTS bot processes still running. Force killing..."
    pkill -9 -f "nsfw_bot_redis.py" 2>/dev/null || true
    pkill -9 -f "sync_with_tags.py" 2>/dev/null || true
    sleep 2
fi

# Check if Redis is running
if ! pgrep -f "redis-server.*16379" > /dev/null; then
    echo "Starting Redis server..."
    redis-server redis.conf --daemonize yes --port 16379 --dir ./redis_data --logfile ./redis_data/redis.log
    sleep 2
fi

echo "Starting NSFW Bot with duplicate prevention..."

# Activate virtual environment and start bot
source venv/bin/activate

# Clear any stale instance locks
python3 -c "
import redis
try:
    r = redis.Redis(host='127.0.0.1', port=16379, db=0, decode_responses=True)
    r.delete('bot:instance_lock')
    print('Cleared any stale instance locks')
except Exception as e:
    print(f'Could not clear locks: {e}')
"

# Start the bot
echo "Starting bot process..."
python nsfw_bot_redis.py

echo "Bot stopped."