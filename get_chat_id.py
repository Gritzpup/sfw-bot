#!/usr/bin/env python3

import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from dotenv import load_dotenv
import os

load_dotenv()

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    message = update.message
    
    print("\n" + "="*50)
    print(f"Chat ID: {chat.id}")
    print(f"Chat Type: {chat.type}")
    print(f"Chat Title: {chat.title}")
    print(f"Message from: {user.username} (@{user.username})")
    
    # Check if message is in a forum topic
    if message.message_thread_id:
        print(f"Topic/Thread ID: {message.message_thread_id}")
    else:
        print("Topic/Thread ID: None (Main chat or topics not enabled)")
    
    print("="*50 + "\n")
    
    response_text = (
        f"✅ Chat ID obtained!\n\n"
        f"Chat ID: `{chat.id}`\n"
        f"Chat Type: {chat.type}\n"
    )
    
    if message.message_thread_id:
        response_text += f"Topic/Thread ID: `{message.message_thread_id}`\n"
    else:
        response_text += "Topic/Thread ID: None (using main chat)\n"
    
    response_text += "\nSave these IDs for your bot configuration."
    
    await update.message.reply_text(
        response_text,
        parse_mode='Markdown'
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Hi! Send any message in your group and I'll tell you the chat ID.\n\n"
        "Add me to your group and send a message there to get the group's chat ID."
    )

def main():
    token = os.getenv('BOT_TOKEN')
    if not token:
        print("❌ Error: BOT_TOKEN not found in .env file")
        return
    
    print("🤖 Bot started! Waiting for messages...")
    print("Add this bot to your group and send any message to get the chat ID.")
    
    application = Application.builder().token(token).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.ALL, handle_message))
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()