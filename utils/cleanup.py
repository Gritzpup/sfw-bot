#!/usr/bin/env python3

"""
Cleanup script to manage memory and disk usage
Limits the project to 2GB total memory usage
"""

import sys
import os
import shutil
import glob
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.redis_manager import RedisManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class Cleanup:
    def __init__(self):
        self.project_dir = Path(__file__).parent.parent
        self.exports_dir = self.project_dir / 'e621_exports'
        self.redis_data_dir = self.project_dir / 'redis_data'
        self.logs_dir = self.project_dir / 'logs'
        
    def clean_csv_exports(self):
        """Delete all CSV export files to free disk space"""
        logger.info("Cleaning CSV export files...")
        
        csv_files = list(self.exports_dir.glob('*.csv.gz'))
        csv_files.extend(list(self.exports_dir.glob('*.csv')))
        
        total_size = 0
        for file in csv_files:
            try:
                size = file.stat().st_size
                total_size += size
                file.unlink()
                logger.info(f"  Deleted: {file.name} ({size / 1024 / 1024:.1f}MB)")
            except Exception as e:
                logger.warning(f"  Failed to delete {file.name}: {e}")
        
        if total_size > 0:
            logger.info(f"Freed {total_size / 1024 / 1024 / 1024:.2f}GB of disk space")
        
        # Keep the directory but empty
        if not self.exports_dir.exists():
            self.exports_dir.mkdir(exist_ok=True)
    
    def clean_old_logs(self, days=7):
        """Delete log files older than specified days"""
        logger.info(f"Cleaning logs older than {days} days...")
        
        if not self.logs_dir.exists():
            return
        
        cutoff_time = time.time() - (days * 24 * 60 * 60)
        
        for log_file in self.logs_dir.glob('*.log*'):
            try:
                if log_file.stat().st_mtime < cutoff_time:
                    log_file.unlink()
                    logger.info(f"  Deleted old log: {log_file.name}")
            except Exception as e:
                logger.warning(f"  Failed to delete {log_file.name}: {e}")
    
    def clean_temp_files(self):
        """Clean temporary files"""
        logger.info("Cleaning temporary files...")
        
        patterns = [
            '.temp_*.py',
            '*.pyc',
            '__pycache__',
            '.pytest_cache',
            '*.tmp'
        ]
        
        for pattern in patterns:
            for file in self.project_dir.glob(f'**/{pattern}'):
                try:
                    if file.is_file():
                        file.unlink()
                    elif file.is_dir():
                        shutil.rmtree(file)
                    logger.info(f"  Deleted: {file.name}")
                except Exception as e:
                    logger.warning(f"  Failed to delete {file}: {e}")
    
    def trim_redis_database(self, max_posts=10000):
        """Limit Redis database to a maximum number of posts"""
        logger.info(f"Trimming Redis database to {max_posts} posts...")
        
        try:
            redis = RedisManager(port=16379)
            
            # Get current post count
            total_posts = redis.redis_client.scard('posts:all')
            logger.info(f"  Current posts: {total_posts}")
            
            if total_posts <= max_posts:
                logger.info("  No trimming needed")
                return
            
            # Get all post hashes
            all_posts = list(redis.redis_client.smembers('posts:all'))
            
            # Get post dates for sorting (keep newest)
            posts_with_dates = []
            for post_hash in all_posts:
                post = redis.get_post(post_hash)
                if post:
                    created_at = post.get('created_at', '')
                    posts_with_dates.append((post_hash, created_at))
            
            # Sort by date (newest first)
            posts_with_dates.sort(key=lambda x: x[1], reverse=True)
            
            # Delete oldest posts
            posts_to_delete = posts_with_dates[max_posts:]
            
            for post_hash, _ in posts_to_delete:
                redis.redis_client.delete(f'post:{post_hash}')
                redis.redis_client.srem('posts:all', post_hash)
            
            logger.info(f"  Deleted {len(posts_to_delete)} old posts")
            
            # Also clean up orphaned keys
            self.clean_orphaned_redis_keys(redis)
            
        except Exception as e:
            logger.error(f"Failed to trim Redis: {e}")
    
    def clean_orphaned_redis_keys(self, redis):
        """Clean up orphaned Redis keys"""
        logger.info("Cleaning orphaned Redis keys...")
        
        try:
            # Clean up rating keys for deleted posts
            all_ratings = redis.redis_client.keys('rating:*')
            valid_posts = redis.redis_client.smembers('posts:all')
            
            orphaned_count = 0
            for rating_key in all_ratings:
                post_hash = rating_key.decode().replace('rating:', '')
                if post_hash.encode() not in valid_posts:
                    redis.redis_client.delete(rating_key)
                    orphaned_count += 1
            
            if orphaned_count > 0:
                logger.info(f"  Deleted {orphaned_count} orphaned rating keys")
            
            # Set TTL on cache keys
            cache_keys = redis.redis_client.keys('cache:*')
            for key in cache_keys:
                ttl = redis.redis_client.ttl(key)
                if ttl == -1:  # No TTL set
                    redis.redis_client.expire(key, 3600)  # 1 hour TTL
            
        except Exception as e:
            logger.warning(f"Error cleaning orphaned keys: {e}")
    
    def set_redis_memory_limit(self):
        """Ensure Redis memory limit is enforced"""
        logger.info("Checking Redis memory configuration...")
        
        try:
            redis = RedisManager(port=16379)
            
            # Get current memory usage
            info = redis.redis_client.info('memory')
            used_memory = info.get('used_memory_human', 'Unknown')
            max_memory = redis.redis_client.config_get('maxmemory')
            
            logger.info(f"  Current memory usage: {used_memory}")
            logger.info(f"  Max memory setting: {max_memory.get('maxmemory', 'Not set')}")
            
            # Force memory cleanup if needed
            if info.get('used_memory', 0) > 512 * 1024 * 1024:  # More than 512MB
                logger.warning("  Memory usage exceeds limit, forcing cleanup...")
                redis.redis_client.memory_purge()
                
        except Exception as e:
            logger.error(f"Failed to check Redis memory: {e}")
    
    def get_directory_size(self, path):
        """Get total size of a directory"""
        total = 0
        try:
            for entry in os.scandir(path):
                if entry.is_file():
                    total += entry.stat().st_size
                elif entry.is_dir():
                    total += self.get_directory_size(entry.path)
        except:
            pass
        return total
    
    def show_disk_usage(self):
        """Show disk usage of project directories"""
        logger.info("Project disk usage:")
        
        directories = {
            'Redis Data': self.redis_data_dir,
            'Exports': self.exports_dir,
            'Logs': self.logs_dir,
            'Database': self.project_dir / 'database',
            'Utils': self.project_dir / 'utils'
        }
        
        total_size = 0
        for name, path in directories.items():
            if path.exists():
                size = self.get_directory_size(path)
                total_size += size
                logger.info(f"  {name}: {size / 1024 / 1024:.1f}MB")
        
        logger.info(f"  TOTAL: {total_size / 1024 / 1024:.1f}MB")
    
    def full_cleanup(self):
        """Run full cleanup routine"""
        logger.info("="*50)
        logger.info("Starting full cleanup for 2GB memory limit...")
        logger.info("="*50)
        
        # Show current usage
        self.show_disk_usage()
        
        # Run cleanup steps
        self.clean_csv_exports()
        self.clean_old_logs()
        self.clean_temp_files()
        self.trim_redis_database()
        self.set_redis_memory_limit()
        
        # Show new usage
        logger.info("\nAfter cleanup:")
        self.show_disk_usage()
        
        logger.info("="*50)
        logger.info("Cleanup complete!")
        logger.info("="*50)

if __name__ == "__main__":
    cleanup = Cleanup()
    cleanup.full_cleanup()