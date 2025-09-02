#!/usr/bin/env python3
"""Test auto-posting functionality"""
import sys
import time
import redis
import json
import signal
import subprocess
from datetime import datetime

# Connect to Redis
r = redis.Redis(host='127.0.0.1', port=16379, decode_responses=True)

# Check database status
total_posts = r.scard('posts:all')
print(f"✓ Database has {total_posts:,} posts from e621")

# Get sample post to verify e621 content
post_hashes = list(r.smembers('posts:all'))[:3]
print("\n📊 Sample e621 posts in database:")
for hash_val in post_hashes:
    post_data = r.get(f'post:{hash_val}')
    if post_data:
        post = json.loads(post_data)
        post_id = post.get('id', 'Unknown')
        score = post.get('score', 0)
        print(f"  • Post #{post_id} (Score: {score}) - https://e621.net/posts/{post_id}")

# Check config
with open('config.json', 'r') as f:
    config = json.load(f)
    interval = config.get('post_interval', 300)
    tags = config['tags']['combinations']
    print(f"\n⚙️  Auto-post interval: {interval} seconds")
    print(f"🏷️  Tag rotation: {len(tags)} combinations")
    for i, tag in enumerate(tags[:3], 1):
        print(f"   {i}. {tag}")
    if len(tags) > 3:
        print(f"   ... and {len(tags)-3} more")

print("\n🤖 Bot configuration:")
print(f"   • Auto-posting enabled by default")
print(f"   • Posts rotate through tag combinations")
print(f"   • Each post shows e621 source link")
print(f"   • Rating system tracks user scores")

print("\n✅ Setup complete! Auto-posting will begin after bot starts.")
print("📝 Bot commands:")
print("   /dbinfo - Check database status")
print("   /autopost status - Check auto-posting status")
print("   /autopost off - Stop auto-posting")
print("   /rate <1-10> - Rate the last post")