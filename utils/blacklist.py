#!/usr/bin/env python3

import logging
import hashlib
from typing import Dict, List, Optional, Set, Tuple
from datetime import datetime
import sys
import os
import re

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.redis_manager import RedisManager

logger = logging.getLogger(__name__)

class BlacklistManager:
    def __init__(self, redis_manager: Optional[RedisManager] = None):
        self.redis = redis_manager or RedisManager()
    
    def add_hash_to_blacklist(self, md5_hash: str, reason: str = None, user_id: str = None) -> Dict:
        """
        Add a hash to the blacklist.
        
        Args:
            md5_hash: MD5 hash to blacklist
            reason: Optional reason for blacklisting
            user_id: Optional user who initiated the blacklist
        
        Returns:
            Result dictionary
        """
        try:
            # Check if already blacklisted
            if self.redis.is_blacklisted(md5_hash):
                return {
                    'success': False,
                    'message': 'Hash already blacklisted',
                    'hash': md5_hash
                }
            
            # Add to blacklist
            success = self.redis.add_to_blacklist(md5_hash)
            
            if success:
                # Log the blacklist action
                self._log_blacklist_action(md5_hash, 'add', reason, user_id)
                
                # Remove post from active database if exists
                self._remove_post_from_database(md5_hash)
                
                return {
                    'success': True,
                    'message': 'Hash added to blacklist',
                    'hash': md5_hash,
                    'reason': reason
                }
            else:
                return {
                    'success': False,
                    'message': 'Failed to add hash to blacklist',
                    'hash': md5_hash
                }
                
        except Exception as e:
            logger.error(f"Error adding to blacklist: {e}")
            return {
                'success': False,
                'message': f'Error: {str(e)}',
                'hash': md5_hash
            }
    
    def remove_hash_from_blacklist(self, md5_hash: str, user_id: str = None) -> Dict:
        """
        Remove a hash from the blacklist.
        
        Args:
            md5_hash: MD5 hash to remove
            user_id: Optional user who initiated the removal
        
        Returns:
            Result dictionary
        """
        try:
            # Check if blacklisted
            if not self.redis.is_blacklisted(md5_hash):
                return {
                    'success': False,
                    'message': 'Hash not in blacklist',
                    'hash': md5_hash
                }
            
            # Remove from blacklist
            success = self.redis.remove_from_blacklist(md5_hash)
            
            if success:
                # Log the removal
                self._log_blacklist_action(md5_hash, 'remove', None, user_id)
                
                return {
                    'success': True,
                    'message': 'Hash removed from blacklist',
                    'hash': md5_hash
                }
            else:
                return {
                    'success': False,
                    'message': 'Failed to remove hash from blacklist',
                    'hash': md5_hash
                }
                
        except Exception as e:
            logger.error(f"Error removing from blacklist: {e}")
            return {
                'success': False,
                'message': f'Error: {str(e)}',
                'hash': md5_hash
            }
    
    def detect_and_blacklist_deleted_message(self, message_data: Dict) -> Optional[str]:
        """
        Detect hash from a deleted message and add to blacklist.
        
        Args:
            message_data: Message data that may contain image information
        
        Returns:
            MD5 hash if detected and blacklisted, None otherwise
        """
        try:
            # Try to extract hash from various sources
            md5_hash = None
            
            # Check if hash is directly available
            if 'md5' in message_data:
                md5_hash = message_data['md5']
            
            # Check if URL contains hash pattern
            elif 'file_url' in message_data:
                url = message_data['file_url']
                # e621 URL pattern: /data/XX/XX/HASH.ext
                match = re.search(r'/([a-f0-9]{32})\.\w+', url)
                if match:
                    md5_hash = match.group(1)
            
            # Check if we have file data to compute hash
            elif 'file_data' in message_data:
                md5_hash = hashlib.md5(message_data['file_data']).hexdigest()
            
            if md5_hash:
                # Add to blacklist
                result = self.add_hash_to_blacklist(
                    md5_hash,
                    reason='Message deleted by user',
                    user_id=message_data.get('user_id')
                )
                
                if result['success']:
                    logger.info(f"Auto-blacklisted hash from deleted message: {md5_hash}")
                    return md5_hash
            
            return None
            
        except Exception as e:
            logger.error(f"Error detecting hash from deleted message: {e}")
            return None
    
    def get_blacklist_stats(self) -> Dict:
        """
        Get blacklist statistics.
        
        Returns:
            Statistics dictionary
        """
        try:
            blacklist = self.redis.get_blacklist()
            
            # Get recent blacklist actions
            recent_actions = self._get_recent_blacklist_actions(10)
            
            # Analyze reasons
            reasons = {}
            for action in recent_actions:
                if action.get('action') == 'add' and action.get('reason'):
                    reason = action['reason']
                    reasons[reason] = reasons.get(reason, 0) + 1
            
            return {
                'total_blacklisted': len(blacklist),
                'recent_additions': sum(1 for a in recent_actions if a.get('action') == 'add'),
                'recent_removals': sum(1 for a in recent_actions if a.get('action') == 'remove'),
                'top_reasons': sorted(reasons.items(), key=lambda x: x[1], reverse=True),
                'recent_actions': recent_actions
            }
            
        except Exception as e:
            logger.error(f"Error getting blacklist stats: {e}")
            return {}
    
    def check_batch(self, hashes: List[str]) -> Dict[str, bool]:
        """
        Check multiple hashes against blacklist.
        
        Args:
            hashes: List of MD5 hashes to check
        
        Returns:
            Dictionary mapping hash to blacklist status
        """
        results = {}
        
        for md5_hash in hashes:
            results[md5_hash] = self.redis.is_blacklisted(md5_hash)
        
        return results
    
    def import_blacklist(self, hashes: List[str], reason: str = "Bulk import") -> Dict:
        """
        Import multiple hashes to blacklist.
        
        Args:
            hashes: List of MD5 hashes
            reason: Reason for import
        
        Returns:
            Import results
        """
        results = {
            'imported': 0,
            'already_blacklisted': 0,
            'failed': 0
        }
        
        for md5_hash in hashes:
            if self.redis.is_blacklisted(md5_hash):
                results['already_blacklisted'] += 1
            else:
                success = self.redis.add_to_blacklist(md5_hash)
                if success:
                    results['imported'] += 1
                    self._log_blacklist_action(md5_hash, 'add', reason, 'bulk_import')
                else:
                    results['failed'] += 1
        
        return results
    
    def export_blacklist(self) -> List[str]:
        """
        Export all blacklisted hashes.
        
        Returns:
            List of blacklisted MD5 hashes
        """
        return list(self.redis.get_blacklist())
    
    def prune_database(self) -> Dict:
        """
        Remove all blacklisted posts from the database.
        
        Returns:
            Pruning results
        """
        results = {
            'checked': 0,
            'removed': 0,
            'errors': 0
        }
        
        try:
            # Get all blacklisted hashes
            blacklist = self.redis.get_blacklist()
            
            # Check each hash
            for md5_hash in blacklist:
                results['checked'] += 1
                
                # Remove from posts set
                removed = self.redis.redis_client.srem('posts:all', md5_hash)
                
                if removed:
                    results['removed'] += 1
                    
                    # Also remove post data
                    self.redis.redis_client.delete(f'post:hash:{md5_hash}')
                    
                    # Remove from tag indexes
                    post = self.redis.get_post(md5_hash)
                    if post and 'tags' in post:
                        for category, tags in post['tags'].items():
                            for tag in tags:
                                self.redis.redis_client.srem(f'tag:{tag}:posts', md5_hash)
            
            logger.info(f"Database pruning complete: {results}")
            return results
            
        except Exception as e:
            logger.error(f"Error pruning database: {e}")
            results['errors'] += 1
            return results
    
    def _remove_post_from_database(self, md5_hash: str):
        """
        Remove a post from the active database.
        
        Args:
            md5_hash: MD5 hash of the post
        """
        try:
            # Get post data first
            post = self.redis.get_post(md5_hash)
            
            # Remove from main posts set
            self.redis.redis_client.srem('posts:all', md5_hash)
            
            # Remove post data
            self.redis.redis_client.delete(f'post:hash:{md5_hash}')
            
            # Remove from tag indexes if post data available
            if post and 'tags' in post:
                for category, tags in post['tags'].items():
                    for tag in tags:
                        self.redis.redis_client.srem(f'tag:{tag}:posts', md5_hash)
            
            # Remove ratings
            self.redis.redis_client.delete(f'ratings:{md5_hash}')
            self.redis.redis_client.delete(f'rating:avg:{md5_hash}')
            
            # Remove from rating sorted set
            self.redis.redis_client.zrem('posts:by_rating', md5_hash)
            
            # Remove post statistics
            self.redis.redis_client.delete(f'post:stats:{md5_hash}')
            
        except Exception as e:
            logger.warning(f"Error removing post from database: {e}")
    
    def _log_blacklist_action(self, md5_hash: str, action: str, reason: str = None, user_id: str = None):
        """
        Log a blacklist action.
        
        Args:
            md5_hash: MD5 hash
            action: Action type ('add' or 'remove')
            reason: Optional reason
            user_id: Optional user ID
        """
        try:
            import json
            
            log_entry = {
                'hash': md5_hash,
                'action': action,
                'reason': reason,
                'user_id': user_id,
                'timestamp': datetime.now().isoformat()
            }
            
            # Add to log
            self.redis.redis_client.zadd(
                'blacklist:actions:log',
                {json.dumps(log_entry): datetime.now().timestamp()}
            )
            
            # Keep only last 1000 entries
            self.redis.redis_client.zremrangebyrank('blacklist:actions:log', 0, -1001)
            
        except Exception as e:
            logger.warning(f"Error logging blacklist action: {e}")
    
    def _get_recent_blacklist_actions(self, limit: int = 10) -> List[Dict]:
        """
        Get recent blacklist actions.
        
        Args:
            limit: Maximum number of actions to return
        
        Returns:
            List of action dictionaries
        """
        try:
            import json
            
            actions = []
            entries = self.redis.redis_client.zrevrange('blacklist:actions:log', 0, limit - 1)
            
            for entry in entries:
                try:
                    actions.append(json.loads(entry))
                except:
                    continue
            
            return actions
            
        except Exception as e:
            logger.error(f"Error getting recent blacklist actions: {e}")
            return []
    
    def sync_with_config(self, config: Dict) -> Dict:
        """
        Sync blacklist with configuration file.
        
        Args:
            config: Configuration dictionary
        
        Returns:
            Sync results
        """
        results = {
            'tags_processed': 0,
            'new_blacklisted': 0,
            'already_blacklisted': 0
        }
        
        try:
            # Get blacklisted tags from config
            blacklist_tags = config.get('blacklist', {}).get('tags', [])
            
            # Process each post in database
            for key in self.redis.redis_client.scan_iter('post:hash:*'):
                post_hash = key.split(':')[-1]
                post = self.redis.get_post(post_hash)
                
                if post and 'tags' in post:
                    # Check if post has blacklisted tags
                    all_tags = []
                    for category, tags in post['tags'].items():
                        all_tags.extend(tags)
                    
                    # Check for blacklisted tags
                    if any(tag in blacklist_tags for tag in all_tags):
                        results['tags_processed'] += 1
                        
                        if not self.redis.is_blacklisted(post_hash):
                            self.add_hash_to_blacklist(
                                post_hash,
                                reason='Contains blacklisted tags from config'
                            )
                            results['new_blacklisted'] += 1
                        else:
                            results['already_blacklisted'] += 1
            
            return results
            
        except Exception as e:
            logger.error(f"Error syncing with config: {e}")
            return results
    
    def get_blacklist_summary(self) -> str:
        """
        Get a formatted summary of blacklist status.
        
        Returns:
            Formatted summary string
        """
        try:
            stats = self.get_blacklist_stats()
            
            lines = [
                "🚫 **Blacklist Summary**",
                "",
                f"**Total Blacklisted:** {stats.get('total_blacklisted', 0):,}",
                f"**Recent Additions:** {stats.get('recent_additions', 0)}",
                f"**Recent Removals:** {stats.get('recent_removals', 0)}",
                ""
            ]
            
            if stats.get('top_reasons'):
                lines.append("**Top Blacklist Reasons:**")
                for reason, count in stats['top_reasons'][:5]:
                    lines.append(f"• {reason}: {count}")
                lines.append("")
            
            if stats.get('recent_actions'):
                lines.append("**Recent Actions:**")
                for action in stats['recent_actions'][:5]:
                    action_type = "➕" if action['action'] == 'add' else "➖"
                    reason = action.get('reason', 'No reason')
                    lines.append(f"{action_type} {action['hash'][:8]}... - {reason}")
            
            return '\n'.join(lines)
            
        except Exception as e:
            logger.error(f"Error getting blacklist summary: {e}")
            return "Error generating blacklist summary"