#!/usr/bin/env python3

"""
Test script to verify tag matching is working properly
after fixing the lenient matching logic
"""

import sys
import os
import json

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database.data_processor import DataProcessor

# Mock the db_sync module to test without Redis
class MockDatabaseSync:
    def __init__(self, config):
        self.config = config
    
    def matches_search_tags(self, post_tags: str) -> bool:
        """Same logic as db_sync but without Redis dependency"""
        if not post_tags:
            return False
        
        post_tag_set = set(post_tags.lower().split())
        
        # Check each tag combination
        for combination in self.config['tags']['combinations']:
            # Split combination into required tags, removing operators
            combo_tags = set()
            for part in combination.lower().split():
                # Remove operators like ~, -, score:, etc.
                clean_tag = part.strip('~-+')
                if clean_tag and not clean_tag.startswith('score:') and not clean_tag.startswith('favcount:'):
                    combo_tags.add(clean_tag)
            
            if not combo_tags:
                continue
            
            # More lenient matching based on number of tags
            if len(combo_tags) == 1:
                # Single tag - must match exactly
                if combo_tags.issubset(post_tag_set):
                    return True
            else:
                # Multiple tags - match if at least 50% are present
                matches = len(combo_tags.intersection(post_tag_set))
                if matches >= len(combo_tags) / 2:
                    return True
        
        # Check preferred tags (any match)
        preferred = self.config['preferences'].get('preferred_tags', [])
        if preferred and any(tag.lower() in post_tag_set for tag in preferred):
            return True
        
        # Fallback: Check for common furry/NSFW tags if nothing else matches
        fallback_tags = {'male', 'furry', 'anthro', 'male/male', 'gay', 'nsfw'}
        if post_tag_set.intersection(fallback_tags):
            return True
        
        return False

def test_tag_matching():
    """Test that tag matching is now more lenient"""
    
    # Load config
    with open('config.json', 'r') as f:
        config = json.load(f)
    
    # Initialize classes
    db_sync = MockDatabaseSync(config)
    data_processor = DataProcessor(config)
    
    # Test cases
    test_posts = [
        "male furry anthro wolf",  # Should match (has male and furry)
        "gay male/male nsfw",       # Should match (has gay)
        "solo male anthro",         # Should match (has male)
        "female solo",              # Should NOT match (no relevant tags)
        "landscape scenery",        # Should NOT match (no relevant tags)
        "male gay yiff",           # Should match (has male and gay)
    ]
    
    print("=" * 60)
    print("TESTING TAG MATCHING LOGIC")
    print("=" * 60)
    print(f"Configured tags: {config['tags']['combinations'][:3]}")
    print("-" * 60)
    
    # Test db_sync matches_search_tags
    print("\n[db_sync.matches_search_tags] - CSV Import:")
    for tags in test_posts:
        result = db_sync.matches_search_tags(tags)
        status = "✅ MATCH" if result else "❌ NO MATCH"
        print(f"  {tags:<30} -> {status}")
    
    # Test data_processor matches_tags
    print("\n[data_processor.matches_tags] - Runtime Filtering:")
    for tags in test_posts:
        result = data_processor.matches_tags(tags)
        status = "✅ MATCH" if result else "❌ NO MATCH"
        print(f"  {tags:<30} -> {status}")
    
    print("\n" + "=" * 60)
    print("SUMMARY:")
    print("  - Both functions should now be more lenient")
    print("  - Single tags (like 'gay') should match if present")
    print("  - Multiple tags need only 50% to match")
    print("  - Fallback tags (male, furry, anthro) are accepted")
    print("=" * 60)

if __name__ == "__main__":
    test_tag_matching()