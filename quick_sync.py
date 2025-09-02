#!/usr/bin/env python3

"""
Quick sync to get a small number of posts for immediate use
"""

import sys
import os
import json
import requests
import logging
from datetime import datetime

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def quick_fetch(tags, limit=20):
    """Quickly fetch a small number of posts"""
    base_url = "https://e621.net/posts.json"
    headers = {
        'User-Agent': 'NSFWBot/3.0 Redis (by gritzpup)'
    }
    
    params = {
        'tags': tags,
        'limit': limit
    }
    
    try:
        response = requests.get(base_url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        
        posts = response.json().get('posts', [])
        
        # Convert posts to database format
        converted_posts = []
        for post in posts:
            # Handle new API format where score is a dict
            score_data = post.get('score', {})
            if isinstance(score_data, dict):
                score_total = score_data.get('total', 0)
            else:
                score_total = score_data
            
            # Skip very low quality posts
            if score_total < -20:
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
            
            if converted_post.get('file_url'):  # Only add if has file URL
                converted_posts.append(converted_post)
        
        return converted_posts
        
    except Exception as e:
        logger.error(f"Error fetching from API: {e}")
        return []

def main():
    logger.info("Quick sync - fetching minimal posts for immediate use...")
    
    # Load config
    with open('config.json', 'r') as f:
        config = json.load(f)
    
    tag_combinations = config['tags']['combinations'][:3]  # Only first 3 tags
    
    # Initialize Redis
    redis_manager = RedisManager(port=16379)
    
    # Check connection
    if not redis_manager.health_check().get('connected'):
        logger.error("Redis not connected")
        return 1
    
    total_added = 0
    
    for tag_combo in tag_combinations:
        logger.info(f"Quick fetch: {tag_combo}")
        
        posts = quick_fetch(tag_combo, limit=20)
        
        if posts:
            # Store posts in Redis
            for post in posts:
                if post.get('md5') and post.get('file_url'):
                    try:
                        redis_manager.store_post(post)
                        total_added += 1
                    except:
                        pass
            
            logger.info(f"  Added {len(posts)} posts")
    
    logger.info(f"Quick sync complete - added {total_added} posts")
    return 0

if __name__ == "__main__":
    exit(main())