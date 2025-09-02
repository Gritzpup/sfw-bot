#!/usr/bin/env python3

import os
import time
import random
import asyncio
import logging
import requests
import json
from typing import List, Dict, Optional, Set, Tuple
from datetime import datetime, timedelta
from telegram import Bot, Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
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

class E621BotEnhanced:
    def __init__(self):
        self.bot_token = os.getenv('BOT_TOKEN')
        self.chat_id = os.getenv('CHAT_ID')  
        self.topic_id = os.getenv('TOPIC_ID')  # Optional: for forum topics
        self.application = None
        
        self.e621_base_url = "https://e621.net"
        self.headers = {
            'User-Agent': 'NSFWBot/2.0 (by gritzpup)'
        }
        
        self.posted_ids: Set[int] = set()
        self.posted_hashes: Set[str] = set()  # Track MD5 hashes
        self.posts_cache: List[Dict] = []
        self.last_fetch_time = 0
        
        # Load configuration
        self.config = self._load_config()
        self.current_tag_index = 0
        
        # Tag rotation tracking
        self.tag_usage_count = {}  # Track how many times each tag has been used
        self.available_tags = []   # Tags available for next rotation
        self._init_tag_rotation()
        
        # Statistics
        self.stats = {
            'posts_sent': 0,
            'favorites_triggered': 0,
            'blacklisted_skipped': 0,
            'low_quality_skipped': 0,
            'start_time': datetime.now()
        }
    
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
    
    def _init_tag_rotation(self):
        """Initialize tag rotation tracking"""
        tag_combinations = self.config['tags']['combinations']
        for tag in tag_combinations:
            self.tag_usage_count[tag] = 0
        self.available_tags = tag_combinations.copy()
        random.shuffle(self.available_tags)
    
    def _get_next_tag_combination(self) -> str:
        """Get next tag combination using randomized round-robin"""
        # If all tags have been used equally, refill the available tags
        if not self.available_tags:
            # Find the minimum usage count
            min_usage = min(self.tag_usage_count.values())
            # Get all tags with minimum usage
            self.available_tags = [
                tag for tag, count in self.tag_usage_count.items() 
                if count == min_usage
            ]
            random.shuffle(self.available_tags)
        
        # Pick a random tag from available tags
        next_tag = self.available_tags.pop(random.randint(0, len(self.available_tags) - 1))
        self.tag_usage_count[next_tag] += 1
        
        # Update current index to match (for display purposes)
        self.current_tag_index = self.config['tags']['combinations'].index(next_tag)
        
        return next_tag
    
    def _escape_markdown(self, text: str) -> str:
        """Escape special characters for Telegram Markdown"""
        # Characters that need escaping in Markdown
        special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
        for char in special_chars:
            text = text.replace(char, f'\\{char}')
        return text
    
    def _save_config(self):
        """Save configuration back to config.json"""
        try:
            with open('config.json', 'w') as f:
                json.dump(self.config, f, indent=2)
            logger.info("Configuration saved")
        except Exception as e:
            logger.error(f"Error saving config: {str(e)}")
    
    async def favorite_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /favorite artist_name command"""
        if not context.args:
            await update.message.reply_text(
                "❌ Please provide an artist name!\n"
                "Usage: `/favorite artist_name`",
                parse_mode='Markdown'
            )
            return
        
        artist_name = ' '.join(context.args).lower()
        favorite_artists = self.config['preferences']['favorite_artists']
        
        if artist_name in favorite_artists:
            await update.message.reply_text(
                f"ℹ️ Artist '{artist_name}' is already in favorites!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
        else:
            favorite_artists.append(artist_name)
            self._save_config()
            self.stats['favorites_triggered'] += 1
            
            await update.message.reply_text(
                f"✅ Added '{artist_name}' to favorite artists!\n"
                f"Total favorites: {len(favorite_artists)}",
                message_thread_id=self.topic_id if self.topic_id else None
            )
            logger.info(f"User {update.effective_user.username} added favorite artist: {artist_name}")
    
    async def unfavorite_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /unfavorite artist_name command"""
        if not context.args:
            await update.message.reply_text(
                "❌ Please provide an artist name!\n"
                "Usage: `/unfavorite artist_name`",
                parse_mode='Markdown'
            )
            return
        
        artist_name = ' '.join(context.args).lower()
        favorite_artists = self.config['preferences']['favorite_artists']
        
        if artist_name in favorite_artists:
            favorite_artists.remove(artist_name)
            self._save_config()
            
            await update.message.reply_text(
                f"✅ Removed '{artist_name}' from favorites!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
        else:
            await update.message.reply_text(
                f"❌ Artist '{artist_name}' is not in favorites!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def blacklist_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /blacklist tag command"""
        if not context.args:
            # Show current blacklist
            blacklist = self.config['blacklist']['tags']
            if blacklist:
                await update.message.reply_text(
                    f"🚫 Current blacklist:\n" + '\n'.join(f"• {tag}" for tag in blacklist),
                    message_thread_id=self.topic_id if self.topic_id else None
                )
            else:
                await update.message.reply_text(
                    "ℹ️ No tags blacklisted",
                    message_thread_id=self.topic_id if self.topic_id else None
                )
            return
        
        tag = ' '.join(context.args).lower()
        blacklist = self.config['blacklist']['tags']
        
        if tag not in blacklist:
            blacklist.append(tag)
            self._save_config()
            await update.message.reply_text(
                f"✅ Added '{tag}' to blacklist!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
        else:
            await update.message.reply_text(
                f"ℹ️ Tag '{tag}' is already blacklisted!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def unblacklist_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /unblacklist tag command"""
        if not context.args:
            await update.message.reply_text(
                "❌ Please provide a tag to remove!\n"
                "Usage: `/unblacklist tag_name`",
                parse_mode='Markdown'
            )
            return
        
        tag = ' '.join(context.args).lower()
        blacklist = self.config['blacklist']['tags']
        
        if tag in blacklist:
            blacklist.remove(tag)
            self._save_config()
            
            await update.message.reply_text(
                f"✅ Removed '{tag}' from blacklist!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
        else:
            await update.message.reply_text(
                f"❌ Tag '{tag}' is not in blacklist!",
                message_thread_id=self.topic_id if self.topic_id else None
            )
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /stats command"""
        uptime = datetime.now() - self.stats['start_time']
        hours, remainder = divmod(uptime.seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        
        favorite_artists = self.config['preferences']['favorite_artists']
        blacklist = self.config['blacklist']['tags']
        
        stats_msg = f"""📊 **Bot Statistics**
        
⏱️ Uptime: {uptime.days}d {hours}h {minutes}m
📤 Posts sent: {self.stats['posts_sent']}
⭐ Favorite artists: {len(favorite_artists)}
🚫 Blacklisted tags: {len(blacklist)}
❌ Blacklisted skipped: {self.stats['blacklisted_skipped']}
📉 Low quality skipped: {self.stats['low_quality_skipped']}

🔍 Current search: {self.config['tags']['combinations'][self.current_tag_index]}
"""
        
        await update.message.reply_text(
            stats_msg,
            parse_mode='Markdown',
            message_thread_id=self.topic_id if self.topic_id else None
        )
    
    async def list_favorites_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /favorites command"""
        favorite_artists = self.config['preferences']['favorite_artists']
        
        if favorite_artists:
            msg = "⭐ **Favorite Artists:**\n\n"
            msg += '\n'.join(f"• {artist}" for artist in sorted(favorite_artists))
        else:
            msg = "ℹ️ No favorite artists yet!\nUse `/favorite artist_name` to add some."
        
        await update.message.reply_text(
            msg,
            parse_mode='Markdown',
            message_thread_id=self.topic_id if self.topic_id else None
        )
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command"""
        help_text = """🤖 **NSFW Bot Commands**

**Artist Management:**
`/favorite artist_name` - Add artist to favorites
`/unfavorite artist_name` - Remove from favorites
`/favorites` - List all favorite artists

**Filtering:**
`/blacklist [tag]` - Add tag to blacklist (or show list)
`/unblacklist tag` - Remove tag from blacklist

**Information:**
`/stats` - Show bot statistics
`/help` - Show this help message

**Notes:**
• Posts from favorite artists will be prioritized
• Blacklisted tags are automatically filtered
• All commands work for any user in the group
"""
        
        await update.message.reply_text(
            help_text,
            parse_mode='Markdown',
            message_thread_id=self.topic_id if self.topic_id else None
        )
    
    async def fetch_e621_posts(self, limit: int = 100) -> List[Dict]:
        """Fetch posts from e621 with enhanced filtering"""
        current_time = time.time()
        cache_duration = self.config.get('cache_duration', 300)
        
        if self.posts_cache and (current_time - self.last_fetch_time) < cache_duration:
            logger.info("Using cached posts")
            return self.posts_cache
        
        try:
            # Build search query with blacklist
            current_tags = self.config['tags']['combinations'][self.current_tag_index]
            blacklist_tags = self.config['blacklist']['tags']
            
            # Add negative tags for blacklist
            for blacklist_tag in blacklist_tags:
                current_tags += f" -{blacklist_tag}"
            
            params = {
                'tags': current_tags,
                'limit': min(limit, 320)  # API max is 320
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
                
                # Apply quality filters
                valid_posts = []
                for post in posts:
                    if self._is_valid_post(post):
                        valid_posts.append(post)
                
                # Sort by favorite artists
                valid_posts = self._prioritize_favorite_artists(valid_posts)
                
                self.posts_cache = valid_posts
                self.last_fetch_time = current_time
                logger.info(f"Fetched {len(valid_posts)} valid posts (filtered from {len(posts)})")
                return valid_posts
            else:
                logger.error(f"e621 API error: {response.status_code}")
                return []
                
        except Exception as e:
            logger.error(f"Error fetching from e621: {str(e)}")
            return []
    
    def _is_valid_post(self, post: Dict) -> bool:
        """Check if post passes all quality filters"""
        file_info = post.get('file', {})
        
        # Check file availability
        if not (file_info.get('url') or post.get('sample', {}).get('url')):
            return False
        
        # Check file type
        if file_info.get('ext') not in ['jpg', 'jpeg', 'png', 'gif']:
            return False
        
        # Check blacklisted artists
        artist_tags = post.get('tags', {}).get('artist', [])
        blacklisted_artists = self.config['blacklist']['artists']
        if any(artist.lower() in blacklisted_artists for artist in artist_tags):
            self.stats['blacklisted_skipped'] += 1
            return False
        
        # Check score
        score = post.get('score', {}).get('total', 0)
        min_score = self.config['blacklist']['min_score']
        if score < min_score:
            self.stats['low_quality_skipped'] += 1
            return False
        
        # Check favorites
        fav_count = post.get('fav_count', 0)
        min_favcount = self.config['blacklist']['min_favcount']
        if fav_count < min_favcount:
            self.stats['low_quality_skipped'] += 1
            return False
        
        # Check dimensions
        width = file_info.get('width', 0)
        height = file_info.get('height', 0)
        min_dims = self.config['preferences']['min_dimensions']
        if width < min_dims['width'] or height < min_dims['height']:
            self.stats['low_quality_skipped'] += 1
            return False
        
        # Check file size
        file_size_mb = file_info.get('size', 0) / (1024 * 1024)
        max_size = self.config['preferences']['file_size_limit_mb']
        if file_size_mb > max_size:
            return False
        
        # Check rating
        rating = post.get('rating')
        excluded_ratings = self.config['blacklist']['excluded_ratings']
        if rating in excluded_ratings:
            return False
        
        # Check MD5 hash for duplicates
        md5 = file_info.get('md5')
        if md5 and md5 in self.posted_hashes:
            return False
        
        return True
    
    def _prioritize_favorite_artists(self, posts: List[Dict]) -> List[Dict]:
        """Sort posts to prioritize favorite artists"""
        favorite_artists = [a.lower() for a in self.config['preferences']['favorite_artists']]
        if not favorite_artists:
            return posts
        
        def has_favorite_artist(post):
            artist_tags = post.get('tags', {}).get('artist', [])
            return any(artist.lower() in favorite_artists for artist in artist_tags)
        
        # Separate favorite and non-favorite posts
        favorite_posts = [p for p in posts if has_favorite_artist(p)]
        other_posts = [p for p in posts if not has_favorite_artist(p)]
        
        # Shuffle both groups
        random.shuffle(favorite_posts)
        random.shuffle(other_posts)
        
        # Combine with favorites first
        return favorite_posts + other_posts
    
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
            self.posted_hashes.clear()
            unposted_posts = posts
        
        # If still no posts, try next tag combination
        if not unposted_posts:
            logger.info(f"No posts found with current tags, trying next combination...")
            self.current_tag_index = (self.current_tag_index + 1) % len(self.config['tags']['combinations'])
            self.posts_cache = []  # Clear cache to force new fetch
            self.last_fetch_time = 0
            
            # Try again with new tags
            posts = await self.fetch_e621_posts()
            unposted_posts = posts  # All posts are unposted with new tags
        
        if unposted_posts:
            return random.choice(unposted_posts)
        return None
    
    def format_post_caption(self, post: Dict) -> str:
        """Format an enhanced caption for the post"""
        post_id = post.get('id', 'Unknown')
        score = post.get('score', {}).get('total', 0)
        fav_count = post.get('fav_count', 0)
        rating = post.get('rating', 'unknown')
        
        # Get tags
        tags_dict = post.get('tags', {})
        general_tags = tags_dict.get('general', [])[:5]
        artist_tags = tags_dict.get('artist', [])
        character_tags = tags_dict.get('character', [])[:3]
        species_tags = tags_dict.get('species', [])[:2]
        
        artist = artist_tags[0] if artist_tags else 'Unknown'
        
        # Check if favorite artist
        is_favorite = artist.lower() in [a.lower() for a in self.config['preferences']['favorite_artists']]
        artist_display = f"⭐ {artist}" if is_favorite else artist
        
        # Build caption
        caption = f"🎨 Artist: {artist_display}\n"
        
        if character_tags:
            caption += f"👤 Characters: {', '.join(character_tags)}\n"
        
        if species_tags:
            caption += f"🦊 Species: {', '.join(species_tags)}\n"
        
        caption += f"\n📊 Score: {score} | ❤️ Favs: {fav_count}\n"
        
        # Rating
        rating_emoji = {'s': '🟢', 'q': '🟡', 'e': '🔴'}.get(rating, '⚪')
        rating_text = {'s': 'Safe', 'q': 'Questionable', 'e': 'Explicit'}.get(rating, 'Unknown')
        caption += f"{rating_emoji} Rating: {rating_text}\n"
        
        if general_tags and self.config['preferences']['show_search_info']:
            caption += f"\n🏷️ Tags: {', '.join(general_tags)}\n"
        
        # File info if detailed stats enabled
        if self.config['preferences']['detailed_stats']:
            file_info = post.get('file', {})
            width = file_info.get('width', 0)
            height = file_info.get('height', 0)
            file_size_mb = file_info.get('size', 0) / (1024 * 1024)
            
            caption += f"📐 Size: {width}x{height} ({file_size_mb:.1f}MB)\n"
        
        # Show which search tags were used
        if self.config['preferences']['show_search_info']:
            current_search = self.config['tags']['combinations'][self.current_tag_index]
            caption += f"\n🔍 Search: {current_search}"
        
        # Add source links
        sources = post.get('sources', [])
        if sources:
            # Don't use Markdown links, just plain URLs
            caption += f"\n🔗 Source: {sources[0]}"
        
        # Don't use Markdown links, just plain URLs
        caption += f"\n🔗 View on e621: https://e621.net/posts/{post_id}"
        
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
                logger.error("No valid URL found for post")
                return False
            
            # Use sample URL if available and file is large or if file URL is missing
            file_size = file_data.get('size', 0)
            if sample_url and (not file_url or file_size > 10 * 1024 * 1024):  # 10MB threshold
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
                    'caption': caption
                }
                
                # Add topic ID if specified
                if self.topic_id:
                    photo_params['message_thread_id'] = int(self.topic_id)
                
                # Create bot instance for sending
                bot = Bot(token=self.bot_token)
                await bot.send_photo(**photo_params)
                
            except TelegramError as url_error:
                logger.warning(f"Direct URL failed: {str(url_error)}, trying to download image...")
                
                # Try downloading the image as bytes
                response = requests.get(url_to_use, headers=self.headers, timeout=15)
                if response.status_code == 200:
                    # Send as bytes
                    photo_params['photo'] = response.content
                    bot = Bot(token=self.bot_token)
                    await bot.send_photo(**photo_params)
                else:
                    logger.error(f"Failed to download image: HTTP {response.status_code}")
                    return False
            
            # Track posted content
            self.posted_ids.add(post['id'])
            md5 = file_data.get('md5')
            if md5:
                self.posted_hashes.add(md5)
            
            self.stats['posts_sent'] += 1
            logger.info(f"Successfully posted image ID: {post['id']}")
            return True
            
        except TelegramError as e:
            logger.error(f"Telegram error: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"Error posting image: {str(e)}")
            return False
    
    async def run_posting_loop(self):
        """Main posting loop"""
        if not self.chat_id:
            logger.error("CHAT_ID not set! Run get_chat_id.py first to get your chat ID.")
            return
        
        logger.info(f"🤖 Bot started! Posting to chat ID: {self.chat_id}")
        logger.info(f"📸 Will post a new image every {self.config['post_interval']} seconds")
        
        # Start with a random tag
        initial_tag = self._get_next_tag_combination()
        logger.info(f"Starting with tag combination: {initial_tag}")
        
        posts_per_tag = self.config.get('posts_per_tag', 5)  # Rotate tags every X posts
        posts_with_current_tag = 0
        
        while True:
            try:
                post = await self.get_random_unposted_post()
                
                if post:
                    success = await self.post_image(post)
                    if success:
                        posts_with_current_tag += 1
                        
                        # Rotate to next tag combination after X posts
                        if posts_with_current_tag >= posts_per_tag:
                            next_tags = self._get_next_tag_combination()
                            self.posts_cache = []  # Clear cache to force new fetch
                            self.last_fetch_time = 0
                            posts_with_current_tag = 0
                            logger.info(f"Rotating to next tag combination: {next_tags}")
                        
                        logger.info(f"Waiting {self.config['post_interval']} seconds until next post...")
                    else:
                        logger.warning("Failed to post image, trying again in 10 seconds...")
                        await asyncio.sleep(10)
                        continue
                else:
                    logger.warning("No posts available, waiting 60 seconds...")
                    await asyncio.sleep(60)
                    continue
                
                await asyncio.sleep(self.config['post_interval'])
                
            except KeyboardInterrupt:
                logger.info("Bot stopped by user")
                break
            except Exception as e:
                logger.error(f"Unexpected error: {str(e)}")
                await asyncio.sleep(60)
    
    async def run(self):
        """Run bot with command handlers and posting loop"""
        # Create application
        self.application = Application.builder().token(self.bot_token).build()
        
        # Add command handlers
        self.application.add_handler(CommandHandler("favorite", self.favorite_command))
        self.application.add_handler(CommandHandler("unfavorite", self.unfavorite_command))
        self.application.add_handler(CommandHandler("favorites", self.list_favorites_command))
        self.application.add_handler(CommandHandler("blacklist", self.blacklist_command))
        self.application.add_handler(CommandHandler("unblacklist", self.unblacklist_command))
        self.application.add_handler(CommandHandler("stats", self.stats_command))
        self.application.add_handler(CommandHandler("help", self.help_command))
        
        # Initialize the bot
        await self.application.initialize()
        await self.application.start()
        
        logger.info("Command handlers registered, starting posting loop...")
        
        # Run both the posting loop and polling in parallel
        try:
            await asyncio.gather(
                self.application.updater.start_polling(allowed_updates=Update.ALL_TYPES),
                self.run_posting_loop()
            )
        except KeyboardInterrupt:
            logger.info("Shutting down bot...")
        finally:
            await self.application.stop()
            await self.application.shutdown()

async def main():
    bot = E621BotEnhanced()
    await bot.run()

if __name__ == '__main__':
    asyncio.run(main())