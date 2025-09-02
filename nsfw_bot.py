#!/usr/bin/env python3

import os
import time
import random
import asyncio
import logging
import requests
import json
from typing import List, Dict, Optional, Set
from datetime import datetime
from telegram import Bot
from telegram.error import TelegramError
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Suppress httpx and telegram polling logs
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('telegram.ext.updater').setLevel(logging.WARNING)
logging.getLogger('telegram.ext.dispatcher').setLevel(logging.WARNING)
logging.getLogger('telegram.ext.polling').setLevel(logging.WARNING)

class E621Bot:
    def __init__(self):
        self.bot_token = os.getenv('BOT_TOKEN')
        self.chat_id = os.getenv('CHAT_ID')  
        self.topic_id = os.getenv('TOPIC_ID')  # Optional: for forum topics
        self.bot = Bot(token=self.bot_token)
        
        self.e621_base_url = "https://e621.net"
        self.headers = {
            'User-Agent': 'NSFWBot/1.0 (by gritzpup)'
        }
        
        self.posted_ids: Set[int] = set()
        self.post_interval = 30  
        self.posts_cache: List[Dict] = []
        self.last_fetch_time = 0
        self.cache_duration = 300
        
        # Tag configuration - load from config.json if available
        self.tag_combinations = self._load_tag_config()
        self.current_tag_index = 0
    
    def _load_tag_config(self) -> List[str]:
        """Load tag combinations from config.json or use defaults"""
        try:
            with open('config.json', 'r') as f:
                config = json.load(f)
                tags = config.get('tags', {}).get('combinations', [])
                if tags:
                    logger.info(f"Loaded {len(tags)} tag combinations from config.json")
                    return tags
        except FileNotFoundError:
            logger.info("config.json not found, using default tags")
        except Exception as e:
            logger.error(f"Error loading config.json: {str(e)}, using defaults")
        
        # Default tag combinations
        return [
            'gay',  # Just gay
            'gay furry',  # Gay AND furry
            'gay cute',  # Gay AND cute
            'gay toon',  # Gay AND toon
            'gay ~(furry cute)',  # Gay AND (furry OR cute)
            'gay ~(furry toon)',  # Gay AND (furry OR toon)
            'gay ~(cute toon)',  # Gay AND (cute OR toon)
        ]
        
    async def fetch_e621_posts(self, limit: int = 50) -> List[Dict]:
        """Fetch posts from e621 with rotating tag combinations"""
        current_time = time.time()
        
        if self.posts_cache and (current_time - self.last_fetch_time) < self.cache_duration:
            logger.info("Using cached posts")
            return self.posts_cache
        
        try:
            # Get current tag combination
            current_tags = self.tag_combinations[self.current_tag_index]
            params = {
                'tags': f'{current_tags} order:random',
                'limit': limit
            }
            
            logger.info(f"Fetching posts from e621 with tags: {params['tags']}")
            response = requests.get(
                f"{self.e621_base_url}/posts.json",
                params=params,
                headers=self.headers,
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                posts = data.get('posts', [])
                
                valid_posts = []
                for post in posts:
                    file_info = post.get('file', {})
                    if file_info.get('url') and file_info.get('ext') in ['jpg', 'jpeg', 'png', 'gif']:
                        valid_posts.append(post)
                    elif post.get('sample', {}).get('url'):
                        # Accept posts with sample URLs even if main file URL is missing
                        valid_posts.append(post)
                
                self.posts_cache = valid_posts
                self.last_fetch_time = current_time
                logger.info(f"Fetched {len(valid_posts)} valid posts")
                return valid_posts
            else:
                logger.error(f"e621 API error: {response.status_code}")
                return []
                
        except Exception as e:
            logger.error(f"Error fetching from e621: {str(e)}")
            return []
    
    async def get_random_unposted_post(self) -> Optional[Dict]:
        """Get a random post that hasn't been posted yet"""
        posts = await self.fetch_e621_posts()
        
        unposted_posts = [
            post for post in posts 
            if post['id'] not in self.posted_ids
        ]
        
        # If no unposted posts but we have some posts, clear history
        if not unposted_posts and posts:
            logger.info("All posts have been posted, clearing history")
            self.posted_ids.clear()
            unposted_posts = posts
        
        # If still no posts, try next tag combination
        if not unposted_posts:
            logger.info(f"No posts found with tags '{self.tag_combinations[self.current_tag_index]}', trying next combination...")
            self.current_tag_index = (self.current_tag_index + 1) % len(self.tag_combinations)
            self.posts_cache = []  # Clear cache to force new fetch
            self.last_fetch_time = 0
            
            # Try again with new tags
            posts = await self.fetch_e621_posts()
            unposted_posts = posts  # All posts are unposted with new tags
        
        if unposted_posts:
            return random.choice(unposted_posts)
        return None
    
    def format_post_caption(self, post: Dict) -> str:
        """Format a nice caption for the post"""
        post_id = post.get('id', 'Unknown')
        score = post.get('score', {}).get('total', 0)
        
        tags_list = []
        tag_string = post.get('tags', {}).get('general', [])
        if isinstance(tag_string, list):
            tags_list = tag_string[:5]  
        
        artist_tags = post.get('tags', {}).get('artist', [])
        artist = artist_tags[0] if artist_tags else 'Unknown'
        
        caption = f"🎨 Artist: {artist}\n"
        caption += f"⭐ Score: {score}\n"
        
        if tags_list:
            caption += f"🏷️ Tags: {', '.join(tags_list)}\n"
        
        # Show which search tags were used
        current_search = self.tag_combinations[self.current_tag_index]
        caption += f"🔍 Search: {current_search}\n"
        
        caption += f"\n🔗 [View on e621](https://e621.net/posts/{post_id})"
        
        return caption
    
    async def post_image(self, post: Dict) -> bool:
        """Post a single image to Telegram"""
        try:
            file_data = post.get('file', {})
            file_url = file_data.get('url')
            
            # Try sample URL if available (smaller file size)
            sample_data = post.get('sample', {})
            sample_url = sample_data.get('url') if sample_data else None
            
            # Choose the best URL to use
            if not file_url and not sample_url:
                logger.error("No file URL or sample URL in post")
                return False
            
            # Use sample URL if available and file is large or if file URL is missing
            file_size = file_data.get('size', 0)
            if sample_url and (not file_url or file_size > 5 * 1024 * 1024):
                logger.info(f"Using sample URL (file size: {file_size/1024/1024:.1f}MB)")
                url_to_use = sample_url
            else:
                url_to_use = file_url
            
            # Ensure we have a valid URL
            if not url_to_use:
                logger.error("No valid URL found for post")
                return False
                
            # Log the URL for debugging
            logger.info(f"Image URL: {url_to_use}")
            
            caption = self.format_post_caption(post)
            
            logger.info(f"Posting image ID: {post['id']}")
            
            # Try direct URL first
            try:
                # Prepare send_photo parameters
                photo_params = {
                    'chat_id': self.chat_id,
                    'photo': url_to_use,
                    'caption': caption,
                    'parse_mode': 'Markdown'
                }
                
                # Add topic ID if specified
                if self.topic_id:
                    photo_params['message_thread_id'] = int(self.topic_id)
                    
                await self.bot.send_photo(**photo_params)
            except TelegramError as url_error:
                logger.warning(f"Direct URL failed: {str(url_error)}, trying to download image...")
                
                # Try downloading the image as bytes
                response = requests.get(url_to_use, headers=self.headers, timeout=15)
                if response.status_code == 200:
                    # Send as bytes
                    photo_params['photo'] = response.content
                    await self.bot.send_photo(**photo_params)
                else:
                    logger.error(f"Failed to download image: HTTP {response.status_code}")
                    return False
            
            self.posted_ids.add(post['id'])
            logger.info(f"Successfully posted image ID: {post['id']}")
            return True
            
        except TelegramError as e:
            logger.error(f"Telegram error: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"Error posting image: {str(e)}")
            return False
    
    async def run(self):
        """Main bot loop"""
        if not self.chat_id:
            logger.error("CHAT_ID not set! Run get_chat_id.py first to get your chat ID.")
            logger.info("Then add it to your .env file as CHAT_ID=your_chat_id_here")
            return
        
        logger.info(f"🤖 Bot started! Posting to chat ID: {self.chat_id}")
        logger.info(f"📸 Will post a new image every {self.post_interval} seconds")
        
        me = await self.bot.get_me()
        logger.info(f"Bot info: @{me.username}")
        
        while True:
            try:
                post = await self.get_random_unposted_post()
                
                if post:
                    success = await self.post_image(post)
                    if success:
                        logger.info(f"Waiting {self.post_interval} seconds until next post...")
                    else:
                        logger.warning("Failed to post image, trying again in 10 seconds...")
                        await asyncio.sleep(10)
                        continue
                else:
                    logger.warning("No posts available, waiting 60 seconds...")
                    await asyncio.sleep(60)
                    continue
                
                await asyncio.sleep(self.post_interval)
                
            except KeyboardInterrupt:
                logger.info("Bot stopped by user")
                break
            except Exception as e:
                logger.error(f"Unexpected error: {str(e)}")
                await asyncio.sleep(60)

async def main():
    bot = E621Bot()
    await bot.run()

if __name__ == '__main__':
    asyncio.run(main())