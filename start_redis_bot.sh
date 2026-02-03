#!/bin/bash

# E621 Bot with Redis - Startup Script

echo "🚀 Starting E621 Bot with Redis Database"
echo "========================================"

# Set working directory
cd "$(dirname "$0")"

# Check for existing instances and kill them
echo "🔍 Checking for existing sfw-bot instances..."
if pgrep -f "sfw_bot_redis.py" > /dev/null; then
    echo "⚠️  Found existing sfw-bot instance. Stopping..."
    pkill -f "sfw_bot_redis.py" || true
    sleep 2
fi

# Create lock file to prevent multiple instances
LOCK_FILE="/tmp/sfw_bot.lock"
if [ -f "$LOCK_FILE" ]; then
    LOCK_PID=$(cat "$LOCK_FILE")
    if kill -0 "$LOCK_PID" 2>/dev/null; then
        echo "❌ Another sfw-bot instance is already running (PID: $LOCK_PID)"
        exit 1
    else
        echo "🔧 Removing stale lock file..."
        rm -f "$LOCK_FILE"
    fi
fi
echo $$ > "$LOCK_FILE"

# Create necessary directories
mkdir -p redis_data logs e621_exports

# Check if Redis is installed
if ! command -v redis-server &> /dev/null; then
    echo "❌ Redis is not installed. Installing..."
    sudo apt-get update
    sudo apt-get install -y redis-server
fi

# Stop any existing Redis instance on our custom port
echo "Stopping any existing Redis instance on port 16380..."
redis-cli -p 16380 shutdown 2>/dev/null || true

# Start Redis with custom configuration
echo "Starting Redis server on port 16380..."
redis-server redis.conf &
REDIS_PID=$!

# Wait for Redis to start
sleep 2

# Check if Redis is running
redis-cli -p 16380 ping > /dev/null 2>&1
if [ $? -eq 0 ]; then
    echo "✅ Redis is running on port 16380"
else
    echo "❌ Failed to start Redis"
    exit 1
fi

# Activate virtual environment if exists
if [ -f "venv/bin/activate" ]; then
    echo "Activating virtual environment..."
    source venv/bin/activate
else
    echo "Creating virtual environment..."
    python3 -m venv venv
    source venv/bin/activate
fi

# Install/update requirements
echo "Installing/updating requirements..."
pip install -r requirements.txt

# Initialize database if needed
echo "Checking database status..."
python3 - << 'EOF'
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager

try:
    redis_manager = RedisManager()
    stats = redis_manager.get_stats()
    
    print(f"Database Status:")
    print(f"  Total posts: {stats.get('total_posts', 0)}")
    print(f"  Blacklisted: {stats.get('blacklisted_posts', 0)}")
    print(f"  Database size: {stats.get('database_size', 'Unknown')}")
    
    if stats.get('total_posts', 0) == 0:
        print("\nDatabase is empty. Run initial sync with:")
        print("  python3 -c 'from database.db_sync import E621DatabaseSync; E621DatabaseSync().sync_daily()'")
        
except Exception as e:
    print(f"Error checking database: {e}")
EOF

# Start the bot
echo ""
echo "Starting the bot..."
echo "========================================"
python3 sfw_bot_redis.py

# Cleanup on exit
echo ""
echo "Shutting down..."
redis-cli -p 16380 shutdown
wait $REDIS_PID
# Remove lock file
rm -f "$LOCK_FILE"
echo "✅ Shutdown complete"