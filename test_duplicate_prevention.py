#!/usr/bin/env python3

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.redis_manager import RedisManager
import time

def test_duplicate_prevention():
    print("=== Testing Duplicate Prevention System ===")
    
    try:
        # Initialize Redis manager
        redis_mgr = RedisManager()
        print("✓ Connected to Redis")
        
        # Test marking posts as posted
        test_post_id = "12345"
        test_md5 = "abcdef123456"
        
        print(f"\n1. Testing marking post {test_post_id} as posted...")
        result = redis_mgr.mark_as_posted(test_post_id, test_md5)
        print(f"   Result: {'✓ Success' if result else '✗ Failed'}")
        
        # Test checking if recently posted
        print(f"\n2. Testing if post {test_post_id} is recently posted...")
        is_recent = redis_mgr.is_recently_posted(test_post_id, hours=24)
        print(f"   Recently posted: {'✓ Yes' if is_recent else '✗ No'}")
        
        # Test checking by hash
        print(f"\n3. Testing if hash {test_md5} is recently posted...")
        is_hash_recent = redis_mgr.is_hash_recently_posted(test_md5, hours=24)
        print(f"   Hash recently posted: {'✓ Yes' if is_hash_recent else '✗ No'}")
        
        # Test getting count
        print(f"\n4. Testing recently posted count...")
        count = redis_mgr.get_recently_posted_count(hours=24)
        print(f"   Posts in last 24 hours: {count}")
        
        # Test with different post
        test_post_id2 = "67890"
        print(f"\n5. Testing unmarked post {test_post_id2}...")
        is_recent2 = redis_mgr.is_recently_posted(test_post_id2, hours=24)
        print(f"   Recently posted: {'✗ No' if not is_recent2 else '✓ Yes (unexpected)'}")
        
        print("\n=== Duplicate Prevention Test Complete ===")
        
        if result and is_recent and is_hash_recent and not is_recent2:
            print("✓ All tests passed!")
            return True
        else:
            print("✗ Some tests failed!")
            return False
            
    except Exception as e:
        print(f"✗ Test failed with error: {e}")
        return False

if __name__ == "__main__":
    success = test_duplicate_prevention()
    sys.exit(0 if success else 1)