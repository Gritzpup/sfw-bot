#!/usr/bin/env python3

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
import json

def debug_posts():
    redis = RedisManager()
    
    # Get posts
    all_posts = list(redis.redis_client.smembers('posts:all'))
    print(f"Total posts in Redis: {len(all_posts)}")
    
    if not all_posts:
        print("No posts found!")
        return
    
    # Check the raw data of first post
    first_hash = all_posts[0]
    if isinstance(first_hash, bytes):
        first_hash = first_hash.decode('utf-8')
    
    print(f"\nDEBUGGING Post hash: {first_hash}")
    print("-" * 50)
    
    # Get raw Redis data
    key = f"post:hash:{first_hash}"
    raw_data = redis.redis_client.hgetall(key)
    
    print("Raw Redis data fields:")
    for field, value in raw_data.items():
        field_name = field.decode('utf-8') if isinstance(field, bytes) else field
        value_str = value.decode('utf-8') if isinstance(value, bytes) else value
        
        # Truncate long values
        if len(str(value_str)) > 100:
            value_str = str(value_str)[:100] + "..."
        
        print(f"  {field_name}: {value_str}")
    
    print("\n" + "-" * 50)
    print("Using get_post method:")
    post = redis.get_post(first_hash)
    
    if post:
        print(f"  ID: {post.get('id', 'MISSING')}")
        print(f"  file_url: {post.get('file_url', 'MISSING')}")
        print(f"  tag_string: {post.get('tag_string', 'MISSING')[:100] if post.get('tag_string') else 'MISSING'}")
        print(f"  Has 'gay' tag: {'gay' in post.get('tag_string', '').lower()}")
        print(f"  Has 'male' tag: {'male' in post.get('tag_string', '').lower()}")
    else:
        print("  ERROR: get_post returned None!")

if __name__ == "__main__":
    debug_posts()