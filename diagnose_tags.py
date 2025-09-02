#!/usr/bin/env python3

"""
Comprehensive diagnostic for tag syncing issues
"""

import os
import sys
import json
import requests
import random

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
from database.data_processor import DataProcessor

print("="*60)
print("TAG SYNC DIAGNOSTIC")
print("="*60)

# Step 1: Load configuration
print("\n1️⃣ CONFIGURATION CHECK")
print("-"*40)

with open('config.json', 'r') as f:
    config = json.load(f)

print("Tag combinations configured:")
for i, tags in enumerate(config['tags']['combinations'][:10], 1):
    print(f"  {i:2}. {tags}")

if len(config['tags']['combinations']) > 10:
    print(f"  ... and {len(config['tags']['combinations'])-10} more")

# Step 2: Check Redis
print("\n2️⃣ DATABASE CHECK")
print("-"*40)

try:
    redis = RedisManager(port=16379)
    total_posts = redis.redis_client.scard('posts:all')
    print(f"✅ Redis connected")
    print(f"   Total posts in database: {total_posts}")
    
    if total_posts == 0:
        print("❌ Database is empty - no posts stored")
    else:
        # Sample posts to check their structure
        all_posts = list(redis.redis_client.smembers('posts:all'))
        sample_size = min(100, len(all_posts))
        sampled = random.sample(all_posts, sample_size)
        
        # Analyze post structure
        has_file_url = 0
        has_tags = 0
        matching_tags = 0
        
        print(f"\n   Analyzing {sample_size} random posts...")
        
        for post_hash in sampled:
            post = redis.get_post(post_hash)
            if post:
                if post.get('file_url'):
                    has_file_url += 1
                
                if 'tags' in post:
                    has_tags += 1
                    
                    # Check if matches configured tags
                    post_tags = []
                    for category in post['tags'].values():
                        if isinstance(category, list):
                            post_tags.extend(category)
                    
                    post_tags_str = ' '.join(post_tags).lower()
                    
                    for tag_combo in config['tags']['combinations']:
                        combo_tags = tag_combo.lower().split()
                        if all(tag in post_tags_str for tag in combo_tags):
                            matching_tags += 1
                            break
        
        print(f"   Posts with file_url: {has_file_url}/{sample_size}")
        print(f"   Posts with tags: {has_tags}/{sample_size}")
        print(f"   Posts matching your tags: {matching_tags}/{sample_size}")
        
        if matching_tags == 0:
            print("\n   ❌ NO POSTS MATCH YOUR CONFIGURED TAGS!")
            print("      This is why auto-posting isn't finding anything")
        
        # Show sample post structure
        if sampled:
            sample_post = redis.get_post(sampled[0])
            if sample_post:
                print(f"\n   Sample post structure:")
                print(f"   - Keys: {list(sample_post.keys())[:10]}")
                if 'tags' in sample_post:
                    tag_categories = list(sample_post['tags'].keys())
                    print(f"   - Tag categories: {tag_categories}")
                    
                    # Show sample tags
                    for cat in tag_categories[:2]:
                        if isinstance(sample_post['tags'][cat], list):
                            print(f"     {cat}: {sample_post['tags'][cat][:5]}")
                            
except Exception as e:
    print(f"❌ Redis error: {e}")
    print("   Make sure Redis is running (npm run dev)")
    sys.exit(1)

# Step 3: Test API
print("\n3️⃣ E621 API TEST")
print("-"*40)

test_tag = config['tags']['combinations'][0]
print(f"Testing with tag: '{test_tag}'")

try:
    url = "https://e621.net/posts.json"
    headers = {'User-Agent': 'NSFWBot/3.0 (by gritzpup)'}
    params = {'tags': test_tag, 'limit': 10}
    
    response = requests.get(url, headers=headers, params=params, timeout=10)
    data = response.json()
    posts = data.get('posts', [])
    
    print(f"✅ API responded with {len(posts)} posts")
    
    if posts:
        # Analyze first post
        post = posts[0]
        print(f"\n   First post from API:")
        print(f"   - ID: {post.get('id')}")
        print(f"   - Score: {post.get('score', {}).get('total', 0) if isinstance(post.get('score'), dict) else post.get('score', 0)}")
        print(f"   - File URL exists: {bool(post.get('file', {}).get('url'))}")
        
        # Check tags
        api_tags = []
        for category in post.get('tags', {}).values():
            if isinstance(category, list):
                api_tags.extend(category)
        
        print(f"   - Total tags: {len(api_tags)}")
        print(f"   - Has 'gay' tag: {'gay' in api_tags}")
        print(f"   - Has 'male' tag: {'male' in api_tags}")
        print(f"   - Has 'male/male' tag: {'male/male' in api_tags}")
        
        # Show some tags
        print(f"   - Sample tags: {', '.join(api_tags[:15])}")
    else:
        print("   ⚠️ No posts returned for this tag!")
        print("      The tag might be too specific or have no results")
        
except requests.Timeout:
    print("❌ API request timed out")
except Exception as e:
    print(f"❌ API error: {e}")

# Step 4: Test data processor
print("\n4️⃣ TAG MATCHING LOGIC TEST")
print("-"*40)

processor = DataProcessor(config)

# Test tag matching
test_cases = [
    "gay male male/male anthro canine",
    "male solo",
    "female straight",
    "gay furry dragon male/male"
]

print("Testing if these tag strings match your config:")
for test in test_cases:
    matches = processor.matches_tags(test)
    symbol = "✅" if matches else "❌"
    print(f"  {symbol} '{test}' -> {matches}")

# Step 5: Recommendations
print("\n5️⃣ RECOMMENDATIONS")
print("-"*40)

if total_posts == 0:
    print("📌 Your database is empty. Run:")
    print("   npm run sync:tags")
elif matching_tags == 0:
    print("📌 Database has posts but none match your tags. Run:")
    print("   npm run sync:tags")
    print("\n   This will fetch posts from e621 that match your configured tags")
else:
    print("✅ Database has matching posts")
    print("   If auto-posting still isn't working, check:")
    print("   - Bot is running (npm run dev)")
    print("   - Check logs for errors")

print("\n📝 Quick fixes:")
print("1. Sync posts with your tags: npm run sync:tags")
print("2. Quick sync (fast): npm run sync:quick")
print("3. Check memory: npm run memory")
print("4. Clean database: npm run cleanup")
print("5. Test posting: npm run test:post")

print("\n" + "="*60)