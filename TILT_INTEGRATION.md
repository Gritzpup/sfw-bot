# NSFW Bot - Tilt Integration Complete

## ✅ What's Now in Tilt

Your NSFW bot is fully integrated into Tilt with automatic conflict prevention:

### Services Added:
1. **`redis-nsfw`** - Fresh Redis backend (port 16379)
2. **`nsfw-bot`** - Python bot with duplicate prevention (depends on Redis)

### Utility Commands Added:
1. **`kill-nsfw-bots`** - Emergency cleanup of all bot processes
2. **`clear-bot-locks`** - Clear Redis instance locks 
3. **`nsfw-bot-status`** - Check bot processes and Redis status
4. **`nsfw-bot-stats`** - View posting statistics and database info

## 🚀 How to Use

### Access Tilt UI
```bash
cd /home/ubuntubox/Documents/Github
tilt up
# Then visit http://localhost:10350
```

### In Tilt UI:

#### Start the Bot:
1. Click **`redis-nsfw`** → Press trigger to start Redis
2. Click **`nsfw-bot`** → Press trigger to start bot (will auto-depend on Redis)

#### Restart After Server Reboot:
1. Just run `tilt up` 
2. Click the services to restart them
3. Tilt will automatically handle dependencies and conflicts

#### Emergency Cleanup:
- Click **`kill-nsfw-bots`** to force-kill all processes
- Click **`clear-bot-locks`** to clear Redis locks
- Then restart the services normally

#### Monitor Status:
- Click **`nsfw-bot-status`** to see what's running
- Click **`nsfw-bot-stats`** to see posting statistics

## 🔧 What This Fixes

### ✅ **No More Telegram Conflicts**
- Only ONE bot instance can run (Tilt manages this)
- Fresh Redis backend on every restart
- Proper dependency management (bot waits for Redis)

### ✅ **No More Duplicates**
- Redis-based 48-hour duplicate prevention
- Tracks both post IDs and content hashes
- Persistent across restarts

### ✅ **Easy Management**
- Visual status in Tilt UI
- One-click start/stop/restart
- Built-in conflict resolution tools
- Real-time logs for debugging

### ✅ **Server Restart Friendly**
- Just run `tilt up` after reboot
- Click the services to restart
- No manual cleanup needed

## 🎯 Workflow

**After server restart:**
1. `cd /home/ubuntubox/Documents/Github && tilt up`
2. Open http://localhost:10350 
3. Click `redis-nsfw` to start Redis
4. Click `nsfw-bot` to start bot
5. ✅ Everything works with no conflicts!

**If there are conflicts:**
1. Click `kill-nsfw-bots` (emergency cleanup)
2. Click `clear-bot-locks` (clear locks)
3. Restart `redis-nsfw` then `nsfw-bot`
4. ✅ Clean slate, no conflicts!

**To check status anytime:**
- Click `nsfw-bot-status` for process info
- Click `nsfw-bot-stats` for posting stats
- View service logs in real-time in Tilt UI

## 📊 Benefits

- **Visual Management**: See all services in Tilt dashboard
- **Dependency Management**: Bot automatically waits for Redis
- **Conflict Prevention**: Built-in duplicate instance detection
- **Easy Restart**: One-click service management
- **Real-time Logs**: Debug issues instantly
- **Statistics**: Track posting activity and duplicates

Everything is now managed through Tilt - no more separate scripts or systemd services needed!