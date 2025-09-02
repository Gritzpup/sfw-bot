# E621 Bot with Redis Database - Setup Guide

## Overview

This enhanced version of the NSFW bot uses Redis as a local database to store and manage e621 posts, enabling features like:

- **Local database** of 5+ years of filtered e621 content
- **User ratings** (1-10 scale) for all posts
- **Advanced statistics** tracking (daily, weekly, monthly)
- **Automatic blacklisting** of deleted messages
- **Daily database sync** with e621 exports
- **Tag-based filtering** during import to reduce storage

## System Architecture

```
┌─────────────────┐     ┌──────────────┐     ┌─────────────┐
│   Telegram Bot  │────▶│ Redis DB     │────▶│ E621 Exports│
│  (nsfw_bot_redis)│     │ (Port 16379) │     │  (CSV files)│
└─────────────────┘     └──────────────┘     └─────────────┘
         │                      │
         ▼                      ▼
┌─────────────────┐     ┌──────────────┐
│  Rating System  │     │   Statistics │
│   Blacklist     │     │   Tracking   │
└─────────────────┘     └──────────────┘
```

## Prerequisites

- Ubuntu/Debian Linux (or similar)
- Python 3.8+
- Redis server
- 10+ GB free disk space (for database)
- Telegram Bot Token

## Installation

### 1. Install Redis

```bash
sudo apt-get update
sudo apt-get install redis-server redis-tools
```

### 2. Install Python Dependencies

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install requirements
pip install -r requirements.txt
```

### 3. Configure the Bot

Edit `.env` file with your credentials:
```bash
BOT_TOKEN=your_telegram_bot_token
CHAT_ID=your_chat_id
TOPIC_ID=optional_topic_id
```

Edit `config.json` to set your search tags and preferences.

### 4. Start Redis

```bash
# Start Redis with custom configuration
redis-server redis.conf
```

Redis will run on port **16379** without password authentication (local use only).

### 5. Initial Database Sync

This downloads historical data from e621 and filters it based on your tags:

```bash
# Sync last 1 year of data (recommended for first run)
python3 initial_db_sync.py --years 1

# Or sync specific date range
python3 initial_db_sync.py --start-date 2024-01-01 --end-date 2024-12-31

# Or limit number of posts
python3 initial_db_sync.py --days 30 --limit 10000
```

**Note:** Initial sync can take 30-60 minutes depending on the date range.

### 6. Start the Bot

```bash
# Use the startup script
./start_redis_bot.sh

# Or manually
python3 nsfw_bot_redis.py
```

## Bot Commands

| Command | Description | Example |
|---------|-------------|---------|
| `/start` | Show help message | `/start` |
| `/post` | Get random post from database | `/post` |
| `/search <tags>` | Search with specific tags | `/search dragon cute` |
| `/rate <1-10>` | Rate the last posted image | `/rate 8` |
| `/stats [period]` | View statistics | `/stats weekly` |
| `/sync` | Manual database sync (admin only) | `/sync` |
| `/blacklist` | View blacklist info | `/blacklist` |
| `/favorite <artist>` | Add favorite artist | `/favorite conditional_dnp` |
| `/unfavorite <artist>` | Remove favorite artist | `/unfavorite artist_name` |

## Daily Sync Setup

Add to crontab for automatic daily syncs:

```bash
# Edit crontab
crontab -e

# Add this line (runs at 3 AM daily)
0 3 * * * /home/ubuntubox/Documents/Github/nsfw-bot/daily_sync.sh
```

## Database Management

### Check Database Status

```bash
# Connect to Redis
redis-cli -p 16379

# Check database size
INFO memory

# Count total posts
SCARD posts:all

# Count blacklisted posts
SCARD blacklist:hashes
```

### Backup Database

```bash
# Create backup
redis-cli -p 16379 --rdb backup.rdb

# Restore from backup
redis-cli -p 16379 FLUSHDB
redis-cli -p 16379 --pipe < backup.rdb
```

### Clear Database

```bash
# WARNING: This deletes all data!
redis-cli -p 16379 FLUSHDB
```

## Features

### 1. Rating System
- Users can rate posts 1-10
- Tracks individual user ratings
- Calculates average ratings
- Shows rating distribution

### 2. Statistics Tracking
- **Daily Stats**: Top tags, posts, searches
- **Weekly Stats**: Aggregated weekly data
- **Monthly Stats**: Long-term trends
- **All-time Stats**: Complete history

### 3. Blacklist Management
- Automatic detection of deleted messages
- Hash-based blacklisting
- Tag and artist blacklisting
- Blacklist sync with config

### 4. Database Sync
- Daily incremental updates
- Historical data import
- Tag-based filtering during import
- Automatic pruning of blacklisted content

## Performance Tuning

### Redis Configuration
The `redis.conf` file is optimized for:
- 4GB maximum memory
- LRU eviction policy
- AOF persistence for durability
- Disabled dangerous commands

### Import Filtering
Posts are filtered during import by:
- Matching tag combinations in config
- Quality thresholds (score, favorites)
- Blacklisted tags/artists
- File size and dimensions

## Monitoring

### Check Logs

```bash
# Bot logs
tail -f logs/daily_sync_*.log

# Redis logs
tail -f redis_data/redis.log
```

### Health Check

```bash
# Check Redis health
redis-cli -p 16379 ping

# Check bot status
ps aux | grep nsfw_bot_redis
```

## Troubleshooting

### Redis Won't Start
- Check if port 16379 is in use: `lsof -i :16379`
- Check Redis logs: `tail redis_data/redis.log`
- Ensure redis_data directory exists

### Bot Can't Connect to Redis
- Verify Redis is running: `redis-cli -p 16379 ping`
- Check Redis connection settings in redis_manager.py

### Sync Fails
- Check internet connection
- Verify e621 exports are available
- Check disk space: `df -h`

### Out of Memory
- Reduce max_cache_size in config.json
- Adjust maxmemory in redis.conf
- Prune old data: `python3 -c "from database.redis_manager import RedisManager; RedisManager().prune_old_data(30)"`

## Security Notes

- Redis is bound to localhost only (127.0.0.1)
- No password authentication (secure for local use only)
- Dangerous commands disabled (FLUSHDB, FLUSHALL)
- No external Redis access

## Data Storage Estimates

- **1 year of filtered data**: ~500MB - 1GB
- **5 years of filtered data**: ~2-5GB
- **Memory usage**: ~1-2GB RAM
- **Disk usage**: ~5-10GB with exports

## Advanced Usage

### Custom Tag Processing

Edit `database/data_processor.py` to modify tag matching logic.

### Rating Analytics

```python
from utils.ratings import RatingSystem
rating_system = RatingSystem()

# Get top rated posts
top_posts = rating_system.get_top_rated_posts(limit=20)

# Get user statistics
user_stats = rating_system.get_user_stats('user_id')
```

### Statistics API

```python
from utils.statistics import StatisticsTracker
stats = StatisticsTracker()

# Get comprehensive stats
summary = stats.get_stats_summary('weekly')

# Track custom events
stats.track_command('custom_command', 'user_id')
```

## Support

For issues or questions:
1. Check the logs in `logs/` directory
2. Verify Redis is running and accessible
3. Ensure all Python dependencies are installed
4. Check your config.json syntax

## License

This bot is for personal use only. Respect e621's terms of service and API guidelines.