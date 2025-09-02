#!/usr/bin/env python3

import os
import sys
import subprocess
from pathlib import Path

def main():
    # Get the directory where this script is located
    script_dir = Path(__file__).parent
    venv_path = script_dir / "venv"
    
    # Check if virtual environment exists
    if not venv_path.exists():
        print("❌ Virtual environment not found. Creating it now...")
        subprocess.run([sys.executable, "-m", "venv", "venv"], cwd=script_dir)
        print("✅ Virtual environment created")
        
        # Install requirements
        pip_path = venv_path / "bin" / "pip"
        print("📦 Installing requirements...")
        subprocess.run([str(pip_path), "install", "-r", "requirements.txt"], cwd=script_dir)
        print("✅ Requirements installed")
    
    # Check if .env file exists
    env_file = script_dir / ".env"
    if not env_file.exists():
        print("❌ .env file not found! Please create it with your bot token and chat ID.")
        print("\nCreate .env file with:")
        print("BOT_TOKEN=your_bot_token_here")
        print("CHAT_ID=your_chat_id_here")
        print("TOPIC_ID=your_topic_id_here  # Optional")
        return
    
    # Check if required environment variables are set
    from dotenv import load_dotenv
    load_dotenv(env_file)
    
    if not os.getenv('BOT_TOKEN'):
        print("❌ BOT_TOKEN not found in .env file!")
        return
    
    if not os.getenv('CHAT_ID'):
        print("❌ CHAT_ID not found in .env file!")
        print("\nTo get your chat ID:")
        print("1. Run: python get_chat_id.py")
        print("2. Send a message in your Telegram group")
        print("3. Copy the chat ID and add it to .env")
        return
    
    print("🤖 Starting Enhanced NSFW Bot...")
    print(f"📍 Chat ID: {os.getenv('CHAT_ID')}")
    
    topic_id = os.getenv('TOPIC_ID')
    if topic_id:
        print(f"💬 Topic ID: {topic_id}")
    else:
        print("💬 Posting to main chat (no topic ID set)")
    
    print("\n✨ Enhanced bot with commands is starting up...")
    print("📝 Commands: /help, /favorite, /blacklist, /stats")
    print("Press Ctrl+C to stop\n")
    
    # Run the bot using the virtual environment's Python
    python_path = venv_path / "bin" / "python"
    bot_script = script_dir / "nsfw_bot_enhanced.py"
    
    try:
        subprocess.run([str(python_path), str(bot_script)], cwd=script_dir)
    except KeyboardInterrupt:
        print("\n\n👋 Bot stopped gracefully")

if __name__ == "__main__":
    main()