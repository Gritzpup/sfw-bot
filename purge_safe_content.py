#!/usr/bin/env python3

"""
Purge safe-rated content from the database
"""

import sys
import os

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def main():
    logger.info("Purging safe-rated content from database...")
    
    # Initialize Redis
    redis_manager = RedisManager(port=16379)
    
    # Check connection
    health = redis_manager.health_check()
    if not health.get('connected'):
        logger.error("Redis not connected! Start the bot first with: npm run dev")
        return 1
    
    initial_count = redis_manager.redis_client.scard('posts:all')
    logger.info(f"Initial posts in database: {initial_count}")
    
    # Get all post hashes
    all_posts = redis_manager.redis_client.smembers('posts:all')
    
    removed = 0
    checked = 0
    
    for post_hash in all_posts:
        checked += 1
        post = redis_manager.get_post(post_hash)
        
        if post and post.get('rating') == 's':
            # Remove safe-rated post
            redis_manager.redis_client.srem('posts:all', post_hash)
            redis_manager.redis_client.delete(f'post:{post_hash}')
            removed += 1
            logger.info(f"Removed safe-rated post: {post.get('id')}")
        
        if checked % 100 == 0:
            logger.info(f"Checked {checked}/{initial_count} posts...")
    
    final_count = redis_manager.redis_client.scard('posts:all')
    
    logger.info("\n" + "="*50)
    logger.info(f"✅ Purge complete!")
    logger.info(f"  Removed {removed} safe-rated posts")
    logger.info(f"  Final posts in database: {final_count}")
    
    return 0

if __name__ == "__main__":
    exit(main())