#!/usr/bin/env python3

import logging
from typing import Dict, List, Optional, Tuple, Any
from datetime import datetime, timedelta
from collections import defaultdict
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.redis_manager import RedisManager

logger = logging.getLogger(__name__)

class StatisticsTracker:
    def __init__(self, redis_manager: Optional[RedisManager] = None):
        self.redis = redis_manager or RedisManager()
    
    def track_post_view(self, post_hash: str, user_id: str = None):
        """
        Track when a post is viewed/sent.
        
        Args:
            post_hash: MD5 hash of the post
            user_id: Optional user ID who viewed it
        """
        try:
            now = datetime.now()
            
            # Increment view counter
            self.redis.redis_client.hincrby(f'post:stats:{post_hash}', 'views', 1)
            
            # Track daily views
            date_key = now.strftime('%Y-%m-%d')
            self.redis.redis_client.zadd(f'stats:posts:daily:{date_key}', {post_hash: 1}, incr=True)
            
            # Track hourly views for recent stats
            hour_key = now.strftime('%Y-%m-%d-%H')
            self.redis.redis_client.zadd(f'stats:posts:hourly:{hour_key}', {post_hash: 1}, incr=True)
            self.redis.redis_client.expire(f'stats:posts:hourly:{hour_key}', 86400)  # Keep for 24 hours
            
            # Track user view if user_id provided
            if user_id:
                self.redis.redis_client.zadd(
                    f'user:views:{user_id}',
                    {post_hash: now.timestamp()}
                )
                
        except Exception as e:
            logger.error(f"Error tracking post view: {e}")
    
    def track_search(self, tags: List[str], user_id: str = None, results_count: int = 0):
        """
        Track search queries.
        
        Args:
            tags: List of tags searched
            user_id: Optional user ID who searched
            results_count: Number of results returned
        """
        try:
            # Track each tag
            for tag in tags:
                self.redis.track_tag_search(tag, user_id)
            
            # Track search query as a whole
            query = ' '.join(sorted(tags))
            now = datetime.now()
            
            # Daily search queries
            date_key = now.strftime('%Y-%m-%d')
            self.redis.redis_client.zadd(f'stats:queries:daily:{date_key}', {query: 1}, incr=True)
            
            # Track search metadata
            search_data = {
                'query': query,
                'timestamp': now.isoformat(),
                'results': results_count,
                'user_id': user_id or 'anonymous'
            }
            
            import json
            self.redis.redis_client.zadd(
                'searches:history',
                {json.dumps(search_data): now.timestamp()}
            )
            
            # Keep only last 1000 searches
            self.redis.redis_client.zremrangebyrank('searches:history', 0, -1001)
            
        except Exception as e:
            logger.error(f"Error tracking search: {e}")
    
    def track_command(self, command: str, user_id: str = None):
        """
        Track bot command usage.
        
        Args:
            command: Command name
            user_id: Optional user ID
        """
        try:
            now = datetime.now()
            
            # Increment command counter
            self.redis.redis_client.zadd('stats:commands:all', {command: 1}, incr=True)
            
            # Daily command stats
            date_key = now.strftime('%Y-%m-%d')
            self.redis.redis_client.zadd(f'stats:commands:daily:{date_key}', {command: 1}, incr=True)
            
            # User command stats
            if user_id:
                self.redis.redis_client.zadd(f'user:commands:{user_id}', {command: 1}, incr=True)
            
        except Exception as e:
            logger.error(f"Error tracking command: {e}")
    
    def track_error(self, error_type: str, error_message: str = None):
        """
        Track errors for monitoring.
        
        Args:
            error_type: Type/category of error
            error_message: Optional error message
        """
        try:
            now = datetime.now()
            
            # Increment error counter
            self.redis.redis_client.zadd('stats:errors:all', {error_type: 1}, incr=True)
            
            # Daily error stats
            date_key = now.strftime('%Y-%m-%d')
            self.redis.redis_client.zadd(f'stats:errors:daily:{date_key}', {error_type: 1}, incr=True)
            
            # Store error details
            if error_message:
                error_data = {
                    'type': error_type,
                    'message': error_message[:500],  # Limit message length
                    'timestamp': now.isoformat()
                }
                
                import json
                self.redis.redis_client.zadd(
                    'errors:log',
                    {json.dumps(error_data): now.timestamp()}
                )
                
                # Keep only last 100 errors
                self.redis.redis_client.zremrangebyrank('errors:log', 0, -101)
            
        except Exception as e:
            logger.error(f"Error tracking error: {e}")
    
    def get_stats_summary(self, period: str = 'daily') -> Dict[str, Any]:
        """
        Get comprehensive statistics summary.
        
        Args:
            period: Time period ('daily', 'weekly', 'monthly', 'all')
        
        Returns:
            Statistics summary dictionary
        """
        try:
            stats = {}
            
            # Get database stats
            stats['database'] = self.redis.get_stats()
            
            # Get period-specific stats
            if period == 'daily':
                stats.update(self._get_daily_stats())
            elif period == 'weekly':
                stats.update(self._get_weekly_stats())
            elif period == 'monthly':
                stats.update(self._get_monthly_stats())
            else:
                stats.update(self._get_all_time_stats())
            
            # Add bot uptime
            stats['bot_uptime'] = self._get_bot_uptime()
            
            # Add system health
            stats['system_health'] = self.redis.health_check()
            
            return stats
            
        except Exception as e:
            logger.error(f"Error getting stats summary: {e}")
            return {}
    
    def _get_daily_stats(self) -> Dict:
        """Get daily statistics."""
        today = datetime.now().strftime('%Y-%m-%d')
        
        return {
            'period': 'daily',
            'date': today,
            'top_tags': self.redis.get_top_tags('daily', 10),
            'top_posts': self._get_top_posts_for_period(f'stats:posts:daily:{today}', 10),
            'top_queries': self._get_top_queries_for_period(f'stats:queries:daily:{today}', 10),
            'commands': self._get_command_stats(f'stats:commands:daily:{today}'),
            'errors': self._get_error_stats(f'stats:errors:daily:{today}'),
            'active_users': self._get_active_users_count('daily')
        }
    
    def _get_weekly_stats(self) -> Dict:
        """Get weekly statistics."""
        week_key = datetime.now().strftime('%Y-W%W')
        
        # Aggregate daily stats for the week
        stats = {
            'period': 'weekly',
            'week': week_key,
            'top_tags': self.redis.get_top_tags('weekly', 10),
            'top_posts': [],
            'top_queries': [],
            'commands': {},
            'errors': {},
            'active_users': self._get_active_users_count('weekly')
        }
        
        # Aggregate last 7 days
        for i in range(7):
            date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
            
            # Aggregate posts
            posts = self._get_top_posts_for_period(f'stats:posts:daily:{date}', 100)
            stats['top_posts'].extend(posts)
            
            # Aggregate queries
            queries = self._get_top_queries_for_period(f'stats:queries:daily:{date}', 100)
            stats['top_queries'].extend(queries)
        
        # Sort and limit aggregated results
        stats['top_posts'] = sorted(stats['top_posts'], key=lambda x: x[1], reverse=True)[:10]
        stats['top_queries'] = sorted(stats['top_queries'], key=lambda x: x[1], reverse=True)[:10]
        
        return stats
    
    def _get_monthly_stats(self) -> Dict:
        """Get monthly statistics."""
        month_key = datetime.now().strftime('%Y-%m')
        
        return {
            'period': 'monthly',
            'month': month_key,
            'top_tags': self.redis.get_top_tags('monthly', 20),
            'top_posts': self._get_top_posts_all_time(20),
            'commands': self._get_command_stats('stats:commands:all'),
            'errors': self._get_error_stats('stats:errors:all'),
            'active_users': self._get_active_users_count('monthly'),
            'growth_metrics': self._get_growth_metrics()
        }
    
    def _get_all_time_stats(self) -> Dict:
        """Get all-time statistics."""
        return {
            'period': 'all_time',
            'top_tags': self.redis.get_top_tags('alltime', 50),
            'top_rated_posts': self._get_top_rated_posts_with_details(10),
            'most_viewed_posts': self._get_most_viewed_posts(10),
            'commands': self._get_command_stats('stats:commands:all'),
            'total_searches': self.redis.redis_client.zcard('searches:history'),
            'total_ratings': self._get_total_ratings_count(),
            'user_statistics': self._get_user_statistics()
        }
    
    def _get_top_posts_for_period(self, key: str, limit: int) -> List[Tuple[str, float]]:
        """Get top posts for a specific period."""
        try:
            return self.redis.redis_client.zrevrange(key, 0, limit - 1, withscores=True)
        except:
            return []
    
    def _get_top_queries_for_period(self, key: str, limit: int) -> List[Tuple[str, float]]:
        """Get top search queries for a specific period."""
        try:
            return self.redis.redis_client.zrevrange(key, 0, limit - 1, withscores=True)
        except:
            return []
    
    def _get_command_stats(self, key: str) -> Dict:
        """Get command usage statistics."""
        try:
            commands = self.redis.redis_client.zrevrange(key, 0, -1, withscores=True)
            return {cmd: int(count) for cmd, count in commands}
        except:
            return {}
    
    def _get_error_stats(self, key: str) -> Dict:
        """Get error statistics."""
        try:
            errors = self.redis.redis_client.zrevrange(key, 0, 9, withscores=True)
            return {error: int(count) for error, count in errors}
        except:
            return {}
    
    def _get_active_users_count(self, period: str) -> int:
        """Get count of active users for a period."""
        try:
            if period == 'daily':
                cutoff = datetime.now() - timedelta(days=1)
            elif period == 'weekly':
                cutoff = datetime.now() - timedelta(days=7)
            else:  # monthly
                cutoff = datetime.now() - timedelta(days=30)
            
            active_users = set()
            
            # Check user activity keys
            for key in self.redis.redis_client.scan_iter('user:activity:*'):
                user_id = key.split(':')[-1]
                
                # Check if user has recent activity
                recent = self.redis.redis_client.zrevrangebyscore(
                    key,
                    '+inf',
                    cutoff.timestamp(),
                    start=0,
                    num=1
                )
                
                if recent:
                    active_users.add(user_id)
            
            return len(active_users)
            
        except:
            return 0
    
    def _get_top_posts_all_time(self, limit: int) -> List[Dict]:
        """Get top posts of all time."""
        try:
            posts = []
            
            # Get posts with most views
            for key in self.redis.redis_client.scan_iter('post:stats:*'):
                post_hash = key.split(':')[-1]
                views = self.redis.redis_client.hget(key, 'views')
                
                if views:
                    post = self.redis.get_post(post_hash)
                    if post:
                        post['total_views'] = int(views)
                        posts.append(post)
            
            # Sort by views and return top
            posts.sort(key=lambda x: x['total_views'], reverse=True)
            return posts[:limit]
            
        except:
            return []
    
    def _get_top_rated_posts_with_details(self, limit: int) -> List[Dict]:
        """Get top-rated posts with full details."""
        try:
            from utils.ratings import RatingSystem
            rating_system = RatingSystem(self.redis)
            return rating_system.get_top_rated_posts(limit)
        except:
            return []
    
    def _get_most_viewed_posts(self, limit: int) -> List[Dict]:
        """Get most viewed posts."""
        return self._get_top_posts_all_time(limit)
    
    def _get_total_ratings_count(self) -> int:
        """Get total number of ratings in the system."""
        try:
            count = 0
            for key in self.redis.redis_client.scan_iter('ratings:*'):
                if not key.startswith('ratings:history'):
                    count += self.redis.redis_client.hlen(key)
            return count
        except:
            return 0
    
    def _get_user_statistics(self) -> Dict:
        """Get overall user statistics."""
        try:
            total_users = 0
            total_ratings = 0
            total_views = 0
            
            for key in self.redis.redis_client.scan_iter('user:stats:*'):
                total_users += 1
                stats = self.redis.redis_client.hgetall(key)
                
                if 'total_ratings' in stats:
                    total_ratings += int(stats['total_ratings'])
            
            for key in self.redis.redis_client.scan_iter('user:views:*'):
                total_views += self.redis.redis_client.zcard(key)
            
            return {
                'total_users': total_users,
                'total_ratings_given': total_ratings,
                'total_post_views': total_views,
                'average_ratings_per_user': round(total_ratings / max(total_users, 1), 1)
            }
            
        except:
            return {}
    
    def _get_growth_metrics(self) -> Dict:
        """Get growth metrics over time."""
        try:
            metrics = {
                'posts_added_today': 0,
                'posts_added_this_week': 0,
                'posts_added_this_month': 0,
                'user_growth_rate': 0
            }
            
            # Count posts added by date
            today = datetime.now().strftime('%Y-%m-%d')
            metrics['posts_added_today'] = self.redis.redis_client.scard(f'posts:date:{today}')
            
            # Weekly posts
            for i in range(7):
                date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
                metrics['posts_added_this_week'] += self.redis.redis_client.scard(f'posts:date:{date}')
            
            # Monthly posts
            for i in range(30):
                date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
                metrics['posts_added_this_month'] += self.redis.redis_client.scard(f'posts:date:{date}')
            
            return metrics
            
        except:
            return {}
    
    def _get_bot_uptime(self) -> str:
        """Get bot uptime if available."""
        try:
            start_time = self.redis.redis_client.get('bot:start_time')
            if start_time:
                start = datetime.fromisoformat(start_time)
                uptime = datetime.now() - start
                
                days = uptime.days
                hours = uptime.seconds // 3600
                minutes = (uptime.seconds % 3600) // 60
                
                return f"{days}d {hours}h {minutes}m"
            return "Unknown"
            
        except:
            return "Unknown"
    
    def format_stats_message(self, stats: Dict) -> str:
        """
        Format statistics into a readable message.
        
        Args:
            stats: Statistics dictionary
        
        Returns:
            Formatted message string
        """
        try:
            lines = []
            
            # Header
            period = stats.get('period', 'unknown')
            lines.append(f"📊 **Statistics Report ({period})**")
            lines.append("")
            
            # Database stats
            if 'database' in stats:
                db = stats['database']
                lines.append("**Database:**")
                lines.append(f"• Total posts: {db.get('total_posts', 0):,}")
                lines.append(f"• Blacklisted: {db.get('blacklisted_posts', 0):,}")
                lines.append(f"• Size: {db.get('database_size', 'Unknown')}")
                lines.append("")
            
            # Top tags
            if 'top_tags' in stats and stats['top_tags']:
                lines.append("**Top 10 Tags:**")
                for i, (tag, count) in enumerate(stats['top_tags'][:10], 1):
                    lines.append(f"{i}. {tag} ({int(count)} searches)")
                lines.append("")
            
            # User activity
            if 'active_users' in stats:
                lines.append(f"**Active Users:** {stats['active_users']}")
                lines.append("")
            
            # Commands
            if 'commands' in stats and stats['commands']:
                lines.append("**Command Usage:**")
                for cmd, count in sorted(stats['commands'].items(), key=lambda x: x[1], reverse=True)[:5]:
                    lines.append(f"• /{cmd}: {count}")
                lines.append("")
            
            # System health
            if 'system_health' in stats:
                health = stats['system_health']
                if health.get('connected'):
                    lines.append("**System Health:** ✅ Healthy")
                    lines.append(f"• Uptime: {stats.get('bot_uptime', 'Unknown')}")
                    lines.append(f"• Memory: {health.get('memory_used', 'Unknown')}")
                else:
                    lines.append("**System Health:** ❌ Issues detected")
            
            return '\n'.join(lines)
            
        except Exception as e:
            logger.error(f"Error formatting stats message: {e}")
            return "Error formatting statistics"