#!/usr/bin/env python3

"""
Automatic fix script that ensures database has proper content
Runs during startup to guarantee everything works
"""

import sys
import os
import json
import time
import logging
import requests
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.redis_manager import RedisManager
from database.data_processor import DataProcessor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class AutoFix:
    def __init__(self):
        self.config = self._load_config()
        self.redis = None
        self.minimum_posts = 100  # Minimum posts needed to work properly
        
    def _load_config(self):
        """Load configuration"""
        with open('config.json', 'r') as f:
            return json.load(f)
    
    def connect_redis(self):
        """Connect to Redis"""
        try:
            self.redis = RedisManager(port=16379)
            return self.redis.health_check().get('connected', False)
        except:
            return False
    
    def check_database_health(self):
        """Check if database has enough matching posts"""
        if not self.redis:
            return False, "Redis not connected"
        
        total_posts = self.redis.redis_client.scard('posts:all')
        
        if total_posts == 0:
            return False, "Database is empty"
        
        # Sample posts to check tag matches
        matching = 0
        sample_size = min(200, total_posts)
        all_posts = list(self.redis.redis_client.smembers('posts:all'))[:sample_size]
        
        processor = DataProcessor(self.config)
        
        for post_hash in all_posts:
            post = self.redis.get_post(post_hash)
            if post and 'tags' in post:
                # Build tag string
                post_tags = []
                for category in post['tags'].values():
                    if isinstance(category, list):
                        post_tags.extend(category)
                
                post_tag_str = ' '.join(post_tags)
                
                # Check if matches ANY configured tag
                for tag_combo in self.config['tags']['combinations']:
                    if processor.matches_tags(post_tag_str, tag_combo):
                        matching += 1
                        break
        
        # Estimate total matching
        estimated_matching = int((matching / sample_size) * total_posts) if sample_size > 0 else 0
        
        if estimated_matching < self.minimum_posts:
            return False, f"Only ~{estimated_matching} posts match your tags (need {self.minimum_posts}+)"
        
        return True, f"~{estimated_matching} posts match your tags"
    
    def fetch_posts_for_tag(self, tag, limit=50):
        """Fetch posts from e621 API for a specific tag"""
        url = "https://e621.net/posts.json"
        headers = {'User-Agent': 'NSFWBot/3.0 (by gritzpup)'}
        
        # Simplify tag if complex
        simplified_tag = tag
        if ' ' in tag:
            # Try just the last word for complex tags
            parts = tag.split()
            if 'gay' in parts:
                parts.remove('gay')
            simplified_tag = ' '.join(parts) if parts else 'male'
        
        params = {'tags': simplified_tag, 'limit': limit}
        
        try:
            response = requests.get(url, params=params, headers=headers, timeout=10)
            response.raise_for_status()
            posts = response.json().get('posts', [])
            
            # Convert to database format
            converted = []
            for post in posts:
                # Handle score format
                score_data = post.get('score', {})
                score = score_data.get('total', 0) if isinstance(score_data, dict) else score_data
                
                # Skip very low quality
                if score < -50:
                    continue
                
                converted_post = {
                    'id': post.get('id'),
                    'md5': post.get('file', {}).get('md5'),
                    'file_url': post.get('file', {}).get('url'),
                    'preview_url': post.get('preview', {}).get('url'),
                    'score': score,
                    'fav_count': post.get('fav_count', 0),
                    'rating': post.get('rating'),
                    'tags': post.get('tags', {}),
                    'artist': post.get('tags', {}).get('artist', []),
                    'file_ext': post.get('file', {}).get('ext'),
                    'created_at': post.get('created_at')
                }
                
                if converted_post.get('file_url'):
                    converted.append(converted_post)
            
            return converted
            
        except Exception as e:
            logger.warning(f"API error for '{simplified_tag}': {e}")
            return []
    
    def auto_fix_database(self):
        """Automatically fix database to ensure it has matching posts"""
        logger.info("Running automatic database fix...")
        
        # Check current state
        healthy, message = self.check_database_health()
        logger.info(f"Database status: {message}")
        
        if healthy:
            logger.info("✅ Database is healthy, no fix needed")
            return True
        
        logger.info("🔧 Fixing database by fetching matching posts...")
        
        # Fetch posts for each tag combination
        total_added = 0
        tags_to_try = self.config['tags']['combinations'][:5]  # First 5 tags
        
        # Add some generic fallback tags
        fallback_tags = ['male', 'furry', 'anthro', 'male/male']
        
        for tag in tags_to_try + fallback_tags:
            if total_added >= self.minimum_posts:
                break
                
            logger.info(f"  Fetching: {tag}")
            posts = self.fetch_posts_for_tag(tag, limit=30)
            
            if posts:
                stored = 0
                for post in posts:
                    if post.get('md5'):
                        try:
                            self.redis.store_post(post)
                            stored += 1
                        except:
                            pass
                
                total_added += stored
                logger.info(f"    Added {stored} posts")
            
            time.sleep(1)  # Rate limiting
        
        # Final check
        healthy, message = self.check_database_health()
        logger.info(f"Final status: {message}")
        
        if healthy:
            logger.info(f"✅ Database fixed! Added {total_added} posts")
            return True
        else:
            logger.warning(f"⚠️ Database still unhealthy after adding {total_added} posts")
            logger.warning("   Consider using simpler tags in config.json")
            return False
    
    def ensure_file_urls(self):
        """Ensure posts have file_urls for images"""
        logger.info("Checking file URLs...")
        
        all_posts = list(self.redis.redis_client.smembers('posts:all'))[:100]
        missing_urls = 0
        
        for post_hash in all_posts:
            post = self.redis.get_post(post_hash)
            if post and not post.get('file_url'):
                missing_urls += 1
                
                # Try to fix by extracting from file object
                if 'file' in post and isinstance(post['file'], dict):
                    file_url = post['file'].get('url')
                    if file_url:
                        post['file_url'] = file_url
                        self.redis.store_post(post)
        
        if missing_urls > 0:
            logger.info(f"  Fixed {missing_urls} posts with missing file URLs")
        else:
            logger.info("  All posts have file URLs")
    
    def run(self):
        """Run the complete auto-fix process"""
        print("="*60)
        print("AUTO-FIX: Ensuring database is ready for auto-posting")
        print("="*60)
        
        # Connect to Redis
        if not self.connect_redis():
            logger.error("❌ Cannot connect to Redis")
            return False
        
        # Run fixes
        success = self.auto_fix_database()
        self.ensure_file_urls()
        
        # Summary
        total = self.redis.redis_client.scard('posts:all')
        print("-"*60)
        print(f"Database now has {total} posts")
        print(f"Status: {'✅ READY' if success else '⚠️ NEEDS ATTENTION'}")
        print("="*60)
        
        return success

if __name__ == "__main__":
    fixer = AutoFix()
    success = fixer.run()
    exit(0 if success else 1)