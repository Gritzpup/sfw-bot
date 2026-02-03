#!/usr/bin/env python3

import os
import sys
import time
import random
import asyncio
import logging
import requests
import json
import hashlib
from typing import List, Dict, Optional, Set, Tuple
from datetime import datetime, timedelta
from telegram import Bot, Update, Message
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.error import TelegramError
from dotenv import load_dotenv
from urllib.parse import urlparse

# Add current directory to path for imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
from database.db_sync import E621DatabaseSync
from database.data_processor import DataProcessor
from utils.ratings import RatingSystem
from utils.statistics import StatisticsTracker
from utils.blacklist import BlacklistManager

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

class E621BotRedis:
    def __init__(self):
        self.bot_token = os.getenv('BOT_TOKEN')
        self.chat_id = os.getenv('CHAT_ID')  
        self.topic_id = os.getenv('TOPIC_ID')  # Optional: for forum topics
        self.application = None
        
        self.e621_base_url = "https://e621.net"
        self.headers = {
            'User-Agent': 'NSFWBot/3.0 Redis (by gritzpup)'
        }
        
        # Load configuration
        self.config = self._load_config()
        
        # Initialize Redis and modules
        self.redis_manager = RedisManager()
        self.db_sync = E621DatabaseSync()
        self.data_processor = DataProcessor(self.config)
        self.rating_system = RatingSystem(self.redis_manager)
        self.stats_tracker = StatisticsTracker(self.redis_manager)
        self.blacklist_manager = BlacklistManager(self.redis_manager)
        
        # Track recent messages for deletion detection
        self.recent_messages = {}  # message_id -> post_hash
        
        # Cache for current session
        self.session_cache = []
        self.last_api_fetch = 0
        
        # Set bot start time and check for running instances
        self._check_and_set_instance_lock()
        
        # Auto posting configuration
        self.auto_post_task = None
        self.auto_post_interval = self.config.get('post_interval', 300)  # 5 minutes default
        self.auto_post_enabled = True
        self.current_tag_index = 0
        self.startup_time = time.time()  # Track when bot started
        
        # Configure duplicate prevention hours (how long to remember posted content)
        self.duplicate_prevention_hours = 168  # Prevent duplicates for 7 days
        
        # Enhanced duplicate tracking
        self.url_hash_cache = {}  # Cache URL -> content hash mappings
    
    async def _get_image_content_hash(self, file_url: str) -> Optional[str]:
        """Get content hash of image file for enhanced duplicate detection"""
        try:
            # Check cache first
            if file_url in self.url_hash_cache:
                return self.url_hash_cache[file_url]
            
            # Download image headers only first to check size
            head_response = requests.head(file_url, headers=self.headers, timeout=10)
            if head_response.status_code != 200:
                return None
            
            # Check file size (skip files larger than 20MB to avoid memory issues)
            content_length = head_response.headers.get('content-length')
            if content_length and int(content_length) > 20 * 1024 * 1024:
                logger.warning(f"Skipping hash calculation for large file: {content_length} bytes")
                return None
            
            # Download and hash the actual content
            response = requests.get(file_url, headers=self.headers, timeout=30, stream=True)
            if response.status_code == 200:
                hasher = hashlib.sha256()
                for chunk in response.iter_content(chunk_size=8192):
                    hasher.update(chunk)
                
                content_hash = hasher.hexdigest()
                
                # Cache the result
                self.url_hash_cache[file_url] = content_hash
                
                # Limit cache size to prevent memory issues
                if len(self.url_hash_cache) > 1000:
                    # Remove oldest entries (simple FIFO)
                    oldest_key = next(iter(self.url_hash_cache))
                    del self.url_hash_cache[oldest_key]
                
                return content_hash
        except Exception as e:
            logger.debug(f"Error calculating content hash for {file_url}: {e}")
        
        return None
    
    async def _is_duplicate_content(self, post: Dict) -> Tuple[bool, str]:
        """Enhanced duplicate detection using multiple methods"""
        try:
            post_id = post.get('id')
            md5_hash = post.get('md5')
            file_url = post.get('file_url') or post.get('file', {}).get('url', '')
            
            # Check 1: Post ID (fastest)
            if post_id and self.redis_manager.is_recently_posted(str(post_id), self.duplicate_prevention_hours):
                return True, f"Post ID {post_id} was recently posted"
            
            # Check 2: e621 MD5 hash (very reliable)
            if md5_hash and self.redis_manager.is_hash_recently_posted(md5_hash, self.duplicate_prevention_hours):
                return True, f"MD5 hash {md5_hash} was recently posted"
            
            # Check 3: Content hash (for enhanced detection)
            if file_url:
                content_hash = await self._get_image_content_hash(file_url)
                if content_hash:
                    # Check if this content hash was posted recently
                    content_hash_key = f"content_hash:{content_hash}"
                    if self.redis_manager.is_hash_recently_posted(content_hash_key, self.duplicate_prevention_hours):
                        return True, f"Content hash {content_hash[:8]}... was recently posted"
            
            return False, "No duplicates detected"
            
        except Exception as e:
            logger.error(f"Error in duplicate detection: {e}")
            return False, "Error in duplicate check, allowing post"
    
    async def _mark_post_as_posted(self, post: Dict, content_hash: str = None):
        """Mark post as posted using multiple tracking methods"""
        try:
            post_id = post.get('id')
            md5_hash = post.get('md5')
            
            # Mark using existing method
            if post_id:
                self.redis_manager.mark_as_posted(str(post_id), md5_hash)
            
            # Also mark content hash if available
            if content_hash:
                content_hash_key = f"content_hash:{content_hash}"
                current_time = datetime.now().timestamp()
                self.redis_manager.redis_client.zadd('posted:hashes', {content_hash_key: current_time})
                logger.debug(f"Marked content hash as posted: {content_hash[:8]}...")
                
        except Exception as e:
            logger.error(f"Error marking post as posted: {e}")
    
    def _load_config(self) -> Dict:
        """Load configuration from config.json"""
        try:
            with open('config.json', 'r') as f:
                config = json.load(f)
                logger.info("Configuration loaded successfully")
                return config
        except FileNotFoundError:
            logger.error("config.json not found, using defaults")
            return self._get_default_config()
        except Exception as e:
            logger.error(f"Error loading config.json: {str(e)}")
            return self._get_default_config()
    
    def _get_default_config(self) -> Dict:
        """Get default configuration"""
        return {
            'tags': {
                'combinations': ['gay']
            },
            'blacklist': {
                'tags': [],
                'artists': [],
                'min_score': -100,
                'min_favcount': -50,
                'excluded_ratings': []
            },
            'preferences': {
                'favorite_artists': [],
                'preferred_tags': [],
                'file_size_limit_mb': 50,
                'min_dimensions': {'width': 300, 'height': 300},
                'show_search_info': True,
                'detailed_stats': True
            },
            'post_interval': 30,
            'cache_duration': 300,
            'max_cache_size': 500
        }
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command"""
        self.stats_tracker.track_command('start', str(update.effective_user.id))
        
        await update.message.reply_text(
            "🎨 **E621 Bot with Redis Database**\\n\\n"
            "Available commands:\\n"
            "🔹 `/post` \\- Get a random post\\n"
            "🔹 `/search <tags>` \\- Search with specific tags\\n"
            "⭐ `/rate <1-10>` \\- Rate the last post\\n"
            "📊 `/stats [period]` \\- View statistics\\n"
            "📥 `/sync` \\- Sync database with e621\\n"
            "🚫 `/blacklist` \\- View blacklist info\\n"
            "❤️ `/favorite <artist>` \\- Add favorite artist\\n"
            "💔 `/unfavorite <artist>` \\- Remove favorite\\n"
            "🤖 `/autopost [on|off|status]` \\- Control auto\\-posting\\n"
            "📈 `/dbinfo` \\- Database information\\n"
            "❓ `/help` \\- Show this help message",
            parse_mode='MarkdownV2',
            message_thread_id=self.topic_id if self.topic_id else None
        )
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command"""
        self.stats_tracker.track_command('help', str(update.effective_user.id))
        await self.start_command(update, context)
    
    async def post_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /post command - Get random post from database"""
        self.stats_tracker.track_command('post', str(update.effective_user.id))
        
        try:
            # Get random tag combination
            tag_combo = random.choice(self.config['tags']['combinations'])
            
            # Track search
            self.stats_tracker.track_search(tag_combo.split(), str(update.effective_user.id))
            
            # Get posts from database matching tags
            posts = self._get_posts_from_database(tag_combo, limit=50)
            
            if not posts:
                # If no posts in database, try API
                posts = await self._fetch_from_api(tag_combo)
                
                if posts:
                    # Store new posts in database
                    self.redis_manager.bulk_store_posts(posts[:10])
            
            if posts:
                # Select random post
                post = random.choice(posts)
                
                # Send post
                message = await self._send_post(update, post)
                
                if message and post.get('md5'):
                    # Track the message
                    self.recent_messages[message.message_id] = post['md5']
                    
                    # Track view
                    self.stats_tracker.track_post_view(post['md5'], str(update.effective_user.id))
            else:
                await update.message.reply_text(
                    "❌ No posts found matching criteria!",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
                
        except Exception as e:
            logger.error(f"Error in post command: {e}")
            self.stats_tracker.track_error('post_command', str(e))
            await update.message.reply_text(
                "❌ An error occurred while fetching posts",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def search_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /search command with specific tags"""
        self.stats_tracker.track_command('search', str(update.effective_user.id))
        
        if not context.args:
            await update.message.reply_text(
                "❌ Please provide search tags!\\n"
                "Usage: `/search tag1 tag2`",
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None
            )
            return
        
        tags = ' '.join(context.args)
        
        # Track search
        self.stats_tracker.track_search(context.args, str(update.effective_user.id))
        
        try:
            # Search in database first
            posts = self._get_posts_from_database(tags, limit=20)
            
            if not posts:
                # Try API if no database results
                posts = await self._fetch_from_api(tags)
                
                if posts:
                    # Store in database
                    self.redis_manager.bulk_store_posts(posts[:10])
            
            if posts:
                post = random.choice(posts[:10])
                message = await self._send_post(update, post)
                
                if message and post.get('md5'):
                    self.recent_messages[message.message_id] = post['md5']
                    self.stats_tracker.track_post_view(post['md5'], str(update.effective_user.id))
            else:
                # Clean tags for display
                display_tags = tags.split()[0] if tags else "posts"
                await update.message.reply_text(
                    f"❌ No posts found for: {display_tags}",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
                
        except Exception as e:
            logger.error(f"Error in search command: {e}")
            self.stats_tracker.track_error('search_command', str(e))
    
    async def rate_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /rate command"""
        self.stats_tracker.track_command('rate', str(update.effective_user.id))
        
        if not context.args:
            await update.message.reply_text(
                "❌ Please provide a rating (1-10)!\\n"
                "Usage: `/rate 8`",
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None
            )
            return
        
        try:
            rating = int(context.args[0])
            
            # Get the last post sent
            if not self.recent_messages:
                await update.message.reply_text(
                    "❌ No recent post to rate!",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
                return
            
            # Get most recent post hash
            last_message_id = max(self.recent_messages.keys())
            post_hash = self.recent_messages[last_message_id]
            
            # Add rating
            result = self.rating_system.add_rating(
                post_hash,
                str(update.effective_user.id),
                rating,
                update.effective_user.username
            )
            
            if result['success']:
                summary = self.rating_system.get_rating_summary(post_hash)
                
                await update.message.reply_text(
                    f"✅ {result['message']}\\n\\n"
                    f"**Average:** {summary['average']}/10 {summary['stars']}\\n"
                    f"**Total Ratings:** {summary['count']}\\n"
                    f"**Quality:** {summary['quality']}",
                    parse_mode='MarkdownV2',
                    message_thread_id=self.topic_id if self.topic_id else None
                )
            else:
                await update.message.reply_text(
                    f"❌ {result['message']}",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
                
        except ValueError:
            await update.message.reply_text(
                "❌ Invalid rating! Please provide a number between 1 and 10",
                message_thread_id=self.topic_id if self.topic_id else None
            )
        except Exception as e:
            logger.error(f"Error in rate command: {e}")
            self.stats_tracker.track_error('rate_command', str(e))
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /stats command"""
        self.stats_tracker.track_command('stats', str(update.effective_user.id))
        
        # Determine period
        period = 'daily'
        if context.args:
            period_arg = context.args[0].lower()
            if period_arg in ['daily', 'weekly', 'monthly', 'all']:
                period = period_arg
        
        try:
            # Get statistics
            stats = self.stats_tracker.get_stats_summary(period)
            
            # Format message
            message = self.stats_tracker.format_stats_message(stats)
            
            # Escape for MarkdownV2
            message = self._escape_markdown(message)
            
            await update.message.reply_text(
                message,
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None
            )
            
        except Exception as e:
            logger.error(f"Error in stats command: {e}")
            self.stats_tracker.track_error('stats_command', str(e))
            await update.message.reply_text(
                "❌ Error generating statistics",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def sync_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /sync command - Sync database with e621"""
        self.stats_tracker.track_command('sync', str(update.effective_user.id))
        
        # Check if user is admin (you might want to add proper admin check)
        if update.effective_user.username not in ['your_admin_username']:
            await update.message.reply_text(
                "❌ This command requires admin privileges",
                message_thread_id=self.topic_id if self.topic_id else None
            )
            return
        
        await update.message.reply_text(
            "🔄 Starting database sync... This may take a while",
            message_thread_id=self.topic_id if self.topic_id else None
        )
        
        try:
            # Run sync in background
            asyncio.create_task(self._run_sync(update))
            
        except Exception as e:
            logger.error(f"Error in sync command: {e}")
            self.stats_tracker.track_error('sync_command', str(e))
    
    async def _run_sync(self, update: Update):
        """Run database sync in background"""
        try:
            # Perform daily sync
            self.db_sync.sync_daily()
            
            # Get sync status
            status = self.db_sync.get_sync_status()
            
            await update.message.reply_text(
                f"✅ **Sync Complete!**\\n\\n"
                f"**Total Posts:** {status['total_posts']:,}\\n"
                f"**Blacklisted:** {status['blacklisted_posts']:,}\\n"
                f"**Last Sync:** {status['last_sync']}",
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None
            )
            
        except Exception as e:
            logger.error(f"Error during sync: {e}")
            await update.message.reply_text(
                "❌ Sync failed! Check logs for details",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def blacklist_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /blacklist command"""
        self.stats_tracker.track_command('blacklist', str(update.effective_user.id))
        
        try:
            summary = self.blacklist_manager.get_blacklist_summary()
            
            # Escape for MarkdownV2
            summary = self._escape_markdown(summary)
            
            await update.message.reply_text(
                summary,
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None
            )
            
        except Exception as e:
            logger.error(f"Error in blacklist command: {e}")
            self.stats_tracker.track_error('blacklist_command', str(e))
    
    async def autopost_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /autopost command to control auto-posting"""
        self.stats_tracker.track_command('autopost', str(update.effective_user.id))
        
        action = 'status'
        if context.args:
            action = context.args[0].lower()
        
        if action == 'on':
            if not self.auto_post_task or self.auto_post_task.done():
                self.auto_post_enabled = True
                self.auto_post_task = asyncio.create_task(self.auto_post())
                await update.message.reply_text(
                    f"✅ Auto-posting enabled! Posting every {self.auto_post_interval} seconds",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
            else:
                await update.message.reply_text(
                    "ℹ️ Auto-posting is already running",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
        elif action == 'off':
            if self.auto_post_task and not self.auto_post_task.done():
                self.auto_post_enabled = False
                self.auto_post_task.cancel()
                await update.message.reply_text(
                    "⏹️ Auto-posting disabled",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
            else:
                await update.message.reply_text(
                    "ℹ️ Auto-posting is already stopped",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
        else:
            status = "🟢 Running" if (self.auto_post_task and not self.auto_post_task.done()) else "🔴 Stopped"
            await update.message.reply_text(
                f"**Auto-Post Status**\\n\\n"
                f"Status: {status}\\n"
                f"Interval: {self.auto_post_interval} seconds\\n"
                f"Current tag: {self.config['tags']['combinations'][self.current_tag_index % len(self.config['tags']['combinations'])]}",
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def dbinfo_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /dbinfo command to show database information"""
        self.stats_tracker.track_command('dbinfo', str(update.effective_user.id))
        
        try:
            # Get database stats
            total_posts = self.redis_manager.redis_client.scard('posts:all')
            blacklisted = self.redis_manager.redis_client.scard('blacklist:hashes')
            
            # Get sample of recent posts to verify e621 content
            sample_posts = []
            post_hashes = list(self.redis_manager.redis_client.smembers('posts:all'))[:5]
            
            for post_hash in post_hashes:
                post = self.redis_manager.get_post(post_hash)
                if post:
                    sample_posts.append({
                        'id': post.get('id', 'Unknown'),
                        'score': post.get('score', 0)
                    })
            
            # Build message
            message = f"📊 **E621 Database Information**\\n\\n"
            message += f"**Total Posts:** {total_posts:,}\\n"
            message += f"**Blacklisted:** {blacklisted:,}\\n"
            message += f"**Database:** Redis on port 16379\\n\\n"
            
            if sample_posts:
                message += f"**Recent e621 Posts:**\\n"
                for post in sample_posts[:3]:
                    post_id = str(post['id']).replace('_', '\\_').replace('-', '\\-').replace('.', '\\.')
                    score = str(post['score']).replace('-', '\\-')
                    message += f"• Post \\#{post_id} \\(Score: {score}\\)\\n"
                    message += f"  🔗 [e621\\.net/posts/{post_id}](https://e621.net/posts/{post['id']})\\n"
            
            message += f"\\n**Auto\\-posting:** {'🟢 Active' if (self.auto_post_task and not self.auto_post_task.done()) else '🔴 Inactive'}\\n"
            message += f"**Next post in:** ~{self.auto_post_interval} seconds"
            
            await update.message.reply_text(
                message,
                parse_mode='MarkdownV2',
                message_thread_id=self.topic_id if self.topic_id else None,
                disable_web_page_preview=True
            )
            
        except Exception as e:
            logger.error(f"Error in dbinfo command: {e}")
            await update.message.reply_text(
                "❌ Error retrieving database information",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def message_deleted_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle deleted messages to add to blacklist"""
        try:
            # Check if this is a deletion
            if update.edited_message:
                return
            
            # This would need to be implemented with proper telegram API callbacks
            # For now, this is a placeholder
            pass
            
        except Exception as e:
            logger.error(f"Error handling deleted message: {e}")
    
    def _get_posts_from_database(self, tags: str, limit: int = 20) -> List[Dict]:
        """Get posts from Redis database matching tags"""
        try:
            matching_posts = []
            
            # Parse tags and use fallback tags for "gay"
            tag_list = tags.lower().split()
            
            # If searching for "gay", use fallback tags that actually exist
            if 'gay' in tag_list:
                # Use tags that are actually in the posts
                fallback_tags = ['male', 'anthro', 'furry', 'male/male', 'duo']
                tag_list = fallback_tags
                # logger.info(f"Using fallback tags for 'gay': {fallback_tags}")
            
            # Get all posts
            all_post_hashes = self.redis_manager.redis_client.smembers('posts:all')
            
            # Sample more posts to increase chances of finding matches
            sample_size = min(len(all_post_hashes), limit * 5)
            for post_hash in random.sample(list(all_post_hashes), sample_size):
                post_hash = post_hash.decode() if isinstance(post_hash, bytes) else post_hash
                post = self.redis_manager.get_post(post_hash)
                
                if post:
                    # Check if matches tags
                    post_tags = []
                    if 'tags' in post and isinstance(post['tags'], dict):
                        for category, tags_in_cat in post['tags'].items():
                            if isinstance(tags_in_cat, list):
                                post_tags.extend(tags_in_cat)
                    
                    # More lenient matching - if ANY of our tags match post tags
                    tag_match = any(tag in post_tags for tag in tag_list)
                    
                    if tag_match:
                        # Check blacklist (manual blacklist)
                        if not self.redis_manager.is_blacklisted(post_hash):
                            # Also check content blacklist (tags, ratings, etc)
                            is_blacklisted, reason = self.data_processor.contains_blacklisted_content(post)
                            if not is_blacklisted:
                                # Check if it's a quality post (rating check)
                                if self.data_processor.is_quality_post(post):
                                    # Check for duplicates using Redis
                                    post_id = post.get('id')
                                    if post_id and not self.redis_manager.is_recently_posted(
                                        str(post_id), self.duplicate_prevention_hours
                                    ):
                                        # Also check MD5 hash if available
                                        md5_hash = post.get('md5')
                                        hash_check_passed = (md5_hash is None or 
                                                            not self.redis_manager.is_hash_recently_posted(
                                                                md5_hash, self.duplicate_prevention_hours
                                                            ))
                                        if hash_check_passed:
                                            matching_posts.append(post)
                                            
                                            if len(matching_posts) >= limit:
                                                break
            
            return matching_posts
            
        except Exception as e:
            logger.error(f"Error getting posts from database: {e}")
            return []
    
    async def _fetch_from_api(self, tags: str) -> List[Dict]:
        """Fetch posts from e621 API"""
        try:
            url = f"{self.e621_base_url}/posts.json"
            params = {
                'tags': tags,
                'limit': 20
            }
            
            response = requests.get(url, headers=self.headers, params=params, timeout=10)
            response.raise_for_status()
            
            data = response.json()
            posts = data.get('posts', [])
            
            # Filter and convert posts to database format
            filtered = []
            for post in posts:
                # Skip blacklist check for API results - we trust our search tags
                # Just check basic quality
                score_data = post.get('score', {})
                score = score_data.get('total', 0) if isinstance(score_data, dict) else score_data
                
                if score >= -100:  # Very lenient score check
                    # Convert to database format with file_url at top level
                    converted_post = {
                        'id': post.get('id'),
                        'md5': post.get('file', {}).get('md5'),
                        'file_url': post.get('file', {}).get('url'),  # Extract file URL to top level
                        'preview_url': post.get('preview', {}).get('url'),
                        'score': post.get('score'),  # Keep as-is (dict or int)
                        'fav_count': post.get('fav_count'),
                        'rating': post.get('rating'),
                        'tags': post.get('tags', {}),
                        'artist': post.get('tags', {}).get('artist', []),
                        'file_ext': post.get('file', {}).get('ext'),
                        'file_size': post.get('file', {}).get('size'),
                        'image_width': post.get('file', {}).get('width'),
                        'image_height': post.get('file', {}).get('height'),
                        'created_at': post.get('created_at')
                    }
                    filtered.append(converted_post)
            
            return filtered
            
        except Exception as e:
            logger.error(f"Error fetching from API: {e}")
            return []
    
    async def _send_post(self, update: Update, post: Dict) -> Optional[Message]:
        """Send a post to the chat"""
        try:
            # Get file URL
            file_url = post.get('file_url') or post.get('file', {}).get('url', '')
            
            if not file_url:
                return None
            
            # Get post info
            post_id = post.get('id', 'Unknown')
            score = post.get('score', 0)
            if isinstance(score, dict):
                score = score.get('total', 0)
            
            fav_count = post.get('fav_count', 0)
            
            # Get rating if exists
            rating_summary = None
            if post.get('md5'):
                rating_summary = self.rating_system.get_rating_summary(post['md5'])
            
            # Build caption
            caption = f"🎨 Post #{post_id}\\n"
            caption += f"💯 Score: {score} | ❤️ Favs: {fav_count}\\n"
            
            if rating_summary and rating_summary['count'] > 0:
                caption += f"⭐ Rating: {rating_summary['average']}/10 ({rating_summary['count']} votes)\\n"
            
            # Get artists
            artists = post.get('artist') or post.get('tags', {}).get('artist', [])
            if artists:
                caption += f"🎨 Artist: {', '.join(artists)}\\n"
            
            caption += f"🔗 [View on e621](https://e621.net/posts/{post_id})"
            
            # Escape for MarkdownV2
            caption = self._escape_markdown(caption)
            
            # Send based on file type
            if file_url.endswith(('.jpg', '.jpeg', '.png')):
                message = await update.message.reply_photo(
                    photo=file_url,
                    caption=caption,
                    parse_mode='MarkdownV2',
                    message_thread_id=self.topic_id if self.topic_id else None,
                    disable_notification=True  # Silent (no sound), but notification still appears
                )
            elif file_url.endswith(('.gif', '.webm', '.mp4')):
                message = await update.message.reply_video(
                    video=file_url,
                    caption=caption,
                    parse_mode='MarkdownV2',
                    message_thread_id=self.topic_id if self.topic_id else None,
                    disable_notification=True  # Silent (no sound), but notification still appears
                )
            else:
                message = await update.message.reply_document(
                    document=file_url,
                    caption=caption,
                    parse_mode='MarkdownV2',
                    message_thread_id=self.topic_id if self.topic_id else None,
                    disable_notification=True  # Silent (no sound), but notification still appears
                )
            
            # Mark as posted in Redis for duplicate prevention with enhanced tracking
            if message:
                file_url = post.get('file_url') or post.get('file', {}).get('url', '')
                content_hash = None
                if file_url:
                    content_hash = await self._get_image_content_hash(file_url)
                
                await self._mark_post_as_posted(post, content_hash)
                logger.debug(f"Marked manual post {post.get('id')} as posted with enhanced tracking")
            
            return message
            
        except Exception as e:
            logger.error(f"Error sending post: {e}")
            return None
    
    def _escape_markdown(self, text: str) -> str:
        """Escape special characters for Telegram MarkdownV2"""
        special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
        for char in special_chars:
            text = text.replace(char, f'\\{char}')
        return text
    
    async def auto_post(self):
        """Automatically post images at configured intervals"""
        logger.info(f"Starting auto-posting every {self.auto_post_interval} seconds")
        
        # First post immediately on startup (with a small delay for initialization)
        first_post = True
        
        while self.auto_post_enabled:
            try:
                # Wait for interval (skip on first iteration)
                if not first_post:
                    await asyncio.sleep(self.auto_post_interval)
                    # Refresh instance lock every cycle
                    self._refresh_instance_lock()
                else:
                    first_post = False
                    # Check if bot just restarted (within 30 seconds)
                    time_since_start = time.time() - self.startup_time
                    if time_since_start < 30:
                        # Longer delay on restart to prevent duplicate posts
                        logger.info(f"Bot recently restarted, waiting 30 seconds before first post...")
                        await asyncio.sleep(30)
                    else:
                        # Normal small delay
                        await asyncio.sleep(3)
                    # logger.info("Sending first auto-post now...")
                
                if not self.auto_post_enabled:
                    break
                
                # Get current tag combination
                tag_combos = self.config['tags']['combinations']
                if not tag_combos:
                    logger.warning("No tag combinations configured")
                    continue
                
                # Rotate through tags
                current_tags = tag_combos[self.current_tag_index % len(tag_combos)]
                self.current_tag_index += 1
                
                # logger.info(f"Auto-posting with tags: {current_tags}")
                
                # Get posts from database
                posts = self._get_posts_from_database(current_tags, limit=100)
                # logger.info(f"Found {len(posts)} posts from database for tags: {current_tags}")
                
                if not posts:
                    # Clean tags for display (remove -female and other exclusions)
                    display_tags = current_tags.split()[0] if current_tags else "posts"
                    # logger.info(f"No posts found for {display_tags}, trying API...")
                    posts = await self._fetch_from_api(current_tags)
                    # logger.info(f"Fetched {len(posts)} posts from API")

                    if posts:
                        # Store new posts in database
                        self.redis_manager.bulk_store_posts(posts[:20])
                        # logger.info(f"Stored {min(20, len(posts))} posts in database")
                
                if posts:
                    # Try to find a non-duplicate post with enhanced checking
                    attempts = 0
                    max_attempts = min(10, len(posts))  # Try up to 10 posts
                    selected_post = None
                    
                    while attempts < max_attempts and not selected_post:
                        post = random.choice(posts)
                        post_id = post.get('id')
                        
                        # Enhanced duplicate detection
                        is_duplicate, reason = await self._is_duplicate_content(post)
                        if not is_duplicate:
                            selected_post = post
                            # logger.info(f"Selected post {post_id} for auto-posting after {attempts + 1} attempts")
                            break
                        else:
                            logger.debug(f"Skipping post {post_id}: {reason}")
                            posts.remove(post)  # Remove from current selection to avoid re-selecting
                            attempts += 1
                    
                    if selected_post:
                        # Send directly to channel
                        await self._send_auto_post(selected_post, current_tags)
                        
                        # Track the post
                        if selected_post.get('md5'):
                            self.stats_tracker.track_post_view(selected_post['md5'], 'auto_post')
                    else:
                        logger.warning(f"All {max_attempts} randomly selected posts were duplicates for tags: {current_tags}")
                else:
                    logger.warning(f"No posts available for auto-posting with tags: {current_tags}")
                
            except asyncio.CancelledError:
                logger.info("Auto-posting task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in auto-posting: {e}")
                self.stats_tracker.track_error('auto_post', str(e))
                await asyncio.sleep(30)  # Wait before retrying
    
    async def _send_auto_post(self, post: Dict, search_tags: str = None):
        """Send an auto-post directly to the configured chat"""
        try:
            # Get file URL
            file_url = post.get('file_url') or post.get('file', {}).get('url', '')
            
            # logger.info(f"Auto-post attempt - Post ID: {post.get('id')}, File URL: {file_url[:50] if file_url else 'NONE'}")
            
            if not file_url:
                logger.warning(f"No file URL for post {post.get('id')}. Post keys: {list(post.keys())}")
                return
            
            # Get post info
            post_id = post.get('id', 'Unknown')
            score = post.get('score', 0)
            if isinstance(score, dict):
                score = score.get('total', 0)
            
            fav_count = post.get('fav_count', 0)
            if isinstance(fav_count, dict):
                fav_count = fav_count.get('total', 0)
            
            # Get tags
            tags_dict = post.get('tags', {})
            artist_tags = tags_dict.get('artist', [])
            character_tags = tags_dict.get('character', [])
            species_tags = tags_dict.get('species', [])
            general_tags = tags_dict.get('general', [])
            
            # Get rating
            rating = post.get('rating', 'u')
            rating_emoji = {'s': '🟢', 'q': '🟡', 'e': '🔴'}.get(rating, '⚪')
            rating_text = {'s': 'Safe', 'q': 'Questionable', 'e': 'Explicit'}.get(rating, 'Unknown')
            
            # Build enhanced caption
            caption = ""
            
            # Add search tag used (cleaned)
            if search_tags:
                # Extract just the main tag without exclusions (everything before first -)
                if ' -' in search_tags:
                    display_tag = search_tags.split(' -')[0].strip()
                else:
                    display_tag = search_tags.split()[0] if search_tags else ""
                
                # Remove rating suffix if present
                if ' rating:' in display_tag:
                    display_tag = display_tag.split(' rating:')[0].strip()

                # Debug log - disabled to reduce spam
                # logger.info(f"Search tag cleaning: '{search_tags}' -> '{display_tag}'")
                
                if display_tag:
                    caption += f"🔍 Search: {display_tag}\n\n"
            
            # Artists
            if artist_tags:
                caption += f"🎨 Artist: {', '.join(artist_tags)}\n\n"
            
            # Characters
            if character_tags:
                caption += f"👤 Characters: {', '.join(character_tags[:3])}\n\n"
            
            # Species
            if species_tags:
                caption += f"🦊 Species: {', '.join(species_tags[:3])}\n\n"
            
            # Stats line
            caption += f"📊 Score: {score} | ❤️ Favs: {fav_count}\n\n"
            
            # Rating
            caption += f"{rating_emoji} Rating: {rating_text}\n\n"
            
            # Tags (limited to first 5 general tags)
            if general_tags:
                tags_display = ', '.join(general_tags[:5])
                if len(general_tags) > 5:
                    tags_display += f" +{len(general_tags) - 5} more"
                caption += f"🏷️ Tags: {tags_display}\n\n"
            
            # File info
            width = post.get('width', 0)
            height = post.get('height', 0)
            file_size = post.get('file_size', 0)
            if file_size > 0:
                file_size_mb = file_size / (1024 * 1024)
                caption += f"📐 Size: {width}x{height} ({file_size_mb:.1f}MB)\n\n"
            
            
            # Source links
            sources = post.get('sources', [])
            if sources and sources[0]:
                caption += f"🔗 Source: {sources[0]}\n"
            
            caption += f"🔗 View on e621: https://e621.net/posts/{post_id}"
            
            # Escape for MarkdownV2
            caption = self._escape_markdown(caption)
            
            # Get bot instance
            bot = Bot(self.bot_token)
            
            # Send based on file type
            message = None
            # logger.info(f"Sending to chat_id={self.chat_id}, file_ext={file_url.split('.')[-1] if '.' in file_url else 'unknown'}")
            
            if file_url.endswith(('.jpg', '.jpeg', '.png')):
                # logger.info(f"Sending as photo...")
                try:
                    message = await bot.send_photo(
                        chat_id=self.chat_id,
                        photo=file_url,
                        caption=caption,
                        parse_mode='MarkdownV2',
                        message_thread_id=self.topic_id if self.topic_id else None,
                        disable_notification=True  # Silent (no sound), but notification still appears
                    )
                except TelegramError as e:
                    error_str = str(e).lower()
                    if "wrong type" in error_str or "failed to get" in error_str or "http url content" in error_str:
                        # Fallback to sending as document if photo fails
                        logger.warning(f"Failed to send as photo, trying as document: {str(e)}")
                        try:
                            message = await bot.send_document(
                                chat_id=self.chat_id,
                                document=file_url,
                                caption=caption,
                                parse_mode='MarkdownV2',
                                message_thread_id=self.topic_id if self.topic_id else None,
                                disable_notification=True  # Silent (no sound), but notification still appears
                            )
                        except TelegramError as e2:
                            # Silently skip broken URLs - they happen occasionally
                            logger.debug(f"Skipping post {post.get('id')} - URL unreachable: {file_url}")
                            return  # Skip this post
                    elif "conflict" in error_str or "terminated by other" in error_str:
                        # Handle bot conflicts (multiple instances) - exit cleanly
                        logger.error(f"Bot conflict detected - another instance is running: {str(e)}")
                        logger.error("Exiting to prevent conflicts. Use 'tilt trigger clear-bot-locks' and restart.")
                        await self.shutdown()
                        exit(1)
                    elif "flood control" in error_str or "too many requests" in error_str:
                        # Handle rate limiting
                        logger.warning(f"Rate limit hit: {str(e)}")
                        await asyncio.sleep(60)  # Wait 1 minute before retrying
                        return  # Skip this post
                    else:
                        raise
            elif file_url.endswith(('.gif', '.webm', '.mp4')):
                # logger.info(f"Sending as video...")
                try:
                    message = await bot.send_video(
                        chat_id=self.chat_id,
                        video=file_url,
                        caption=caption,
                        parse_mode='MarkdownV2',
                        message_thread_id=self.topic_id if self.topic_id else None,
                        disable_notification=True  # Silent (no sound), but notification still appears
                    )
                except TelegramError as e:
                    error_str = str(e).lower()
                    if "wrong type" in error_str or "failed to get" in error_str or "http url content" in error_str:
                        # Fallback to sending as document if video fails
                        logger.warning(f"Failed to send as video, trying as document: {str(e)}")
                        try:
                            message = await bot.send_document(
                                chat_id=self.chat_id,
                                document=file_url,
                                caption=caption,
                                parse_mode='MarkdownV2',
                                message_thread_id=self.topic_id if self.topic_id else None,
                                disable_notification=True  # Silent (no sound), but notification still appears
                            )
                        except TelegramError as e2:
                            # Silently skip broken URLs - they happen occasionally
                            logger.debug(f"Skipping post {post.get('id')} - URL unreachable: {file_url}")
                            return  # Skip this post
                    elif "conflict" in error_str or "terminated by other" in error_str:
                        # Handle bot conflicts (multiple instances) - exit cleanly
                        logger.error(f"Bot conflict detected - another instance is running: {str(e)}")
                        logger.error("Exiting to prevent conflicts. Use 'tilt trigger clear-bot-locks' and restart.")
                        await self.shutdown()
                        exit(1)
                    elif "flood control" in error_str or "too many requests" in error_str:
                        # Handle rate limiting
                        logger.warning(f"Rate limit hit: {str(e)}")
                        await asyncio.sleep(60)  # Wait 1 minute before retrying
                        return  # Skip this post
                    else:
                        raise
            else:
                # logger.info(f"Sending as document (unknown type)...")
                message = await bot.send_document(
                    chat_id=self.chat_id,
                    document=file_url,
                    caption=caption,
                    parse_mode='MarkdownV2',
                    message_thread_id=self.topic_id if self.topic_id else None,
                    disable_notification=True  # Silent (no sound), but notification still appears
                )
            
            # Track message for rating
            if message and post.get('md5'):
                self.recent_messages[message.message_id] = post['md5']
                
                # Enhanced marking with content hash
                file_url = post.get('file_url') or post.get('file', {}).get('url', '')
                content_hash = None
                if file_url:
                    content_hash = await self._get_image_content_hash(file_url)
                
                await self._mark_post_as_posted(post, content_hash)
                logger.debug(f"Marked post {post.get('id')} as posted with enhanced tracking")
                
                # logger.info(f"✅ Auto-post sent successfully: Message ID {message.message_id}")
            else:
                logger.warning(f"Message send issue - Message: {message is not None}, MD5: {post.get('md5', 'NONE')}")
            
        except Exception as e:
            logger.error(f"Error sending auto-post: {e}")
            logger.error(f"Post data: id={post.get('id')}, file_url={post.get('file_url', 'MISSING')}")
            import traceback
            logger.error(traceback.format_exc())
    
    async def run(self):
        """Run the bot"""
        self.application = Application.builder().token(self.bot_token).build()
        
        # Add command handlers
        self.application.add_handler(CommandHandler("start", self.start_command))
        self.application.add_handler(CommandHandler("help", self.help_command))
        self.application.add_handler(CommandHandler("post", self.post_command))
        self.application.add_handler(CommandHandler("search", self.search_command))
        self.application.add_handler(CommandHandler("rate", self.rate_command))
        self.application.add_handler(CommandHandler("stats", self.stats_command))
        self.application.add_handler(CommandHandler("sync", self.sync_command))
        self.application.add_handler(CommandHandler("blacklist", self.blacklist_command))
        self.application.add_handler(CommandHandler("autopost", self.autopost_command))
        self.application.add_handler(CommandHandler("dbinfo", self.dbinfo_command))
        
        # Start bot
        logger.info("Starting bot with Redis database...")
        logger.info(f"Bot ready! Chat ID: {self.chat_id}")
        logger.info(f"Auto-posting enabled: Every {self.auto_post_interval} seconds")
        logger.info("📸 First auto-post will be sent immediately upon startup!")
        
        await self.application.initialize()
        await self.application.start()
        await self.application.updater.start_polling()
        
        # Start auto-posting task
        self.auto_post_task = asyncio.create_task(self.auto_post())
        
        # Start cleanup task for old posted records
        asyncio.create_task(self._cleanup_task())
        
        # Keep running until interrupted
        try:
            while True:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            logger.info("Received interrupt signal, shutting down...")
        finally:
            await self.shutdown()
    
    async def shutdown(self):
        """Gracefully shutdown the bot"""
        logger.info("Stopping bot...")
        
        # Cancel auto-posting task
        if self.auto_post_task:
            self.auto_post_enabled = False
            self.auto_post_task.cancel()
            try:
                await self.auto_post_task
            except asyncio.CancelledError:
                pass
        
        if self.application:
            await self.application.updater.stop()
            await self.application.stop()
            await self.application.shutdown()
        
        # Clear instance lock
        try:
            self.redis_manager.redis_client.delete('bot:instance_lock')
            logger.info("Instance lock cleared")
        except Exception as e:
            logger.error(f"Error clearing instance lock: {e}")
        
        # Close Redis connection
        if self.redis_manager:
            self.redis_manager.disconnect()
        
        logger.info("Bot stopped successfully")
    
    async def _cleanup_task(self):
        """Background task to clean up old posted records"""
        while True:
            try:
                # Clean up records older than 7 days every 6 hours
                await asyncio.sleep(6 * 3600)  # 6 hours
                
                if self.redis_manager:
                    removed = self.redis_manager.cleanup_old_posted_records(days=7)
                    if removed > 0:
                        logger.info(f"Cleaned up {removed} old posted records")
                        
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in cleanup task: {e}")
    
    def _check_and_set_instance_lock(self):
        """Check for running instances and set lock"""
        try:
            # Check if another instance is running
            existing_lock = self.redis_manager.redis_client.get('bot:instance_lock')
            if existing_lock:
                lock_data = json.loads(existing_lock)
                lock_time = datetime.fromisoformat(lock_data.get('timestamp', '1970-01-01'))
                
                # If lock is older than 5 minutes, assume instance died
                if (datetime.now() - lock_time).total_seconds() > 300:
                    logger.warning("Stale instance lock detected, clearing it")
                    self.redis_manager.redis_client.delete('bot:instance_lock')
                else:
                    logger.error("Another bot instance is already running! Exiting to prevent conflicts.")
                    logger.info("If you're sure no other instance is running, use 'tilt trigger clear-bot-locks' to clear locks.")
                    exit(1)
            
            # Set our lock
            lock_data = {
                'timestamp': datetime.now().isoformat(),
                'pid': os.getpid(),
                'host': os.uname().nodename if hasattr(os, 'uname') else 'unknown'
            }
            
            # Set lock with 10 minute expiry (heartbeat will refresh it)
            self.redis_manager.redis_client.setex(
                'bot:instance_lock', 
                600,  # 10 minutes
                json.dumps(lock_data)
            )
            
            logger.info(f"Bot instance lock set (PID: {os.getpid()})")
            
        except Exception as e:
            logger.error(f"Error setting instance lock: {e}")
    
    def _refresh_instance_lock(self):
        """Refresh the instance lock to keep it alive"""
        try:
            lock_data = {
                'timestamp': datetime.now().isoformat(),
                'pid': os.getpid(),
                'host': os.uname().nodename if hasattr(os, 'uname') else 'unknown'
            }
            
            self.redis_manager.redis_client.setex(
                'bot:instance_lock', 
                600,  # 10 minutes
                json.dumps(lock_data)
            )
            
        except Exception as e:
            logger.error(f"Error refreshing instance lock: {e}")

if __name__ == "__main__":
    import signal
    
    bot = E621BotRedis()
    
    # Simple run with asyncio
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        logger.info("Bot interrupted by user")
    except Exception as e:
        logger.error(f"Bot error: {e}")
        import traceback
        traceback.print_exc()