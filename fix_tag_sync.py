#!/usr/bin/env python3

"""
Fix tag syncing issues - fetch posts that actually match configured tags
"""

import sys
import os
import json
import requests
import logging
import time

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def fetch_with_fallback(tags, limit=50):
    """Fetch posts with fallback strategies if tags are too specific"""
    base_url = "https://e621.net/posts.json"
    headers = {
        'User-Agent': 'NSFWBot/3.0 Redis (by gritzpup)'
    }
    
    # Try different tag strategies
    tag_strategies = [
        tags,  # Original tags
        tags.replace('gay ', ''),  # Without 'gay' prefix
        ' '.join(tags.split()[:2]),  # First 2 words only
        tags.split()[0] if tags else 'male'  # First word only
    ]
    
    for strategy_tags in tag_strategies:
        if not strategy_tags:
            continue
            
        params = {
            'tags': strategy_tags,
            'limit': limit
        }
        
        logger.info(f"  Trying: {strategy_tags}")
        
        try:
            response = requests.get(base_url, params=params, headers=headers, timeout=15)
            response.raise_for_status()
            
            posts = response.json().get('posts', [])
            
            if posts:
                logger.info(f"    ✅ Found {len(posts)} posts")
                return posts, strategy_tags
            else:
                logger.info(f"    ❌ No posts found")
                
        except Exception as e:
            logger.warning(f"    Error: {e}")
        
        time.sleep(1)  # Rate limiting
    
    return [], None

def convert_post(post):
    """Convert API post to database format"""
    # Handle score format
    score_data = post.get('score', {})
    if isinstance(score_data, dict):
        score_total = score_data.get('total', 0)
    else:
        score_total = score_data
    
    # Handle fav_count format
    fav_data = post.get('fav_count', 0)
    if isinstance(fav_data, dict):
        fav_count = fav_data.get('total', 0)
    else:
        fav_count = fav_data
    
    return {
        'id': post.get('id'),
        'md5': post.get('file', {}).get('md5'),
        'file_url': post.get('file', {}).get('url'),  # Critical for images!
        'preview_url': post.get('preview', {}).get('url'),
        'score': score_total,
        'fav_count': fav_count,
        'rating': post.get('rating'),
        'tags': post.get('tags', {}),  # Keep full tag structure
        'artist': post.get('tags', {}).get('artist', []),
        'file_ext': post.get('file', {}).get('ext'),
        'file_size': post.get('file', {}).get('size'),
        'image_width': post.get('file', {}).get('width'),
        'image_height': post.get('file', {}).get('height'),
        'created_at': post.get('created_at')
    }

def main():
    print("="*60)
    print("FIXING TAG SYNC - Fetching posts that match your tags")
    print("="*60)
    
    # Load config
    with open('config.json', 'r') as f:
        config = json.load(f)
    
    # Initialize Redis
    try:
        redis_manager = RedisManager(port=16379)
        if not redis_manager.health_check().get('connected'):
            print("❌ Redis not connected. Start the bot first: npm run dev")
            return 1
    except Exception as e:
        print(f"❌ Redis error: {e}")
        print("   Start the bot first: npm run dev")
        return 1
    
    # Current database status
    current_posts = redis_manager.redis_client.scard('posts:all')
    print(f"\n📊 Current database: {current_posts} posts")
    
    # Process each tag combination
    total_added = 0
    successful_tags = []
    failed_tags = []
    
    print(f"\n🔄 Processing {len(config['tags']['combinations'])} tag combinations...")
    print("-"*40)
    
    for i, tag_combo in enumerate(config['tags']['combinations'], 1):
        print(f"\n[{i}/{len(config['tags']['combinations'])}] {tag_combo}")
        
        # Fetch with fallback strategies
        posts, used_tags = fetch_with_fallback(tag_combo, limit=30)
        
        if posts:
            # Convert and store posts
            stored = 0
            for post in posts:
                converted = convert_post(post)
                
                # Only store if has file URL (needed for images!)
                if converted.get('md5') and converted.get('file_url'):
                    try:
                        redis_manager.store_post(converted)
                        stored += 1
                    except Exception as e:
                        logger.debug(f"Store error: {e}")
            
            if stored > 0:
                total_added += stored
                successful_tags.append(f"{tag_combo} → {used_tags} ({stored} posts)")
                print(f"    ✅ Stored {stored} posts")
            else:
                failed_tags.append(tag_combo)
                print(f"    ⚠️ No valid posts to store")
        else:
            failed_tags.append(tag_combo)
            print(f"    ❌ No posts found with any strategy")
        
        # Rate limiting
        time.sleep(1)
        
        # Stop after getting enough posts
        if total_added >= 500:
            print(f"\n✋ Stopping - reached 500 posts limit")
            break
    
    # Final report
    print("\n" + "="*60)
    print("SYNC COMPLETE")
    print("="*60)
    
    new_total = redis_manager.redis_client.scard('posts:all')
    print(f"\n📊 Results:")
    print(f"   Previous posts: {current_posts}")
    print(f"   New posts added: {total_added}")
    print(f"   Total posts now: {new_total}")
    
    if successful_tags:
        print(f"\n✅ Successful tags ({len(successful_tags)}):")
        for tag in successful_tags[:10]:
            print(f"   • {tag}")
        if len(successful_tags) > 10:
            print(f"   ... and {len(successful_tags)-10} more")
    
    if failed_tags:
        print(f"\n❌ Failed tags ({len(failed_tags)}):")
        for tag in failed_tags[:5]:
            print(f"   • {tag}")
        if len(failed_tags) > 5:
            print(f"   ... and {len(failed_tags)-5} more")
    
    if total_added > 0:
        print(f"\n✅ SUCCESS: Added {total_added} posts to database!")
        print("   Auto-posting should now work properly")
    else:
        print("\n❌ PROBLEM: No posts were added")
        print("   Your tags might be too specific or have no results")
        print("\n   Try simpler tags in config.json like:")
        print('   "combinations": ["male", "furry", "anthro"]')
    
    print("\n📝 Next steps:")
    print("1. Test auto-posting: npm run test:post")
    print("2. Check memory: npm run memory")
    print("3. Start bot: npm run dev")
    
    return 0

if __name__ == "__main__":
    exit(main())