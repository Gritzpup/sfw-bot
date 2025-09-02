#!/usr/bin/env python3

import re
import json
import logging
from typing import Dict, List, Set, Optional, Tuple
from datetime import datetime

logger = logging.getLogger(__name__)

class DataProcessor:
    def __init__(self, config: Dict):
        self.config = config
        self.tag_combinations = self._prepare_tag_combinations()
        self.blacklist_tags = set(tag.lower() for tag in config['blacklist']['tags'])
        self.blacklist_artists = set(artist.lower() for artist in config['blacklist']['artists'])
        self.preferred_tags = set(tag.lower() for tag in config['preferences'].get('preferred_tags', []))
        
        # Compile regex patterns for better performance
        self.tag_patterns = self._compile_tag_patterns()
    
    def _prepare_tag_combinations(self) -> List[Set[str]]:
        """
        Prepare tag combinations for efficient matching.
        
        Returns:
            List of tag sets for each combination
        """
        combinations = []
        
        for combo in self.config['tags']['combinations']:
            # Handle different tag syntax
            tags = set()
            
            # Split by spaces but handle special operators
            parts = combo.lower().split()
            
            for part in parts:
                # Remove operators like ~, -, etc.
                clean_tag = re.sub(r'^[~\-\+]', '', part)
                if clean_tag and not clean_tag.startswith('score:') and not clean_tag.startswith('favcount:'):
                    tags.add(clean_tag)
            
            if tags:
                combinations.append(tags)
        
        return combinations
    
    def _compile_tag_patterns(self) -> Dict[str, re.Pattern]:
        """
        Compile regex patterns for tag matching.
        
        Returns:
            Dictionary of compiled patterns
        """
        patterns = {}
        
        # Pattern for score filters
        patterns['score'] = re.compile(r'score:([><=])(\d+)')
        
        # Pattern for favcount filters
        patterns['favcount'] = re.compile(r'favcount:([><=])(\d+)')
        
        # Pattern for order
        patterns['order'] = re.compile(r'order:(\w+)')
        
        # Pattern for rating
        patterns['rating'] = re.compile(r'rating:([sqe])')
        
        return patterns
    
    def extract_filters(self, tag_string: str) -> Dict:
        """
        Extract filter conditions from a tag string.
        
        Args:
            tag_string: Tag string with potential filters
        
        Returns:
            Dictionary of extracted filters
        """
        filters = {
            'min_score': None,
            'min_favcount': None,
            'order': None,
            'rating': None
        }
        
        # Extract score filter
        score_match = self.tag_patterns['score'].search(tag_string)
        if score_match:
            operator, value = score_match.groups()
            if operator == '>':
                filters['min_score'] = int(value)
        
        # Extract favcount filter
        fav_match = self.tag_patterns['favcount'].search(tag_string)
        if fav_match:
            operator, value = fav_match.groups()
            if operator == '>':
                filters['min_favcount'] = int(value)
        
        # Extract order
        order_match = self.tag_patterns['order'].search(tag_string)
        if order_match:
            filters['order'] = order_match.group(1)
        
        # Extract rating
        rating_match = self.tag_patterns['rating'].search(tag_string)
        if rating_match:
            filters['rating'] = rating_match.group(1)
        
        return filters
    
    def matches_tags(self, post_tags: str, search_tags: Optional[str] = None) -> bool:
        """
        Check if post tags match search criteria.
        
        Args:
            post_tags: Space-separated string of post tags
            search_tags: Optional specific search string to match against
        
        Returns:
            True if tags match criteria
        """
        if not post_tags:
            return False
        
        post_tag_set = set(post_tags.lower().split())
        
        # If specific search tags provided
        if search_tags:
            search_set = set(search_tags.lower().split())
            # Remove filter tags
            search_set = {tag for tag in search_set 
                         if not any(tag.startswith(p) for p in ['score:', 'favcount:', 'order:', 'rating:'])}
            
            # More lenient matching - if ANY tag matches, consider it a match
            # This helps with tags like "gay" which might be too specific
            if len(search_set) == 1:
                return bool(search_set.intersection(post_tag_set))
            else:
                # For multiple tags, require all to match
                return search_set.issubset(post_tag_set)
        
        # Check against configured combinations
        for combo_tags in self.tag_combinations:
            # More lenient: if the post has at least 50% of the combo tags, match
            if len(combo_tags) == 1:
                # Single tag must match exactly
                if combo_tags.issubset(post_tag_set):
                    return True
            else:
                # Multiple tags - match if at least half are present
                matches = len(combo_tags.intersection(post_tag_set))
                if matches >= len(combo_tags) / 2:
                    return True
        
        # Check if has any preferred tags
        if self.preferred_tags and post_tag_set.intersection(self.preferred_tags):
            return True
        
        return False
    
    def is_quality_post(self, post: Dict) -> bool:
        """
        Check if post meets quality criteria.
        
        Args:
            post: Post dictionary
        
        Returns:
            True if post meets quality standards
        """
        try:
            # Check score (handle both old int format and new dict format)
            score_data = post.get('score', 0)
            if isinstance(score_data, dict):
                score = int(score_data.get('total', 0))
            else:
                score = int(score_data)
            
            min_score = self.config['blacklist'].get('min_score', -100)
            if score < min_score:
                return False
            
            # Check favorites (handle both formats just in case)
            fav_data = post.get('fav_count', 0)
            if isinstance(fav_data, dict):
                fav_count = int(fav_data.get('total', 0))
            else:
                fav_count = int(fav_data)
            
            min_favcount = self.config['blacklist'].get('min_favcount', -50)
            if fav_count < min_favcount:
                return False
            
            # Check downvotes if available
            if 'down_score' in post:
                max_downvotes = self.config['blacklist'].get('max_downvotes', 50)
                if int(post.get('down_score', 0)) > max_downvotes:
                    return False
            
            # Check file size
            if 'file_size' in post:
                max_size = self.config['preferences'].get('file_size_limit_mb', 50) * 1024 * 1024
                if int(post.get('file_size', 0)) > max_size:
                    return False
            
            # Check dimensions
            min_dims = self.config['preferences'].get('min_dimensions', {})
            if min_dims:
                width = int(post.get('image_width', 0))
                height = int(post.get('image_height', 0))
                
                if width < min_dims.get('width', 0) or height < min_dims.get('height', 0):
                    return False
            
            return True
            
        except (ValueError, TypeError) as e:
            logger.warning(f"Error checking post quality: {e}")
            return False
    
    def contains_blacklisted_content(self, post: Dict) -> Tuple[bool, str]:
        """
        Check if post contains blacklisted content.
        
        Args:
            post: Post dictionary
        
        Returns:
            Tuple of (is_blacklisted, reason)
        """
        # Collect all tags from the post (handles both API format and database format)
        post_tags = set()
        
        # Check if tags are in nested dictionary format (database format)
        if 'tags' in post and isinstance(post['tags'], dict):
            for category, tags_list in post['tags'].items():
                if isinstance(tags_list, list):
                    post_tags.update(tag.lower() for tag in tags_list)
        
        # Also check tag_string format (API format)
        if 'tag_string' in post:
            post_tags.update(post.get('tag_string', '').lower().split())
        
        # Check for blacklisted tags
        blacklisted_tags = post_tags.intersection(self.blacklist_tags)
        if blacklisted_tags:
            return True, f"Blacklisted tags: {', '.join(blacklisted_tags)}"
        
        # Check artists
        artist_tags = post.get('tag_string_artist', '').lower().split()
        blacklisted_artists = [a for a in artist_tags if a in self.blacklist_artists]
        if blacklisted_artists:
            return True, f"Blacklisted artists: {', '.join(blacklisted_artists)}"
        
        # Check rating
        rating = post.get('rating', '')
        excluded_ratings = self.config['blacklist'].get('excluded_ratings', [])
        if rating in excluded_ratings:
            return True, f"Excluded rating: {rating}"
        
        return False, ""
    
    def calculate_post_score(self, post: Dict) -> float:
        """
        Calculate a weighted score for post ranking.
        
        Args:
            post: Post dictionary
        
        Returns:
            Calculated score
        """
        try:
            # Handle both old int format and new dict format for score
            score_data = post.get('score', 0)
            if isinstance(score_data, dict):
                base_score = float(score_data.get('total', 0))
            else:
                base_score = float(score_data)
            
            # Handle both formats for fav_count
            fav_data = post.get('fav_count', 0)
            if isinstance(fav_data, dict):
                fav_count = float(fav_data.get('total', 0))
            else:
                fav_count = float(fav_data)
            
            # Weight favorites more heavily
            weighted_score = base_score + (fav_count * 2)
            
            # Boost for preferred tags
            post_tags = set(post.get('tag_string', '').lower().split())
            preferred_matches = len(post_tags.intersection(self.preferred_tags))
            weighted_score += preferred_matches * 10
            
            # Boost for favorite artists
            artist_tags = post.get('tag_string_artist', '').lower().split()
            favorite_artists = self.config['preferences'].get('favorite_artists', [])
            if any(artist in favorite_artists for artist in artist_tags):
                weighted_score += 50
            
            # Penalty for older posts (optional freshness factor)
            if 'created_at' in post:
                try:
                    created = datetime.fromisoformat(post['created_at'].replace('Z', '+00:00'))
                    age_days = (datetime.now() - created.replace(tzinfo=None)).days
                    if age_days > 365:  # Older than a year
                        weighted_score *= 0.9
                except:
                    pass
            
            return weighted_score
            
        except Exception as e:
            logger.warning(f"Error calculating post score: {e}")
            return 0.0
    
    def filter_and_rank_posts(self, posts: List[Dict]) -> List[Dict]:
        """
        Filter and rank a list of posts.
        
        Args:
            posts: List of post dictionaries
        
        Returns:
            Filtered and ranked list of posts
        """
        filtered_posts = []
        
        for post in posts:
            # Check if matches tags
            if not self.matches_tags(post.get('tag_string', '')):
                continue
            
            # Check quality
            if not self.is_quality_post(post):
                continue
            
            # Check blacklist
            is_blacklisted, reason = self.contains_blacklisted_content(post)
            if is_blacklisted:
                logger.debug(f"Post {post.get('id')} blacklisted: {reason}")
                continue
            
            # Calculate score for ranking
            post['weighted_score'] = self.calculate_post_score(post)
            filtered_posts.append(post)
        
        # Sort by weighted score
        filtered_posts.sort(key=lambda p: p['weighted_score'], reverse=True)
        
        return filtered_posts
    
    def batch_process_posts(self, posts: List[Dict], batch_size: int = 100) -> Dict[str, List[Dict]]:
        """
        Process posts in batches and categorize them.
        
        Args:
            posts: List of post dictionaries
            batch_size: Size of each batch
        
        Returns:
            Dictionary with categorized posts
        """
        results = {
            'accepted': [],
            'blacklisted': [],
            'low_quality': [],
            'no_match': []
        }
        
        for i in range(0, len(posts), batch_size):
            batch = posts[i:i + batch_size]
            
            for post in batch:
                # Check tag match
                if not self.matches_tags(post.get('tag_string', '')):
                    results['no_match'].append(post)
                    continue
                
                # Check blacklist
                is_blacklisted, reason = self.contains_blacklisted_content(post)
                if is_blacklisted:
                    post['blacklist_reason'] = reason
                    results['blacklisted'].append(post)
                    continue
                
                # Check quality
                if not self.is_quality_post(post):
                    results['low_quality'].append(post)
                    continue
                
                # Post accepted
                post['weighted_score'] = self.calculate_post_score(post)
                results['accepted'].append(post)
            
            # Log progress
            if (i + batch_size) % 1000 == 0:
                logger.info(f"Processed {i + batch_size} posts: "
                          f"{len(results['accepted'])} accepted, "
                          f"{len(results['blacklisted'])} blacklisted, "
                          f"{len(results['low_quality'])} low quality, "
                          f"{len(results['no_match'])} no match")
        
        # Sort accepted posts by score
        results['accepted'].sort(key=lambda p: p['weighted_score'], reverse=True)
        
        return results
    
    def get_processing_stats(self, results: Dict[str, List[Dict]]) -> Dict:
        """
        Get statistics from processing results.
        
        Args:
            results: Processing results dictionary
        
        Returns:
            Statistics dictionary
        """
        total = sum(len(posts) for posts in results.values())
        
        stats = {
            'total_processed': total,
            'accepted': len(results['accepted']),
            'blacklisted': len(results['blacklisted']),
            'low_quality': len(results['low_quality']),
            'no_match': len(results['no_match']),
            'acceptance_rate': (len(results['accepted']) / total * 100) if total > 0 else 0,
            'top_scores': [p['weighted_score'] for p in results['accepted'][:10]]
        }
        
        # Count blacklist reasons
        if results['blacklisted']:
            reasons = {}
            for post in results['blacklisted']:
                reason = post.get('blacklist_reason', 'Unknown')
                reasons[reason] = reasons.get(reason, 0) + 1
            stats['blacklist_reasons'] = reasons
        
        return stats