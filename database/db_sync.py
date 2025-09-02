#!/usr/bin/env python3

import os
import sys
import gzip
import csv
import json
import logging
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Set, Optional
from pathlib import Path
import time

try:
    from .redis_manager import RedisManager
except ImportError:
    from redis_manager import RedisManager

logger = logging.getLogger(__name__)

class E621DatabaseSync:
    def __init__(self, config_path: str = None):
        self.base_url = 'https://e621.net/db_export'
        
        # Get the project root directory (parent of database folder)
        project_root = Path(__file__).parent.parent
        
        # Set paths relative to project root
        if config_path is None:
            config_path = project_root / 'config.json'
        
        self.export_dir = project_root / 'e621_exports'
        self.export_dir.mkdir(exist_ok=True)
        
        # Load configuration
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.redis_manager = RedisManager()
        self.headers = {
            'User-Agent': 'NSFWBot/2.0 Database Sync (by gritzpup)'
        }
        
        # Track processing progress
        self.processed_count = 0
        self.filtered_count = 0
        self.blacklisted_count = 0
    
    def download_export(self, date: str, export_type: str = 'posts') -> Optional[str]:
        """
        Download a specific database export file.
        
        Args:
            date: Date in YYYY-MM-DD format
            export_type: Type of export (posts, tags, etc.)
        
        Returns:
            Path to downloaded file or None if failed
        """
        filename = f'{export_type}-{date}.csv.gz'
        url = f'{self.base_url}/{filename}'
        local_path = self.export_dir / filename
        
        # Skip if already downloaded
        if local_path.exists():
            logger.info(f"File already exists: {filename}")
            return str(local_path)
        
        try:
            logger.info(f"Downloading {filename}...")
            response = requests.get(url, headers=self.headers, stream=True)
            response.raise_for_status()
            
            # Download in chunks
            total_size = int(response.headers.get('content-length', 0))
            downloaded = 0
            
            with open(local_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        
                        # Progress indicator
                        if total_size > 0:
                            progress = (downloaded / total_size) * 100
                            if downloaded % (1024 * 1024 * 10) == 0:  # Log every 10MB
                                logger.info(f"Download progress: {progress:.1f}%")
            
            logger.info(f"Downloaded {filename} successfully")
            return str(local_path)
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to download {filename}: {e}")
            if local_path.exists():
                local_path.unlink()
            return None
    
    def parse_csv_file(self, filepath: str, limit: Optional[int] = None) -> List[Dict]:
        """
        Parse a gzipped CSV file and return list of dictionaries.
        
        Args:
            filepath: Path to the gzipped CSV file
            limit: Maximum number of rows to process
        
        Returns:
            List of parsed rows as dictionaries
        """
        rows = []
        
        try:
            # Increase CSV field size limit for large fields in e621 data
            csv.field_size_limit(sys.maxsize if sys.platform != 'win32' else 2147483647)
            
            with gzip.open(filepath, 'rt', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for i, row in enumerate(reader):
                    if limit and i >= limit:
                        break
                    
                    rows.append(row)
                    
                    # Progress logging
                    if (i + 1) % 10000 == 0:
                        logger.info(f"Parsed {i + 1} rows from {os.path.basename(filepath)}")
            
            logger.info(f"Finished parsing {len(rows)} rows from {os.path.basename(filepath)}")
            return rows
            
        except Exception as e:
            logger.error(f"Error parsing CSV file {filepath}: {e}")
            return []
    
    def matches_search_tags(self, post_tags: str) -> bool:
        """
        Check if post tags match any of our search combinations.
        More lenient matching to ensure we get posts.
        
        Args:
            post_tags: Space-separated string of tags
        
        Returns:
            True if matches any search combination
        """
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
        # This ensures we get SOME content even if tags are too specific
        fallback_tags = {'male', 'furry', 'anthro', 'male/male', 'gay', 'nsfw'}
        if post_tag_set.intersection(fallback_tags):
            # Post has at least one common tag, accept it if score is decent
            return True
        
        return False
    
    def is_blacklisted(self, post: Dict) -> bool:
        """
        Check if a post contains blacklisted content.
        
        Args:
            post: Post dictionary with tags and metadata
        
        Returns:
            True if post should be blacklisted
        """
        # Check MD5 hash blacklist
        if self.redis_manager.is_blacklisted(post.get('md5', '')):
            return True
        
        # Check tag blacklist
        post_tags = set(post.get('tag_string', '').lower().split())
        blacklist_tags = set(tag.lower() for tag in self.config['blacklist']['tags'])
        
        if post_tags.intersection(blacklist_tags):
            return True
        
        # Check artist blacklist
        artist_tags = post.get('tag_string_artist', '').lower().split()
        blacklist_artists = set(artist.lower() for artist in self.config['blacklist']['artists'])
        
        if any(artist in blacklist_artists for artist in artist_tags):
            return True
        
        # Check score threshold (handle both old int format and new dict format)
        try:
            score_data = post.get('score', 0)
            if isinstance(score_data, dict):
                score = int(score_data.get('total', 0))
            else:
                score = int(score_data)
            
            min_score = self.config['blacklist'].get('min_score', -100)
            if score < min_score:
                return True
        except (ValueError, TypeError):
            pass
        
        # Check rating
        rating = post.get('rating', '')
        excluded_ratings = self.config['blacklist'].get('excluded_ratings', [])
        if rating in excluded_ratings:
            return True
        
        return False
    
    def convert_post_format(self, csv_post: Dict) -> Dict:
        """
        Convert CSV post format to our internal format.
        
        Args:
            csv_post: Post data from CSV
        
        Returns:
            Formatted post dictionary
        """
        try:
            # Parse tags into categories
            tags = {
                'general': csv_post.get('tag_string_general', '').split(),
                'artist': csv_post.get('tag_string_artist', '').split(),
                'character': csv_post.get('tag_string_character', '').split(),
                'copyright': csv_post.get('tag_string_copyright', '').split(),
                'species': csv_post.get('tag_string_species', '').split(),
                'meta': csv_post.get('tag_string_meta', '').split()
            }
            
            # Build file URLs
            file_ext = csv_post.get('file_ext', '')
            md5 = csv_post.get('md5', '')
            
            if md5 and file_ext:
                file_url = f"https://static1.e621.net/data/{md5[:2]}/{md5[2:4]}/{md5}.{file_ext}"
                preview_url = f"https://static1.e621.net/data/preview/{md5[:2]}/{md5[2:4]}/{md5}.jpg"
            else:
                file_url = ''
                preview_url = ''
            
            return {
                'id': csv_post.get('id', ''),
                'md5': md5,
                'file_url': file_url,  # Add at top level for bot compatibility
                'preview_url': preview_url,  # Add at top level for bot compatibility
                'tags': tags,
                'tag_string': csv_post.get('tag_string', ''),  # Add for easier tag matching
                'score': {
                    'total': int(csv_post.get('score', 0)),
                    'up': int(csv_post.get('up_score', 0)),
                    'down': int(csv_post.get('down_score', 0))
                },
                'fav_count': int(csv_post.get('fav_count', 0)),
                'rating': csv_post.get('rating', ''),
                'file': {
                    'url': file_url,
                    'ext': file_ext,
                    'size': int(csv_post.get('file_size', 0)),
                    'width': int(csv_post.get('image_width', 0)),
                    'height': int(csv_post.get('image_height', 0))
                },
                'preview': {
                    'url': preview_url
                },
                'file_ext': file_ext,  # Add for filtering
                'created_at': csv_post.get('created_at', ''),
                'updated_at': csv_post.get('updated_at', '')
            }
        except Exception as e:
            logger.error(f"Error converting post format: {e}")
            return {}
    
    def process_posts_file(self, filepath: str, batch_size: int = 1000):
        """
        Process a posts CSV file and store matching posts in Redis.
        
        Args:
            filepath: Path to the CSV file
            batch_size: Number of posts to process in each batch
        """
        logger.info(f"Processing posts file: {filepath}")
        
        self.processed_count = 0
        self.filtered_count = 0
        self.blacklisted_count = 0
        
        batch = []
        
        try:
            # Increase CSV field size limit for large fields in e621 data
            csv.field_size_limit(sys.maxsize if sys.platform != 'win32' else 2147483647)
            
            with gzip.open(filepath, 'rt', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    self.processed_count += 1
                    
                    # Check if matches our search tags
                    if not self.matches_search_tags(row.get('tag_string', '')):
                        self.filtered_count += 1
                        continue
                    
                    # Check blacklist
                    if self.is_blacklisted(row):
                        self.blacklisted_count += 1
                        continue
                    
                    # Convert format and add to batch
                    post = self.convert_post_format(row)
                    if post and post.get('md5'):
                        batch.append(post)
                    
                    # Process batch when full
                    if len(batch) >= batch_size:
                        stored = self.redis_manager.bulk_store_posts(batch)
                        logger.info(f"Stored {stored} posts. Total processed: {self.processed_count}")
                        batch = []
                    
                    # Progress update
                    if self.processed_count % 10000 == 0:
                        logger.info(f"Progress: {self.processed_count} processed, "
                                  f"{self.filtered_count} filtered, "
                                  f"{self.blacklisted_count} blacklisted")
                
                # Process remaining batch
                if batch:
                    stored = self.redis_manager.bulk_store_posts(batch)
                    logger.info(f"Stored final {stored} posts")
        
        except Exception as e:
            logger.error(f"Error processing posts file: {e}")
        finally:
            # Delete the CSV file after processing to save disk space
            try:
                if os.path.exists(filepath):
                    file_size = os.path.getsize(filepath) / 1024 / 1024  # MB
                    os.remove(filepath)
                    logger.info(f"Deleted processed file: {filepath} ({file_size:.1f}MB freed)")
            except Exception as e:
                logger.warning(f"Could not delete file {filepath}: {e}")
        
        logger.info(f"Finished processing. Total: {self.processed_count}, "
                   f"Filtered: {self.filtered_count}, "
                   f"Blacklisted: {self.blacklisted_count}")
    
    def sync_historical_data(self, years: int = 5):
        """
        Download and process historical data going back specified years.
        
        Args:
            years: Number of years of historical data to sync
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=years * 365)
        
        logger.info(f"Starting historical sync from {start_date.date()} to {end_date.date()}")
        
        current_date = end_date
        
        while current_date >= start_date:
            date_str = current_date.strftime('%Y-%m-%d')
            
            # Download posts export for this date
            filepath = self.download_export(date_str, 'posts')
            
            if filepath:
                # Process the file
                self.process_posts_file(filepath)
                
                # Update last sync timestamp
                self.redis_manager.redis_client.set('sync:last_update', datetime.now().isoformat())
                
                # Small delay to be respectful to the server
                time.sleep(1)
            
            # Move to previous day
            current_date -= timedelta(days=1)
            
            # Stop if we have enough data (optional limit)
            total_posts = self.redis_manager.redis_client.scard('posts:all')
            if total_posts > 1000000:  # Limit to 1M posts
                logger.info(f"Reached post limit ({total_posts} posts). Stopping sync.")
                break
        
        logger.info("Historical sync completed")
    
    def sync_daily(self):
        """
        Perform daily sync of the latest database export.
        """
        today = datetime.now().strftime('%Y-%m-%d')
        yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        
        # Try today first, then yesterday (exports might not be ready yet)
        for date_str in [today, yesterday]:
            filepath = self.download_export(date_str, 'posts')
            
            if filepath:
                self.process_posts_file(filepath)
                self.redis_manager.redis_client.set('sync:last_update', datetime.now().isoformat())
                
                # Prune old statistics
                self.redis_manager.prune_old_data(30)
                
                logger.info(f"Daily sync completed for {date_str}")
                return
        
        logger.warning("Could not complete daily sync - no recent exports available")
    
    def get_sync_status(self) -> Dict:
        """
        Get current sync status and statistics.
        
        Returns:
            Dictionary with sync status information
        """
        return {
            'last_sync': self.redis_manager.redis_client.get('sync:last_update') or 'Never',
            'total_posts': self.redis_manager.redis_client.scard('posts:all'),
            'blacklisted_posts': self.redis_manager.redis_client.scard('blacklist:hashes'),
            'export_files': len(list(self.export_dir.glob('*.csv.gz'))),
            'database_health': self.redis_manager.health_check()
        }

if __name__ == '__main__':
    # Set up logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Example usage
    sync = E621DatabaseSync()
    
    # Perform daily sync
    sync.sync_daily()
    
    # Get status
    status = sync.get_sync_status()
    print(json.dumps(status, indent=2))