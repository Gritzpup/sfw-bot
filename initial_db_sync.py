#!/usr/bin/env python3

"""
Initial Database Sync Script
Downloads and imports 5 years of e621 data filtered by our tags
"""

import sys
import os
import logging
import argparse
from datetime import datetime, timedelta

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
from database.db_sync import E621DatabaseSync
from utils.blacklist import BlacklistManager

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def main():
    parser = argparse.ArgumentParser(description='Initial E621 database sync')
    parser.add_argument('--years', type=int, default=1, help='Number of years of data to sync (default: 1)')
    parser.add_argument('--days', type=int, help='Number of days of data to sync (overrides --years)')
    parser.add_argument('--start-date', help='Start date in YYYY-MM-DD format')
    parser.add_argument('--end-date', help='End date in YYYY-MM-DD format (default: today)')
    parser.add_argument('--limit', type=int, help='Maximum number of posts to import')
    parser.add_argument('--no-confirm', action='store_true', help='Skip confirmation prompt (for automated runs)')
    args = parser.parse_args()
    
    try:
        # Initialize components
        logger.info("Initializing components...")
        redis_manager = RedisManager()
        db_sync = E621DatabaseSync()
        blacklist_manager = BlacklistManager(redis_manager)
        
        # Check Redis connection
        health = redis_manager.health_check()
        if not health.get('connected'):
            logger.error("❌ Redis is not connected! Start Redis first with: redis-server redis.conf")
            return 1
        
        logger.info(f"✅ Redis connected - Memory used: {health.get('memory_used')}")
        
        # Get current database stats
        stats = redis_manager.get_stats()
        logger.info(f"Current database: {stats.get('total_posts', 0)} posts, {stats.get('blacklisted_posts', 0)} blacklisted")
        
        # Determine date range
        if args.start_date and args.end_date:
            start_date = datetime.strptime(args.start_date, '%Y-%m-%d')
            end_date = datetime.strptime(args.end_date, '%Y-%m-%d')
        else:
            end_date = datetime.now()
            if args.days:
                start_date = end_date - timedelta(days=args.days)
            else:
                start_date = end_date - timedelta(days=args.years * 365)
        
        logger.info(f"📅 Syncing data from {start_date.date()} to {end_date.date()}")
        
        if args.limit:
            logger.info(f"📊 Limiting import to {args.limit} posts")
        
        # Confirmation prompt (skip if --no-confirm flag is set)
        if not args.no_confirm:
            response = input(f"\n⚠️  This will download and process approximately {(end_date - start_date).days} days of data.\nContinue? (y/n): ")
            if response.lower() != 'y':
                logger.info("Sync cancelled")
                return 0
        
        logger.info("\n🔄 Starting sync... This may take a while")
        logger.info("=" * 50)
        
        # Perform sync
        current_date = end_date
        total_processed = 0
        consecutive_failures = 0
        max_consecutive_failures = 60  # Skip up to 60 days of missing data
        found_any_data = False
        
        while current_date >= start_date:
            date_str = current_date.strftime('%Y-%m-%d')
            logger.info(f"\n📥 Processing {date_str}...")
            
            # Download export
            filepath = db_sync.download_export(date_str, 'posts')
            
            if filepath:
                # Reset consecutive failures counter when we find data
                consecutive_failures = 0
                found_any_data = True
                
                # Process the file
                db_sync.process_posts_file(filepath)
                
                # Update stats
                total_processed += db_sync.processed_count
                logger.info(f"  Processed: {db_sync.processed_count}")
                logger.info(f"  Filtered out: {db_sync.filtered_count}")
                logger.info(f"  Blacklisted: {db_sync.blacklisted_count}")
                
                # Check limit
                if args.limit:
                    current_posts = redis_manager.redis_client.scard('posts:all')
                    if current_posts >= args.limit:
                        logger.info(f"\n✅ Reached post limit ({current_posts} posts)")
                        break
                
                # Update last sync time
                redis_manager.redis_client.set('sync:last_update', datetime.now().isoformat())
            else:
                logger.warning(f"  No data available for {date_str}")
                consecutive_failures += 1
                
                # If we haven't found any data yet and have many failures, skip faster
                if not found_any_data and consecutive_failures > max_consecutive_failures:
                    logger.info(f"⏩ No recent exports found, jumping back {consecutive_failures} days...")
                    current_date -= timedelta(days=consecutive_failures)
                    consecutive_failures = 0  # Reset counter
                    continue
            
            # Move to previous day
            current_date -= timedelta(days=1)
        
        logger.info("\n" + "=" * 50)
        logger.info("🧹 Performing post-sync cleanup...")
        
        # Sync blacklist with config
        import json
        with open('config.json', 'r') as f:
            config = json.load(f)
        
        blacklist_results = blacklist_manager.sync_with_config(config)
        logger.info(f"  Blacklist sync: {blacklist_results}")
        
        # Prune blacklisted content
        prune_results = blacklist_manager.prune_database()
        logger.info(f"  Pruned from database: {prune_results}")
        
        # Final stats
        final_stats = redis_manager.get_stats()
        
        logger.info("\n" + "=" * 50)
        logger.info("✅ SYNC COMPLETE!")
        logger.info(f"  Total posts in database: {final_stats.get('total_posts', 0):,}")
        logger.info(f"  Blacklisted posts: {final_stats.get('blacklisted_posts', 0):,}")
        logger.info(f"  Database size: {final_stats.get('database_size', 'Unknown')}")
        logger.info(f"  Total processed: {total_processed:,}")
        
        return 0
        
    except KeyboardInterrupt:
        logger.info("\n\n⚠️  Sync interrupted by user")
        return 1
    except Exception as e:
        logger.error(f"\n❌ Error during sync: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    exit_code = main()
    if exit_code == 0:
        print("\n🎉 Database is ready! Start the bot with: ./start_redis_bot.sh")
    exit(exit_code)