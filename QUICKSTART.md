# 🚀 Quick Start Guide

## One Command Setup

Just run:
```bash
npm run dev
```

That's it! This command will:
- ✅ Check and install all dependencies (Redis, Python packages)
- ✅ Create necessary directories
- ✅ Start Redis on port 16379
- ✅ **Automatically sync 5+ years of e621 data** (first run only, ~30-60 min)
- ✅ Filter posts by your configured tags during import
- ✅ Start the Telegram bot when ready
- ✅ Handle shutdown gracefully with Ctrl+C

## First Time Setup

If running for the first time:

1. **Install Node.js** (if not installed)
   ```bash
   curl -fsSL https://deb.nodesource.com/setup_lts.x | sudo -E bash -
   sudo apt-get install -y nodejs
   ```

2. **Run the bot**
   ```bash
   npm run dev
   ```

3. **Configure** (if prompted)
   - The script will create a `.env` template
   - Edit `.env` with your Telegram credentials:
     - `BOT_TOKEN` - Get from @BotFather on Telegram
     - `CHAT_ID` - Your chat ID (run `npm run chat-id` to get it)
     - `TOPIC_ID` - Optional forum topic ID

4. **Wait for Automatic Sync**
   - On first run, the bot automatically downloads 5+ years of data
   - This takes 30-60 minutes but only happens once
   - The bot will start automatically when complete

## Available Commands

| Command | Description |
|---------|-------------|
| `npm run dev` | Start everything (auto-syncs on first run) |
| `npm run setup` | Interactive setup wizard |
| `npm run sync:fix` | Fix tag syncing - fetches posts matching your tags |
| `npm run test:tags` | Diagnose tag matching issues |
| `npm run sync:quick` | Quick sync with basic tags |
| `npm run memory` | Check memory usage (limited to 2GB) |
| `npm run cleanup` | Clean database and free memory |
| `npm run clean` | Stop all processes |

## 🔧 Fix Tag Syncing Issues

If the bot isn't posting images:

### Quick Diagnosis
```bash
npm run test:tags
```
This shows if your database has posts matching your tags.

### Quick Fix
```bash
npm run sync:fix
```
This fetches posts that actually match your configured tags.

## Bot Commands

Once running, use these commands in Telegram:

- `/post` - Get a random post
- `/search <tags>` - Search specific tags
- `/rate <1-10>` - Rate the last post
- `/stats` - View statistics
- `/blacklist` - View blacklist info
- `/dbinfo` - Check database status
- `/autopost status` - Check auto-posting

## Troubleshooting

### Bot Not Posting Images?
```bash
# 1. Diagnose the issue
npm run test:tags

# 2. Fix tag syncing
npm run sync:fix

# 3. Restart bot
npm run dev
```

### Tags Too Specific?
Edit `config.json` and use simpler tags:
```json
{
  "tags": {
    "combinations": ["male", "furry", "anthro"]
  }
}
```

### Port 16379 Already in Use?
```bash
npm run clean
npm run dev
```

### Memory Issues?
```bash
npm run cleanup  # Frees memory
npm run memory   # Check usage (max 2GB)
```

### Need to Reconfigure?
```bash
npm run setup
```

### Want to Re-sync Database?
```bash
npm run clean
redis-cli -p 16379 FLUSHDB  # Clear database
npm run sync:fix  # Sync with proper tags
```

## System Requirements

- Ubuntu/Debian Linux (or WSL)
- Node.js 14+
- Python 3.8+
- **2GB RAM** (hard limited - won't exceed)
- 1GB free disk space (auto-cleanup enabled)

## What Happens Behind the Scenes

When you run `npm run dev`, the script:

1. **Checks dependencies** - Installs Redis and Python packages if needed
2. **Creates directories** - Sets up redis_data/, logs/, etc.
3. **Starts Redis** - Launches Redis server on port 16379
4. **Checks database** - If empty, automatically syncs 5+ years of data
5. **Filters content** - Only keeps posts matching your tags in config.json
6. **Starts bot** - Runs the Telegram bot with all features
7. **Monitors** - Restarts bot if it crashes, handles Ctrl+C gracefully

Everything is automated - just run `npm run dev` and wait for the magic! 🎉

**Note:** First run takes 30-60 minutes to download and filter 5+ years of e621 data. Subsequent runs start instantly with your populated database.