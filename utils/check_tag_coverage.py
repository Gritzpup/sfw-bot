#!/usr/bin/env python3

"""
Check if database has posts matching configured tags
"""

import sys
import os
import json
import random

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.redis_manager import RedisManager

def check_tag_coverage():
    """Check if database has posts matching configured tags"""
    try:
        # Load config
        with open('config.json', 'r') as f:
            config = json.load(f)
        
        tag_combinations = config['tags']['combinations']
        
        # Connect to Redis
        redis_manager = RedisManager(port=16379)
        
        # Check if Redis is connected
        if not redis_manager.health_check().get('connected'):
            print(json.dumps({
                'error': 'Redis not connected',
                'needs_sync': False
            }))
            return
        
        # Get all posts
        all_posts = redis_manager.redis_client.smembers('posts:all')
        total_posts = len(all_posts)
        
        # Check how many posts match our tags
        matching_posts = 0
        tag_coverage = {}
        
        # Sample posts to check (check up to 500 or all if less)
        sample_size = min(500, total_posts)
        sample_posts = random.sample(list(all_posts), sample_size) if total_posts > 0 else []
        
        for post_hash in sample_posts:
            post = redis_manager.get_post(post_hash)
            if post and 'tags' in post:
                post_tags = []
                for category in post['tags'].values():
                    if isinstance(category, list):
                        post_tags.extend(category)
                
                post_tags_str = ' '.join(post_tags).lower()
                
                # Check each tag combination
                for tag_combo in tag_combinations:
                    combo_tags = tag_combo.lower().split()
                    # Check if all tags in combo are present
                    if all(tag in post_tags_str for tag in combo_tags):
                        matching_posts += 1
                        tag_coverage[tag_combo] = tag_coverage.get(tag_combo, 0) + 1
                        break  # Count each post only once
        
        # Estimate total matching posts
        if sample_size > 0:
            estimated_matching = int((matching_posts / sample_size) * total_posts)
        else:
            estimated_matching = 0
        
        # Determine if we need sync
        needs_sync = False
        reason = ""
        
        if total_posts == 0:
            needs_sync = True
            reason = "Database is empty"
        elif estimated_matching < 100:  # Less than 100 matching posts
            needs_sync = True
            reason = f"Only ~{estimated_matching} posts match configured tags"
        elif len(tag_coverage) < len(tag_combinations) / 2:  # Less than half of tags have content
            needs_sync = True
            reason = f"Only {len(tag_coverage)}/{len(tag_combinations)} tag combinations have content"
        
        result = {
            'total_posts': total_posts,
            'sample_size': sample_size,
            'matching_sample': matching_posts,
            'estimated_matching': estimated_matching,
            'tag_coverage': tag_coverage,
            'needs_sync': needs_sync,
            'reason': reason
        }
        
        print(json.dumps(result))
        
    except Exception as e:
        print(json.dumps({
            'error': str(e),
            'needs_sync': False
        }))

if __name__ == "__main__":
    check_tag_coverage()