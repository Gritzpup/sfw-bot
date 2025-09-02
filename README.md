# Enhanced NSFW Bot for Telegram

An advanced bot that posts images from e621 with intelligent filtering, user commands, and quality controls to your Telegram group.

## 🚀 New Features

- **User Commands**: Any user in the group can use commands
- **Favorite Artists**: Prioritize posts from favorite artists
- **Blacklist System**: Filter out unwanted tags and artists
- **Quality Filters**: Minimum score, favorites, and dimension requirements
- **Enhanced Stats**: Detailed post information and bot statistics
- **Smart Tag Rotation**: Cycles through tag combinations with quality filters

## Setup Instructions

### 1. Quick Start
```bash
# Run the bot (handles venv and dependencies automatically)
python run.py
```

### 2. Get Your Chat ID
First, you need to get your Telegram group's chat ID:

```bash
python get_chat_id.py
```

Then:
1. Add your bot to your Telegram group
2. Send any message in the group (or in a specific topic)
3. The script will display the chat ID and topic ID
4. Copy both IDs

### 3. Configure the Bot
Add your chat ID to the `.env` file:

```
BOT_TOKEN=your_bot_token_here
CHAT_ID=-1001234567890
TOPIC_ID=123  # Optional: for posting to a specific forum topic
```

## 📝 Bot Commands

All commands work for any user in the group:

### Artist Management
- `/favorite artist_name` - Add artist to favorites (posts prioritized)
- `/unfavorite artist_name` - Remove artist from favorites
- `/favorites` - List all favorite artists

### Content Filtering
- `/blacklist [tag]` - Add tag to blacklist or show current blacklist
- `/unblacklist tag` - Remove tag from blacklist

### Information
- `/stats` - Show bot statistics (uptime, posts sent, filters)
- `/help` - Show command help

## 🎨 Features

### Smart Filtering
- **Blacklist System**: Automatically excludes unwanted tags
- **Quality Thresholds**: Minimum score and favorite requirements
- **Dimension Filters**: Skip low-resolution images
- **Artist Blacklist**: Block specific artists
- **Rating Filters**: Control content ratings (safe/questionable/explicit)

### Enhanced Post Information
- Artist name (with ⭐ for favorites)
- Character and species tags
- Score and favorite count
- Content rating with color indicators
- Image dimensions and file size
- Source links when available

### Intelligent Tag Management
The bot cycles through tag combinations with quality filters:
```json
"gay order:score"           // Sorted by score
"gay furry score:>50"       // High-quality furry content
"gay cute favcount:>25"     // Popular cute posts
"gay ~(muscular bara)"      // Muscular OR bara content
```

## ⚙️ Configuration

Edit `config.json` to customize behavior:

```json
{
  "blacklist": {
    "tags": ["gore", "scat", "vore"],
    "artists": [],
    "min_score": -50,
    "min_favcount": -10,
    "excluded_ratings": []
  },
  "preferences": {
    "favorite_artists": [],
    "file_size_limit_mb": 20,
    "min_dimensions": {
      "width": 500,
      "height": 500
    },
    "show_search_info": true,
    "detailed_stats": true
  }
}
```

### e621 Search Syntax
- **AND**: `tag1 tag2` (space between tags)
- **OR**: `~(tag1 tag2)` (any tag in parentheses)
- **NOT**: `-tag` (exclude tag)
- **Score Filter**: `score:>100`
- **Favorites Filter**: `favcount:>50`
- **Sort Order**: `order:score` or `order:favcount`
- **Rating**: `rating:s` (s=safe, q=questionable, e=explicit)

## 📊 Statistics Tracking

The bot tracks:
- Total posts sent
- Favorite artists added by users
- Posts skipped due to blacklist
- Posts skipped due to quality filters
- Bot uptime

## 🔒 Security

- Bot token stored in `.env` (never committed)
- Duplicate prevention using MD5 hashes
- Rate limiting compliance
- Proper error handling

## 🛑 Stopping the Bot

Press `Ctrl+C` to stop the bot gracefully.

## 📝 Example Usage

1. User adds favorite artist:
   ```
   /favorite zaush
   ✅ Added 'zaush' to favorite artists!
   ```

2. User blacklists a tag:
   ```
   /blacklist gore
   ✅ Added 'gore' to blacklist!
   ```

3. Check statistics:
   ```
   /stats
   📊 Bot Statistics
   ⏱️ Uptime: 2h 15m
   📤 Posts sent: 270
   ⭐ Favorite artists: 5
   🚫 Blacklisted tags: 8
   ```

## 🤝 Contributing

Feel free to submit issues or pull requests to improve the bot!