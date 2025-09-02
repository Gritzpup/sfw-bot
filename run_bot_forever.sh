#!/bin/bash

# Main bot runner with automatic restart and conflict prevention
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== NSFW Bot Auto Runner Started ==="

# Activate virtual environment
source venv/bin/activate

# Function to handle cleanup on exit
cleanup() {
    echo "Bot runner shutting down..."
    # Kill bot if running
    if [ ! -z "$BOT_PID" ]; then
        kill $BOT_PID 2>/dev/null || true
        wait $BOT_PID 2>/dev/null || true
    fi
    
    # Clear Redis locks
    python3 -c "
import redis
try:
    r = redis.Redis(host='127.0.0.1', port=16379, db=0, decode_responses=True)
    r.delete('bot:instance_lock')
    print('Cleared instance lock on exit')
except:
    pass
"
    exit 0
}

# Set up signal handlers
trap cleanup SIGTERM SIGINT

# Main loop
while true; do
    echo "Starting NSFW bot..."
    
    # Start bot in background
    python nsfw_bot_redis.py &
    BOT_PID=$!
    
    # Wait for bot to exit
    wait $BOT_PID
    BOT_EXIT_CODE=$?
    
    echo "Bot exited with code $BOT_EXIT_CODE"
    
    # If exit code indicates intentional shutdown, don't restart
    if [ $BOT_EXIT_CODE -eq 0 ] || [ $BOT_EXIT_CODE -eq 130 ]; then
        echo "Bot shutdown intentionally, not restarting"
        break
    fi
    
    # Otherwise, wait and restart
    echo "Bot crashed or error occurred, restarting in 30 seconds..."
    sleep 30
    
    # Clear any stale locks before restart
    python3 -c "
import redis
try:
    r = redis.Redis(host='127.0.0.1', port=16379, db=0, decode_responses=True)
    r.delete('bot:instance_lock')
except:
    pass
"
done

cleanup