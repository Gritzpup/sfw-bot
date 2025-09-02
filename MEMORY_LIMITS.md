# Memory Management - 2GB Limit

This project is strictly limited to 2GB total memory usage to prevent system crashes.

## Memory Allocation

- **Redis**: 512MB maximum
- **Python Bot**: 512MB 
- **Node.js Dev**: 256MB
- **Sync Scripts**: 512MB (temporary during sync)
- **Buffer**: 256MB
- **TOTAL**: 2GB maximum

## Key Changes Made

### 1. Redis Configuration (`redis.conf`)
- `maxmemory 512mb` - Hard limit on Redis memory
- `maxmemory-policy volatile-lru` - Removes old keys when limit reached
- `appendonly no` - Disabled AOF to save memory
- Reduced persistence frequency

### 2. Automatic Cleanup
- Deletes CSV export files after processing (saves 6GB+)
- Limits database to 10,000 most recent posts
- Cleans old logs and temp files
- Runs on every startup

### 3. Memory-Efficient Processing
- CSV files processed in chunks (not loaded fully into memory)
- Posts fetched in small batches
- Automatic file deletion after processing

## Commands

### Check Memory Usage
```bash
npm run memory
```

### Continuous Memory Monitoring
```bash
npm run memory:watch
```

### Manual Cleanup
```bash
npm run cleanup
```

## Automatic Protection

1. **Startup Cleanup**: Runs automatically when you start the bot
2. **File Deletion**: CSV exports deleted after processing
3. **Database Trimming**: Keeps only 10,000 recent posts
4. **Memory Monitoring**: Alert at 1.5GB, emergency cleanup at 1.8GB

## If Memory Issues Occur

1. Stop the bot: `npm run kill`
2. Run cleanup: `npm run cleanup`
3. Check memory: `npm run memory`
4. Restart: `npm run dev`

## Systemd Service (Optional)

To enforce memory limits at OS level:

```bash
# Install service
sudo cp nsfw-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable nsfw-bot
sudo systemctl start nsfw-bot
```

This enforces:
- Hard limit of 2GB memory
- 50% CPU usage maximum
- Automatic restart on failure

## Warning Signs

Watch for these in logs:
- "Memory usage high!" - Approaching limit
- "CRITICAL: Memory usage exceeds" - Emergency cleanup triggered
- "maxmemory" errors from Redis - Database full

## Prevention

- Don't run full sync (`sync:full`) - use `sync:tags` instead
- Keep auto-cleanup enabled
- Monitor with `npm run memory:watch` during heavy operations
- Use `sync:quick` for testing (fetches only ~60 posts)