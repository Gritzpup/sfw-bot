# NSFW Bot - Duplicate Prevention & Telegram Conflicts Fix

## Issues Fixed

### 1. Duplicate Image Prevention
**Problem**: The bot was posting duplicate images because it only tracked the last 20 posted IDs in memory.

**Solution**: Implemented Redis-based persistent duplicate prevention:
- Added `mark_as_posted()` method to track posted content with timestamps
- Added `is_recently_posted()` and `is_hash_recently_posted()` to check for duplicates
- Tracks both post IDs and MD5 hashes for comprehensive duplicate detection
- Configurable prevention period (default: 48 hours)
- Automatic cleanup of old records to prevent Redis growth

### 2. Telegram Error Conflicts
**Problem**: Multiple bot instances causing Telegram API conflicts and "terminated by other" errors.

**Solution**: Implemented comprehensive error handling and instance management:
- Added bot instance locking system using Redis to prevent multiple instances
- Improved Telegram error handling for conflicts, rate limiting, and connection issues
- Added proper retry logic with exponential backoff
- Added graceful fallback from photo/video to document if media fails

### 3. Multiple Running Instances
**Problem**: Multiple bot processes running simultaneously causing conflicts.

**Solution**: 
- Created safe startup script (`start_nsfw_bot_safe.sh`) that kills existing instances
- Added Redis-based instance locking with heartbeat system
- Lock expires automatically if bot crashes
- Clear lock detection and warning system

## Technical Changes

### Redis Manager (database/redis_manager.py)
- Added `mark_as_posted(post_id, md5_hash)` - Mark content as posted
- Added `is_recently_posted(post_id, hours)` - Check for duplicate post IDs  
- Added `is_hash_recently_posted(md5_hash, hours)` - Check for duplicate content hashes
- Added `get_recently_posted_count(hours)` - Get posting statistics
- Added `cleanup_old_posted_records(days)` - Prevent Redis growth

### Main Bot (nsfw_bot_redis.py)
- Integrated Redis-based duplicate prevention in post filtering
- Added instance locking system with heartbeat refresh
- Improved Telegram error handling for conflicts and rate limits
- Added automatic cleanup task for old records
- Removed ineffective in-memory tracking system
- Added proper lock cleanup on shutdown

### Scripts Added
- `start_nsfw_bot_safe.sh` - Safe startup script preventing multiple instances
- `test_duplicate_prevention.py` - Test duplicate prevention functionality
- `test_instance_lock.py` - Test instance locking system

## Configuration
- Duplicate prevention period: 48 hours (configurable)
- Instance lock TTL: 10 minutes with heartbeat refresh
- Cleanup interval: Every 6 hours
- Record retention: 7 days (configurable)

## Usage
```bash
# Safe startup (recommended)
./start_nsfw_bot_safe.sh

# Manual startup (ensure no other instances running)
source venv/bin/activate
python nsfw_bot_redis.py
```

## Testing
Run the test scripts to verify functionality:
```bash
source venv/bin/activate
python test_duplicate_prevention.py
python test_instance_lock.py
```

## Benefits
- ✅ No more duplicate posts within 48 hours
- ✅ No more Telegram API conflicts from multiple instances  
- ✅ Robust error handling and recovery
- ✅ Automatic cleanup prevents Redis from growing indefinitely
- ✅ Safe startup process prevents accidental multiple instances
- ✅ Comprehensive logging for debugging

All systems tested and working correctly!