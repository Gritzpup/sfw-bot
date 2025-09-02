#!/usr/bin/env python3

import logging
from typing import Dict, List, Optional, Tuple
from datetime import datetime
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database.redis_manager import RedisManager

logger = logging.getLogger(__name__)

class RatingSystem:
    def __init__(self, redis_manager: Optional[RedisManager] = None):
        self.redis = redis_manager or RedisManager()
        self.min_rating = 1
        self.max_rating = 10
    
    def add_rating(self, post_hash: str, user_id: str, rating: int, username: str = None) -> Dict:
        """
        Add or update a user's rating for a post.
        
        Args:
            post_hash: MD5 hash of the post
            user_id: Telegram user ID
            rating: Rating value (1-10)
            username: Optional username for tracking
        
        Returns:
            Result dictionary with success status and message
        """
        # Validate rating
        if not self.min_rating <= rating <= self.max_rating:
            return {
                'success': False,
                'message': f'Rating must be between {self.min_rating} and {self.max_rating}'
            }
        
        # Check if post exists
        post = self.redis.get_post(post_hash)
        if not post:
            return {
                'success': False,
                'message': 'Post not found in database'
            }
        
        try:
            # Get previous rating if exists
            previous_rating = self.redis.redis_client.hget(f'ratings:{post_hash}', user_id)
            
            # Add/update rating
            success = self.redis.add_rating(post_hash, user_id, rating)
            
            if success:
                # Track rating history
                self._track_rating_history(post_hash, user_id, rating, username)
                
                # Update user statistics
                self._update_user_stats(user_id, username)
                
                # Get updated average
                avg_rating = self.get_average_rating(post_hash)
                total_ratings = self.get_rating_count(post_hash)
                
                if previous_rating:
                    message = f'Updated your rating from {previous_rating} to {rating}'
                else:
                    message = f'Added your rating: {rating}/10'
                
                return {
                    'success': True,
                    'message': message,
                    'average_rating': avg_rating,
                    'total_ratings': total_ratings,
                    'previous_rating': float(previous_rating) if previous_rating else None
                }
            else:
                return {
                    'success': False,
                    'message': 'Failed to save rating'
                }
                
        except Exception as e:
            logger.error(f"Error adding rating: {e}")
            return {
                'success': False,
                'message': 'An error occurred while saving rating'
            }
    
    def remove_rating(self, post_hash: str, user_id: str) -> Dict:
        """
        Remove a user's rating for a post.
        
        Args:
            post_hash: MD5 hash of the post
            user_id: Telegram user ID
        
        Returns:
            Result dictionary
        """
        try:
            # Check if rating exists
            rating = self.redis.redis_client.hget(f'ratings:{post_hash}', user_id)
            
            if not rating:
                return {
                    'success': False,
                    'message': 'No rating found for this post'
                }
            
            # Remove rating
            self.redis.redis_client.hdel(f'ratings:{post_hash}', user_id)
            
            # Update average
            self.redis._update_average_rating(post_hash)
            
            # Update stats
            self.redis.redis_client.hincrby(f'user:stats:{user_id}', 'ratings_removed', 1)
            
            return {
                'success': True,
                'message': f'Removed your rating of {rating}/10',
                'removed_rating': float(rating)
            }
            
        except Exception as e:
            logger.error(f"Error removing rating: {e}")
            return {
                'success': False,
                'message': 'An error occurred while removing rating'
            }
    
    def get_user_rating(self, post_hash: str, user_id: str) -> Optional[int]:
        """
        Get a specific user's rating for a post.
        
        Args:
            post_hash: MD5 hash of the post
            user_id: Telegram user ID
        
        Returns:
            User's rating or None
        """
        rating = self.redis.get_rating(post_hash, user_id)
        return int(rating) if rating else None
    
    def get_average_rating(self, post_hash: str) -> Optional[float]:
        """
        Get average rating for a post.
        
        Args:
            post_hash: MD5 hash of the post
        
        Returns:
            Average rating or None
        """
        return self.redis.get_rating(post_hash)
    
    def get_rating_count(self, post_hash: str) -> int:
        """
        Get total number of ratings for a post.
        
        Args:
            post_hash: MD5 hash of the post
        
        Returns:
            Number of ratings
        """
        return self.redis.redis_client.hlen(f'ratings:{post_hash}')
    
    def get_rating_distribution(self, post_hash: str) -> Dict[int, int]:
        """
        Get distribution of ratings for a post.
        
        Args:
            post_hash: MD5 hash of the post
        
        Returns:
            Dictionary mapping rating value to count
        """
        distribution = {i: 0 for i in range(self.min_rating, self.max_rating + 1)}
        
        ratings = self.redis.redis_client.hvals(f'ratings:{post_hash}')
        for rating in ratings:
            try:
                r = int(float(rating))
                if r in distribution:
                    distribution[r] += 1
            except (ValueError, TypeError):
                continue
        
        return distribution
    
    def get_top_rated_posts(self, limit: int = 10, min_ratings: int = 3) -> List[Dict]:
        """
        Get top-rated posts.
        
        Args:
            limit: Maximum number of posts to return
            min_ratings: Minimum number of ratings required
        
        Returns:
            List of post dictionaries with rating info
        """
        try:
            # Get posts sorted by average rating
            top_posts = self.redis.redis_client.zrevrange('posts:by_rating', 0, limit * 2, withscores=True)
            
            results = []
            for post_hash, avg_rating in top_posts:
                # Check minimum ratings requirement
                rating_count = self.get_rating_count(post_hash)
                if rating_count < min_ratings:
                    continue
                
                # Get post data
                post = self.redis.get_post(post_hash)
                if post:
                    post['average_rating'] = round(avg_rating, 1)
                    post['rating_count'] = rating_count
                    post['rating_distribution'] = self.get_rating_distribution(post_hash)
                    results.append(post)
                
                if len(results) >= limit:
                    break
            
            return results
            
        except Exception as e:
            logger.error(f"Error getting top rated posts: {e}")
            return []
    
    def get_user_ratings(self, user_id: str, limit: int = 20) -> List[Dict]:
        """
        Get all ratings by a specific user.
        
        Args:
            user_id: Telegram user ID
            limit: Maximum number of ratings to return
        
        Returns:
            List of rating dictionaries
        """
        try:
            # Get user's recent activity
            recent_posts = self.redis.redis_client.zrevrange(
                f'user:activity:{user_id}', 0, limit - 1, withscores=True
            )
            
            ratings = []
            for post_hash, timestamp in recent_posts:
                rating = self.get_user_rating(post_hash, user_id)
                if rating:
                    post = self.redis.get_post(post_hash)
                    if post:
                        ratings.append({
                            'post_hash': post_hash,
                            'post_id': post.get('id'),
                            'rating': rating,
                            'timestamp': datetime.fromtimestamp(timestamp).isoformat(),
                            'average_rating': self.get_average_rating(post_hash)
                        })
            
            return ratings
            
        except Exception as e:
            logger.error(f"Error getting user ratings: {e}")
            return []
    
    def get_user_stats(self, user_id: str) -> Dict:
        """
        Get statistics for a specific user.
        
        Args:
            user_id: Telegram user ID
        
        Returns:
            User statistics dictionary
        """
        try:
            stats = self.redis.redis_client.hgetall(f'user:stats:{user_id}')
            
            # Convert string values to appropriate types
            for key in ['total_ratings', 'ratings_removed']:
                if key in stats:
                    stats[key] = int(stats[key])
            
            # Get user's average rating given
            user_ratings = self.get_user_ratings(user_id, limit=1000)
            if user_ratings:
                avg_given = sum(r['rating'] for r in user_ratings) / len(user_ratings)
                stats['average_rating_given'] = round(avg_given, 1)
                stats['total_ratings'] = len(user_ratings)
            
            # Get distribution of user's ratings
            distribution = {i: 0 for i in range(self.min_rating, self.max_rating + 1)}
            for r in user_ratings:
                distribution[r['rating']] += 1
            stats['rating_distribution'] = distribution
            
            return stats
            
        except Exception as e:
            logger.error(f"Error getting user stats: {e}")
            return {}
    
    def _track_rating_history(self, post_hash: str, user_id: str, rating: int, username: str = None):
        """
        Track rating history for analytics.
        
        Args:
            post_hash: MD5 hash of the post
            user_id: Telegram user ID
            rating: Rating value
            username: Optional username
        """
        try:
            # Add to rating history
            history_entry = {
                'post_hash': post_hash,
                'user_id': user_id,
                'username': username or 'unknown',
                'rating': rating,
                'timestamp': datetime.now().isoformat()
            }
            
            # Store in sorted set with timestamp as score
            import json
            self.redis.redis_client.zadd(
                'ratings:history',
                {json.dumps(history_entry): datetime.now().timestamp()}
            )
            
            # Keep only last 10000 entries
            self.redis.redis_client.zremrangebyrank('ratings:history', 0, -10001)
            
        except Exception as e:
            logger.warning(f"Error tracking rating history: {e}")
    
    def _update_user_stats(self, user_id: str, username: str = None):
        """
        Update user statistics.
        
        Args:
            user_id: Telegram user ID
            username: Optional username
        """
        try:
            # Update total ratings count
            self.redis.redis_client.hincrby(f'user:stats:{user_id}', 'total_ratings', 1)
            
            # Update last active timestamp
            self.redis.redis_client.hset(
                f'user:stats:{user_id}',
                'last_active',
                datetime.now().isoformat()
            )
            
            # Store username if provided
            if username:
                self.redis.redis_client.hset(f'user:stats:{user_id}', 'username', username)
            
        except Exception as e:
            logger.warning(f"Error updating user stats: {e}")
    
    def get_rating_summary(self, post_hash: str) -> Dict:
        """
        Get comprehensive rating summary for a post.
        
        Args:
            post_hash: MD5 hash of the post
        
        Returns:
            Rating summary dictionary
        """
        try:
            avg_rating = self.get_average_rating(post_hash)
            rating_count = self.get_rating_count(post_hash)
            distribution = self.get_rating_distribution(post_hash)
            
            # Calculate additional statistics
            if rating_count > 0:
                ratings = [int(float(r)) for r in self.redis.redis_client.hvals(f'ratings:{post_hash}')]
                median = sorted(ratings)[len(ratings) // 2] if ratings else 0
                mode = max(distribution.items(), key=lambda x: x[1])[0] if any(distribution.values()) else 0
            else:
                median = 0
                mode = 0
            
            return {
                'average': round(avg_rating, 1) if avg_rating else 0,
                'count': rating_count,
                'median': median,
                'mode': mode,
                'distribution': distribution,
                'stars': self._rating_to_stars(avg_rating) if avg_rating else '',
                'quality': self._rating_to_quality(avg_rating) if avg_rating else 'Unrated'
            }
            
        except Exception as e:
            logger.error(f"Error getting rating summary: {e}")
            return {
                'average': 0,
                'count': 0,
                'median': 0,
                'mode': 0,
                'distribution': {},
                'stars': '',
                'quality': 'Unrated'
            }
    
    def _rating_to_stars(self, rating: float) -> str:
        """
        Convert rating to star representation.
        
        Args:
            rating: Numeric rating
        
        Returns:
            Star string
        """
        if not rating:
            return '☆☆☆☆☆'
        
        full_stars = int(rating / 2)
        half_star = 1 if (rating / 2) - full_stars >= 0.5 else 0
        empty_stars = 5 - full_stars - half_star
        
        return '★' * full_stars + '⭐' * half_star + '☆' * empty_stars
    
    def _rating_to_quality(self, rating: float) -> str:
        """
        Convert rating to quality description.
        
        Args:
            rating: Numeric rating
        
        Returns:
            Quality string
        """
        if rating >= 9:
            return 'Outstanding'
        elif rating >= 8:
            return 'Excellent'
        elif rating >= 7:
            return 'Very Good'
        elif rating >= 6:
            return 'Good'
        elif rating >= 5:
            return 'Average'
        elif rating >= 4:
            return 'Below Average'
        elif rating >= 3:
            return 'Poor'
        else:
            return 'Very Poor'