#!/usr/bin/env python3

import redis
import json
import logging
from typing import Dict, List, Optional, Set, Any, Tuple
from datetime import datetime, timedelta
from redis.exceptions import ConnectionError, TimeoutError

logger = logging.getLogger(__name__)

class RedisManager:
    def __init__(self, host='127.0.0.1', port=16379, db=0):
        self.host = host
        self.port = port
        self.db = db
        self.redis_client = None
        self.pipeline = None
        self.connect()
    
    def connect(self):
        try:
            self.redis_client = redis.Redis(
                host=self.host,
                port=self.port,
                db=self.db,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                connection_pool=redis.ConnectionPool(
                    max_connections=50,
                    host=self.host,
                    port=self.port,
                    db=self.db
                ),
                retry_on_timeout=True,
                retry_on_error=[ConnectionError, TimeoutError]
            )
            self.redis_client.ping()
            logger.info(f"Connected to Redis on {self.host}:{self.port}")
        except (ConnectionError, TimeoutError) as e:
            logger.error(f"Failed to connect to Redis: {e}")
            raise
    
    def disconnect(self):
        if self.redis_client:
            self.redis_client.close()
            logger.info("Disconnected from Redis")
    
    # Post Management
    def store_post(self, post_data: Dict) -> bool:
        try:
            md5_hash = post_data.get('md5')
            if not md5_hash:
                return False
            
            # Handle both old and new score formats
            score_data = post_data.get('score', 0)
            if isinstance(score_data, dict):
                score = score_data.get('total', 0)
            else:
                score = score_data
            
            # Handle fav_count similarly
            fav_data = post_data.get('fav_count', 0)
            if isinstance(fav_data, dict):
                fav_count = fav_data.get('total', 0)
            else:
                fav_count = fav_data
            
            # Get file_url from top level or from file object
            file_url = post_data.get('file_url', '')
            if not file_url and 'file' in post_data:
                file_url = post_data.get('file', {}).get('url', '')
            
            # Get preview_url from top level or from preview object
            preview_url = post_data.get('preview_url', '')
            if not preview_url and 'preview' in post_data:
                preview_url = post_data.get('preview', {}).get('url', '')
            
            # Build tag_string for easier matching
            tag_string = post_data.get('tag_string', '')
            if not tag_string and 'tags' in post_data:
                tag_list = []
                tags = post_data.get('tags', {})
                if isinstance(tags, dict):
                    for category in tags.values():
                        if isinstance(category, list):
                            tag_list.extend(category)
                tag_string = ' '.join(tag_list)
            
            # Store post data as hash
            key = f"post:hash:{md5_hash}"
            post_info = {
                'id': str(post_data.get('id', '')),
                'tags': json.dumps(post_data.get('tags', {})),
                'tag_string': tag_string,  # Store for easy matching
                'score': str(score),
                'fav_count': str(fav_count),
                'rating': post_data.get('rating', ''),
                'file_url': file_url,
                'preview_url': preview_url,
                'artist': json.dumps(post_data.get('tags', {}).get('artist', [])),
                'created_at': post_data.get('created_at', ''),
                'updated_at': datetime.now().isoformat(),
                'width': str(post_data.get('file', {}).get('width', 0)),
                'height': str(post_data.get('file', {}).get('height', 0)),
                'file_size': str(post_data.get('file', {}).get('size', 0)),
                'file_ext': post_data.get('file_ext', post_data.get('file', {}).get('ext', ''))
            }
            
            # Use pipeline for atomic operations
            pipe = self.redis_client.pipeline()
            pipe.hset(key, mapping=post_info)
            pipe.sadd('posts:all', md5_hash)
            
            # Add to tag indexes
            tags = post_data.get('tags', {})
            if isinstance(tags, dict):
                for tag_category, tag_list in tags.items():
                    # Ensure tag_list is actually a list
                    if isinstance(tag_list, list):
                        for tag in tag_list:
                            # Ensure tag is a string (convert if necessary)
                            if tag is not None:
                                try:
                                    tag_str = str(tag) if not isinstance(tag, str) else tag
                                    if tag_str:  # Only add non-empty strings
                                        pipe.sadd(f'tag:{tag_str}:posts', md5_hash)
                                        pipe.zincrby('tag:popularity', 1, tag_str)
                                except Exception:
                                    # Skip problematic tags
                                    continue
            
            # Add to date index
            date_str = datetime.now().strftime('%Y-%m-%d')
            pipe.sadd(f'posts:date:{date_str}', md5_hash)
            
            pipe.execute()
            return True
            
        except Exception as e:
            logger.error(f"Error storing post {post_data.get('id', 'unknown')}: {e}")
            return False
    
    def get_post(self, md5_hash: str) -> Optional[Dict]:
        try:
            key = f"post:hash:{md5_hash}"
            raw_data = self.redis_client.hgetall(key)
            
            if raw_data:
                # Decode bytes to strings if needed
                post_data = {}
                for field, value in raw_data.items():
                    field_str = field.decode('utf-8') if isinstance(field, bytes) else field
                    value_str = value.decode('utf-8') if isinstance(value, bytes) else value
                    post_data[field_str] = value_str
                
                # Parse JSON fields
                if 'tags' in post_data:
                    try:
                        post_data['tags'] = json.loads(post_data['tags'])
                    except (json.JSONDecodeError, TypeError):
                        post_data['tags'] = {}
                    
                    # Use stored tag_string or reconstruct it
                    if 'tag_string' not in post_data or not post_data.get('tag_string'):
                        tag_list = []
                        if isinstance(post_data['tags'], dict):
                            for category in post_data['tags'].values():
                                if isinstance(category, list):
                                    tag_list.extend(category)
                        post_data['tag_string'] = ' '.join(tag_list)
                
                if 'artist' in post_data:
                    try:
                        post_data['artist'] = json.loads(post_data['artist'])
                    except (json.JSONDecodeError, TypeError):
                        post_data['artist'] = []
                
                # Convert numeric strings back to numbers
                for field in ['score', 'fav_count', 'width', 'height', 'file_size']:
                    if field in post_data:
                        try:
                            post_data[field] = int(post_data[field])
                        except (ValueError, TypeError):
                            post_data[field] = 0
                
                # Ensure md5 is in the post data
                post_data['md5'] = md5_hash
                
                return post_data
            return None
            
        except Exception as e:
            logger.error(f"Error getting post: {e}")
            return None
    
    def bulk_store_posts(self, posts: List[Dict]) -> int:
        stored_count = 0
        pipe = self.redis_client.pipeline()
        
        for i, post in enumerate(posts):
            if self.store_post(post):
                stored_count += 1
            
            # Execute pipeline every 100 posts
            if (i + 1) % 100 == 0:
                pipe.execute()
                pipe = self.redis_client.pipeline()
        
        # Execute remaining commands
        if len(pipe):
            pipe.execute()
        
        return stored_count
    
    # Blacklist Management
    def add_to_blacklist(self, md5_hash: str) -> bool:
        try:
            # Add to blacklist set
            self.redis_client.sadd('blacklist:hashes', md5_hash)
            
            # Remove from active posts
            self.redis_client.srem('posts:all', md5_hash)
            
            # Log blacklist action
            self.redis_client.zadd('blacklist:log', {
                json.dumps({'hash': md5_hash, 'timestamp': datetime.now().isoformat()}): 
                datetime.now().timestamp()
            })
            
            return True
        except Exception as e:
            logger.error(f"Error adding to blacklist: {e}")
            return False
    
    def is_blacklisted(self, md5_hash: str) -> bool:
        return self.redis_client.sismember('blacklist:hashes', md5_hash)
    
    def get_blacklist(self) -> Set[str]:
        return set(self.redis_client.smembers('blacklist:hashes'))
    
    def remove_from_blacklist(self, md5_hash: str) -> bool:
        return self.redis_client.srem('blacklist:hashes', md5_hash) > 0
    
    # Rating System
    def add_rating(self, md5_hash: str, user_id: str, rating: int) -> bool:
        if not 1 <= rating <= 10:
            return False
        
        try:
            # Store individual rating
            self.redis_client.hset(f'ratings:{md5_hash}', user_id, rating)
            
            # Update average rating
            self._update_average_rating(md5_hash)
            
            # Track user activity
            self.redis_client.zadd(f'user:activity:{user_id}', {
                md5_hash: datetime.now().timestamp()
            })
            
            return True
        except Exception as e:
            logger.error(f"Error adding rating: {e}")
            return False
    
    def get_rating(self, md5_hash: str, user_id: str = None) -> Optional[float]:
        try:
            if user_id:
                # Get specific user's rating
                rating = self.redis_client.hget(f'ratings:{md5_hash}', user_id)
                return float(rating) if rating else None
            else:
                # Get average rating
                avg = self.redis_client.get(f'rating:avg:{md5_hash}')
                return float(avg) if avg else None
        except Exception as e:
            logger.error(f"Error getting rating: {e}")
            return None
    
    def _update_average_rating(self, md5_hash: str):
        ratings = self.redis_client.hvals(f'ratings:{md5_hash}')
        if ratings:
            avg = sum(float(r) for r in ratings) / len(ratings)
            self.redis_client.set(f'rating:avg:{md5_hash}', avg)
            
            # Update sorted set for top-rated posts
            self.redis_client.zadd('posts:by_rating', {md5_hash: avg})
    
    # Statistics
    def track_tag_search(self, tag: str, user_id: str = None):
        try:
            now = datetime.now()
            
            # Daily stats
            date_key = now.strftime('%Y-%m-%d')
            self.redis_client.zadd(f'stats:tags:daily:{date_key}', {tag: 1}, incr=True)
            
            # Weekly stats
            week_key = now.strftime('%Y-W%W')
            self.redis_client.zadd(f'stats:tags:weekly:{week_key}', {tag: 1}, incr=True)
            
            # Monthly stats
            month_key = now.strftime('%Y-%m')
            self.redis_client.zadd(f'stats:tags:monthly:{month_key}', {tag: 1}, incr=True)
            
            # All-time stats
            self.redis_client.zadd('stats:tags:alltime', {tag: 1}, incr=True)
            
            # User-specific stats if user_id provided
            if user_id:
                self.redis_client.zadd(f'user:searches:{user_id}', {
                    tag: datetime.now().timestamp()
                })
                
        except Exception as e:
            logger.error(f"Error tracking tag search: {e}")
    
    def get_top_tags(self, period: str = 'daily', limit: int = 10) -> List[Tuple[str, float]]:
        try:
            if period == 'daily':
                key = f'stats:tags:daily:{datetime.now().strftime("%Y-%m-%d")}'
            elif period == 'weekly':
                key = f'stats:tags:weekly:{datetime.now().strftime("%Y-W%W")}'
            elif period == 'monthly':
                key = f'stats:tags:monthly:{datetime.now().strftime("%Y-%m")}'
            else:
                key = 'stats:tags:alltime'
            
            # Get top tags with scores
            results = self.redis_client.zrevrange(key, 0, limit - 1, withscores=True)
            return results
            
        except Exception as e:
            logger.error(f"Error getting top tags: {e}")
            return []
    
    def get_stats(self) -> Dict[str, Any]:
        try:
            stats = {
                'total_posts': self.redis_client.scard('posts:all'),
                'blacklisted_posts': self.redis_client.scard('blacklist:hashes'),
                'total_ratings': sum(
                    len(self.redis_client.hkeys(key))
                    for key in self.redis_client.scan_iter('ratings:*')
                ),
                'top_tags_daily': self.get_top_tags('daily', 10),
                'top_tags_weekly': self.get_top_tags('weekly', 10),
                'top_rated_posts': self.redis_client.zrevrange('posts:by_rating', 0, 9, withscores=True),
                'database_size': self.redis_client.info('memory')['used_memory_human'],
                'last_sync': self.redis_client.get('sync:last_update') or 'Never'
            }
            return stats
        except Exception as e:
            logger.error(f"Error getting stats: {e}")
            return {}
    
    # Maintenance
    def prune_old_data(self, days: int = 30):
        try:
            cutoff_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
            
            # Remove old daily stats
            for key in self.redis_client.scan_iter('stats:tags:daily:*'):
                date_str = key.split(':')[-1]
                if date_str < cutoff_date:
                    self.redis_client.delete(key)
            
            logger.info(f"Pruned data older than {days} days")
            
        except Exception as e:
            logger.error(f"Error pruning old data: {e}")
    
    def health_check(self) -> Dict[str, Any]:
        try:
            info = self.redis_client.info()
            return {
                'connected': True,
                'version': info['redis_version'],
                'uptime_days': info['uptime_in_days'],
                'memory_used': info['used_memory_human'],
                'memory_peak': info['used_memory_peak_human'],
                'connected_clients': info['connected_clients'],
                'total_commands': info['total_commands_processed']
            }
        except Exception as e:
            return {'connected': False, 'error': str(e)}
    
    def clear_database(self, confirm: bool = False):
        if confirm:
            self.redis_client.flushdb()
            logger.warning("Database cleared")
        else:
            logger.warning("Database clear requested but not confirmed")
    
    # Posted Content Tracking for Duplicate Prevention
    def mark_as_posted(self, post_id: str, md5_hash: str = None) -> bool:
        """Mark a post as posted to prevent duplicates"""
        try:
            current_time = datetime.now()
            timestamp = current_time.timestamp()
            
            # Add to posted IDs with timestamp
            self.redis_client.zadd('posted:ids', {str(post_id): timestamp})
            
            # Also track by MD5 hash if provided
            if md5_hash:
                self.redis_client.zadd('posted:hashes', {md5_hash: timestamp})
            
            # Track daily posting count
            date_key = current_time.strftime('%Y-%m-%d')
            self.redis_client.hincrby(f'posted:daily:{date_key}', 'count', 1)
            
            # Expire daily counter after 30 days
            self.redis_client.expire(f'posted:daily:{date_key}', 30 * 24 * 3600)
            
            logger.debug(f"Marked post {post_id} as posted")
            return True
        except Exception as e:
            logger.error(f"Error marking post as posted: {e}")
            return False
    
    def is_recently_posted(self, post_id: str, hours: int = 24) -> bool:
        """Check if a post was posted recently"""
        try:
            cutoff_time = (datetime.now() - timedelta(hours=hours)).timestamp()
            score = self.redis_client.zscore('posted:ids', str(post_id))
            
            if score is None:
                return False
            
            return score > cutoff_time
        except Exception as e:
            logger.error(f"Error checking if post was recently posted: {e}")
            return False
    
    def is_hash_recently_posted(self, md5_hash: str, hours: int = 24) -> bool:
        """Check if a post hash was posted recently"""
        try:
            cutoff_time = (datetime.now() - timedelta(hours=hours)).timestamp()
            score = self.redis_client.zscore('posted:hashes', md5_hash)
            
            if score is None:
                return False
            
            return score > cutoff_time
        except Exception as e:
            logger.error(f"Error checking if hash was recently posted: {e}")
            return False
    
    def get_recently_posted_count(self, hours: int = 24) -> int:
        """Get count of posts made in the last N hours"""
        try:
            cutoff_time = (datetime.now() - timedelta(hours=hours)).timestamp()
            return self.redis_client.zcount('posted:ids', cutoff_time, '+inf')
        except Exception as e:
            logger.error(f"Error getting recently posted count: {e}")
            return 0
    
    def cleanup_old_posted_records(self, days: int = 7):
        """Clean up old posted records to prevent Redis from growing too large"""
        try:
            cutoff_time = (datetime.now() - timedelta(days=days)).timestamp()
            
            # Remove old posted IDs
            removed_ids = self.redis_client.zremrangebyscore('posted:ids', 0, cutoff_time)
            
            # Remove old posted hashes
            removed_hashes = self.redis_client.zremrangebyscore('posted:hashes', 0, cutoff_time)
            
            logger.info(f"Cleaned up {removed_ids} old posted IDs and {removed_hashes} old hashes")
            return removed_ids + removed_hashes
        except Exception as e:
            logger.error(f"Error cleaning up old posted records: {e}")
            return 0