#!/bin/bash

# E621 Bot Daily Database Sync Script
# Add to crontab: 0 3 * * * /path/to/nsfw-bot/daily_sync.sh

# Set working directory
cd "$(dirname "$0")"

# Log file
LOG_FILE="./logs/daily_sync_$(date +%Y%m%d).log"
mkdir -p logs

echo "========================================" >> $LOG_FILE
echo "Starting daily sync at $(date)" >> $LOG_FILE
echo "========================================" >> $LOG_FILE

# Activate virtual environment if exists
if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
fi

# Run the sync script
python3 - << 'EOF' >> $LOG_FILE 2>&1
import sys
import os
import logging
from datetime import datetime

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.db_sync import E621DatabaseSync
from database.redis_manager import RedisManager
from utils.blacklist import BlacklistManager

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

def main():
    try:
        logger.info("Starting daily sync process")
        
        # Initialize components
        redis_manager = RedisManager()
        db_sync = E621DatabaseSync()
        blacklist_manager = BlacklistManager(redis_manager)
        
        # Check Redis connection
        health = redis_manager.health_check()
        if not health.get('connected'):
            logger.error("Redis is not connected!")
            return 1
        
        logger.info(f"Redis health: {health}")
        
        # Perform daily sync
        logger.info("Running daily database sync...")
        db_sync.sync_daily()
        
        # Sync blacklist with configuration
        logger.info("Syncing blacklist with configuration...")
        import json
        with open('config.json', 'r') as f:
            config = json.load(f)
        
        blacklist_results = blacklist_manager.sync_with_config(config)
        logger.info(f"Blacklist sync results: {blacklist_results}")
        
        # Prune database of blacklisted content
        logger.info("Pruning blacklisted content from database...")
        prune_results = blacklist_manager.prune_database()
        logger.info(f"Prune results: {prune_results}")
        
        # Clean up old statistics
        logger.info("Cleaning up old statistics...")
        redis_manager.prune_old_data(30)
        
        # Get final status
        status = db_sync.get_sync_status()
        logger.info(f"Sync complete. Status: {status}")
        
        return 0
        
    except Exception as e:
        logger.error(f"Error during sync: {e}")
        return 1

if __name__ == "__main__":
    exit_code = main()
    exit(exit_code)
EOF

EXIT_CODE=$?

echo "========================================" >> $LOG_FILE
echo "Sync completed at $(date) with exit code $EXIT_CODE" >> $LOG_FILE
echo "========================================" >> $LOG_FILE

# Clean up old log files (keep last 30 days)
find ./logs -name "daily_sync_*.log" -mtime +30 -delete

exit $EXIT_CODE