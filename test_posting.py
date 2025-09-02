#!/usr/bin/env python3

"""
Diagnostic script to test bot posting capabilities
"""

import os
import sys
import asyncio
import json
from dotenv import load_dotenv
from telegram import Bot
from telegram.error import TelegramError

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager

load_dotenv()

async def test_posting():
    """Test bot posting functionality"""
    
    bot_token = os.getenv('BOT_TOKEN')
    chat_id = os.getenv('CHAT_ID')
    topic_id = os.getenv('TOPIC_ID')
    
    if not bot_token or not chat_id:
        print("❌ Missing BOT_TOKEN or CHAT_ID in .env file")
        return
    
    print(f"📋 Configuration:")
    print(f"  Bot Token: {bot_token[:10]}...")
    print(f"  Chat ID: {chat_id}")
    print(f"  Topic ID: {topic_id if topic_id else 'None'}")
    print()
    
    bot = Bot(bot_token)
    
    # Test 1: Bot info
    print("🧪 Test 1: Getting bot info...")
    try:
        bot_info = await bot.get_me()
        print(f"  ✅ Bot username: @{bot_info.username}")
    except Exception as e:
        print(f"  ❌ Failed to get bot info: {e}")
        return
    
    # Test 2: Send text message
    print("\n🧪 Test 2: Sending text message...")
    try:
        message = await bot.send_message(
            chat_id=chat_id,
            text="🧪 Test message from diagnostic script",
            message_thread_id=topic_id if topic_id else None
        )
        print(f"  ✅ Text message sent: ID {message.message_id}")
    except Exception as e:
        print(f"  ❌ Failed to send text: {e}")
        print(f"  Hint: Check if chat_id is correct and bot has permission")
        return
    
    # Test 3: Get a post from database
    print("\n🧪 Test 3: Getting post from database...")
    try:
        redis = RedisManager(port=16379)
        all_posts = redis.redis_client.smembers('posts:all')
        
        if not all_posts:
            print("  ❌ No posts in database")
            return
        
        # Get first post
        post_hash = list(all_posts)[0]
        post = redis.get_post(post_hash)
        
        if not post:
            print("  ❌ Could not retrieve post from database")
            return
        
        print(f"  ✅ Found post {post.get('id')}")
        print(f"  Post keys: {list(post.keys())}")
        
        file_url = post.get('file_url') or post.get('file', {}).get('url', '')
        print(f"  File URL: {file_url[:50] if file_url else 'NONE'}...")
        
        if not file_url:
            print("  ⚠️ Post has no file URL!")
            print("  This is why images aren't being sent")
            
            # Check if file data exists in other format
            if 'file' in post:
                print(f"  File data exists: {post['file']}")
            
            return
        
    except Exception as e:
        print(f"  ❌ Database error: {e}")
        return
    
    # Test 4: Send image
    print("\n🧪 Test 4: Sending image from post...")
    try:
        caption = f"🧪 Test image\\nPost #{post.get('id', 'Unknown')}"
        
        # Escape for MarkdownV2
        special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
        for char in special_chars:
            caption = caption.replace(char, f'\\{char}')
        
        if file_url.endswith(('.jpg', '.jpeg', '.png')):
            print(f"  Sending as photo...")
            message = await bot.send_photo(
                chat_id=chat_id,
                photo=file_url,
                caption=caption,
                parse_mode='MarkdownV2',
                message_thread_id=topic_id if topic_id else None
            )
            print(f"  ✅ Photo sent: Message ID {message.message_id}")
            
        elif file_url.endswith(('.gif', '.webm', '.mp4')):
            print(f"  Sending as video...")
            message = await bot.send_video(
                chat_id=chat_id,
                video=file_url,
                caption=caption,
                parse_mode='MarkdownV2',
                message_thread_id=topic_id if topic_id else None
            )
            print(f"  ✅ Video sent: Message ID {message.message_id}")
            
        else:
            print(f"  Sending as document (ext: {file_url.split('.')[-1]})...")
            message = await bot.send_document(
                chat_id=chat_id,
                document=file_url,
                caption=caption,
                parse_mode='MarkdownV2',
                message_thread_id=topic_id if topic_id else None
            )
            print(f"  ✅ Document sent: Message ID {message.message_id}")
        
    except TelegramError as e:
        print(f"  ❌ Telegram error: {e}")
        if 'Wrong file identifier' in str(e):
            print("  Hint: The file URL might be invalid or expired")
        elif 'Chat not found' in str(e):
            print("  Hint: The chat_id might be incorrect")
        elif 'No rights' in str(e):
            print("  Hint: Bot doesn't have permission to send in this chat")
    except Exception as e:
        print(f"  ❌ Error sending image: {e}")
    
    # Test 5: Check multiple posts
    print("\n🧪 Test 5: Checking file URLs in database...")
    sample_size = min(10, len(all_posts))
    posts_with_urls = 0
    posts_without_urls = 0
    
    for post_hash in list(all_posts)[:sample_size]:
        post = redis.get_post(post_hash)
        if post:
            file_url = post.get('file_url') or post.get('file', {}).get('url', '')
            if file_url:
                posts_with_urls += 1
            else:
                posts_without_urls += 1
    
    print(f"  Checked {sample_size} posts:")
    print(f"  ✅ With file URLs: {posts_with_urls}")
    print(f"  ❌ Without file URLs: {posts_without_urls}")
    
    if posts_without_urls > 0:
        print("\n  ⚠️ Some posts don't have file URLs!")
        print("  Run 'npm run sync:tags' to fetch posts with proper URLs")
    
    print("\n✅ Diagnostic complete!")

if __name__ == "__main__":
    asyncio.run(test_posting())