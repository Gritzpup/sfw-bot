#!/usr/bin/env python3

"""
Sync database with posts matching configured tags
"""

import sys
import os
import time
import json
import requests
import logging
from datetime import datetime

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
from database.data_processor import DataProcessor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def fetch_posts_from_api(tags, limit=320, before_id=None):
    """Fetch posts from e621 API with specific tags"""
    base_url = "https://e621.net/posts.json"
    headers = {
        'User-Agent': 'NSFWBot/3.0 Redis (by gritzpup)'
    }
    
    params = {
        'tags': tags,
        'limit': limit
    }
    
    if before_id:
        params['page'] = f'b{before_id}'
    
    try:
        response = requests.get(base_url, params=params, headers=headers, timeout=30)  # 30 second timeout
        response.raise_for_status()
        
        posts = response.json().get('posts', [])
        logger.info(f"Fetched {len(posts)} posts for tags: {tags}")
        
        # Convert posts to match database format
        converted_posts = []
        for post in posts:
            # Handle new API format where score is a dict
            score_data = post.get('score', {})
            if isinstance(score_data, dict):
                score_total = score_data.get('total', 0)
            else:
                score_total = score_data
            
            # Skip low quality posts
            if score_total < -50:
                continue
            
            # Convert to database format
            converted_post = {
                'id': post.get('id'),
                'md5': post.get('file', {}).get('md5'),
                'file_url': post.get('file', {}).get('url'),
                'preview_url': post.get('preview', {}).get('url'),
                'score': score_total,
                'fav_count': post.get('fav_count', 0),
                'rating': post.get('rating'),
                'tags': post.get('tags', {}),
                'artist': post.get('tags', {}).get('artist', []),
                'file_ext': post.get('file', {}).get('ext'),
                'file_size': post.get('file', {}).get('size'),
                'image_width': post.get('file', {}).get('width'),
                'image_height': post.get('file', {}).get('height'),
                'created_at': post.get('created_at')
            }
            converted_posts.append(converted_post)
        
        return converted_posts
        
    except requests.Timeout:
        logger.warning(f"Request timed out for tags: {tags}")
        return []
    except requests.RequestException as e:
        logger.error(f"Network error fetching from API: {e}")
        return []
    except Exception as e:
        logger.error(f"Error fetching from API: {e}")
        return []

def main():
    # Check for continuous mode
    continuous = '--continuous' in sys.argv
    
    if continuous:
        logger.info("Starting tag-based database sync in CONTINUOUS mode...")
    else:
        logger.info("Starting tag-based database sync...")
    
    # Load config
    with open('config.json', 'r') as f:
        config = json.load(f)
    
    tag_combinations = config['tags']['combinations']
    logger.info(f"Found {len(tag_combinations)} tag combinations to sync")
    
    # Initialize Redis and DataProcessor
    redis_manager = RedisManager(port=16379)
    data_processor = DataProcessor(config)
    
    # Check connection
    health = redis_manager.health_check()
    if not health.get('connected'):
        logger.error("Redis not connected! Start the bot first with: npm run dev")
        return 1
    
    logger.info(f"Redis connected - Current posts: {redis_manager.redis_client.scard('posts:all')}")
    
    # Main sync loop
    while True:
        total_added = 0
        posts_per_tag = 100
        max_sync_time = 300 if continuous else 120  # 5 minutes in continuous, 2 minutes otherwise
        start_time = time.time()
        
        for tag_combo in tag_combinations:
            # Check if we've exceeded max sync time (only in non-continuous mode)
            if not continuous and time.time() - start_time > max_sync_time:
                logger.warning(f"Sync time limit reached ({max_sync_time}s), stopping...")
                break
            
            logger.info(f"\nFetching posts for: {tag_combo}")
            
            all_posts = []
            last_id = None
            pages_fetched = 0
            max_pages = 2 if continuous else 1  # More pages in continuous mode
            
            while pages_fetched < max_pages:
                posts = fetch_posts_from_api(tag_combo, limit=100, before_id=last_id)
                
                if not posts:
                    break
                
                all_posts.extend(posts)
                last_id = posts[-1]['id'] if posts else None
                pages_fetched += 1
                
                # Rate limiting
                time.sleep(1)
            
            logger.info(f"  Found {len(all_posts)} posts for {tag_combo}")
            
            # Store posts in Redis (with blacklist filtering)
            stored = 0
            blacklisted = 0
            for post in all_posts:
                if post.get('md5') and post.get('file_url'):
                    # Check blacklist
                    is_blacklisted, reason = data_processor.contains_blacklisted_content(post)
                    if is_blacklisted:
                        blacklisted += 1
                        continue
                        
                    try:
                        redis_manager.store_post(post)
                        stored += 1
                    except Exception as e:
                        logger.warning(f"Failed to store post {post.get('id')}: {e}")
            
            total_added += stored
            logger.info(f"  Stored {stored} posts in database")
            if blacklisted > 0:
                logger.info(f"  Filtered out {blacklisted} blacklisted posts")
            
            # Rate limiting between tag combinations
            time.sleep(2)
    
        # Final stats for this sync cycle
        final_count = redis_manager.redis_client.scard('posts:all')
        logger.info("\n" + "="*50)
        logger.info(f"✅ Sync cycle complete!")
        logger.info(f"  Added {total_added} new posts this cycle")
        logger.info(f"  Total posts in database: {final_count}")
        
        # Update sync timestamp
        redis_manager.redis_client.set('sync:last_api_update', datetime.now().isoformat())
        redis_manager.redis_client.set('sync:last_tag_api_update', datetime.now().isoformat())
        
        if not continuous:
            break  # Exit loop if not in continuous mode
        
        # In continuous mode, wait before next cycle
        logger.info("Waiting 5 minutes before next sync cycle...")
        time.sleep(300)  # 5 minutes between cycles
    
    return 0

if __name__ == "__main__":
    exit(main())