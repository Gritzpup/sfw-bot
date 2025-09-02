#!/usr/bin/env python3

import sys
import os
import json
from datetime import datetime
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager

def test_instance_lock():
    print("=== Testing Instance Lock System ===")
    
    try:
        redis_mgr = RedisManager()
        print("✓ Connected to Redis")
        
        # Clear any existing locks
        redis_mgr.redis_client.delete('bot:instance_lock')
        print("✓ Cleared existing locks")
        
        # Test setting a lock
        lock_data = {
            'timestamp': datetime.now().isoformat(),
            'pid': os.getpid(),
            'host': 'test_host'
        }
        
        result = redis_mgr.redis_client.setex(
            'bot:instance_lock',
            600,  # 10 minutes
            json.dumps(lock_data)
        )
        
        print(f"✓ Set instance lock: {result}")
        
        # Test reading the lock
        lock_value = redis_mgr.redis_client.get('bot:instance_lock')
        if lock_value:
            lock_info = json.loads(lock_value)
            print(f"✓ Lock info: PID={lock_info['pid']}, Host={lock_info['host']}")
        
        # Test lock expiry
        ttl = redis_mgr.redis_client.ttl('bot:instance_lock')
        print(f"✓ Lock TTL: {ttl} seconds")
        
        # Clean up
        redis_mgr.redis_client.delete('bot:instance_lock')
        print("✓ Cleaned up test lock")
        
        print("\n=== Instance Lock Test Complete ===")
        return True
        
    except Exception as e:
        print(f"✗ Test failed with error: {e}")
        return False

if __name__ == "__main__":
    success = test_instance_lock()
    sys.exit(0 if success else 1)