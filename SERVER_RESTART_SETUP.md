# Server Restart - Automatic NSFW Bot Startup

## ✅ What's Now Configured

When your server restarts, the NSFW bot will automatically:

1. **Kill all existing bot processes** (prevents conflicts)
2. **Stop and restart Redis server completely** (fresh backend)
3. **Clear all stale locks** (clean slate)
4. **Start only ONE bot instance** (no duplicates)
5. **Auto-restart if crashes** (reliable service)

## 🔧 How It Works

### Systemd Service
- **Service**: `nsfw-bot-auto.service` (user-level systemd)
- **Auto-start**: Enabled to start automatically when server boots
- **Auto-restart**: Will restart the bot if it crashes
- **Clean shutdown**: Properly cleans up Redis and locks when stopping

### Scripts Created
- `cleanup_and_prepare.sh` - Kills everything and starts fresh Redis
- `run_bot_forever.sh` - Runs bot with auto-restart on crashes  
- `stop_bot_clean.sh` - Clean shutdown of bot and Redis
- `bot-control.sh` - Manual control interface

## 🚀 Usage

### Automatic (After Server Restart)
The bot starts automatically - **no action needed!**

### Manual Control
```bash
cd /home/ubuntubox/Documents/Github/nsfw-bot

# Check status
./bot-control.sh status

# Start service
./bot-control.sh start

# Stop service  
./bot-control.sh stop

# Restart service
./bot-control.sh restart

# View logs
./bot-control.sh logs

# Emergency cleanup
./bot-control.sh clean
```

## 🔍 What Fixed

### ❌ Before (Problems)
- Multiple bot instances running simultaneously
- "Terminated by other" Telegram errors
- Duplicate image posts
- Old Redis data causing conflicts
- Manual startup required

### ✅ After (Fixed)
- **Only ONE bot instance** can run (Redis locking)
- **No Telegram conflicts** (proper error handling)
- **No duplicate posts** (48-hour prevention)
- **Fresh Redis backend** on every restart
- **Automatic startup** on server boot
- **Auto-recovery** from crashes

## 📊 Monitoring

Check everything is working:
```bash
./bot-control.sh status
```

This shows:
- ✅ Service status (active/inactive)
- ✅ Running bot processes
- ✅ Redis server status  
- ✅ Instance locks
- ✅ Recent logs with `./bot-control.sh logs`

## 🔧 Technical Details

**Service Location**: `~/.config/systemd/user/nsfw-bot-auto.service`
**Redis Port**: 16379 (isolated from system Redis)
**Lock Duration**: 48 hours duplicate prevention
**Auto-restart**: 30 seconds after crash
**Log Retention**: Last 100 startup events in Redis

## ✅ Ready!

Your server is now configured for completely automatic, conflict-free bot operation. 

**On next reboot, the bot will start automatically with:**
- Fresh Redis backend
- No duplicate instances 
- No Telegram conflicts
- No duplicate posts

Everything is handled automatically!