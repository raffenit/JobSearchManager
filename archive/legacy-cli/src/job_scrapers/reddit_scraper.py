"""
Reddit scraper using official PRAW API
This module provides async-compatible Reddit sentiment gathering
"""

import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import List

try:
    import praw
    PRAW_AVAILABLE = True
except ImportError:
    PRAW_AVAILABLE = False

def _load_config():
    """Load config.json if it exists, for credential fallback"""
    try:
        config_path = Path(__file__).parent.parent.parent / "res" / "config.json"
        if config_path.exists():
            with open(config_path, "r") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


class RedditReview:
    """Simple data class for Reddit reviews"""
    def __init__(self, platform: str, title: str, content: str, 
                 rating=None, date=None, author=None):
        self.platform = platform
        self.title = title
        self.content = content
        self.rating = rating
        self.date = date
        self.author = author


class PRAWRedditClient:
    """Async-compatible Reddit client using PRAW (official Reddit API)"""
    
    def __init__(self, client_id: str = None, client_secret: str = None, 
                 user_agent: str = None):
        """Initialize with Reddit API credentials from params, environment, or config.json"""
        config = _load_config()
        reddit_config = config.get('reddit', {})
        
        # Try params first, then env, then config.json
        self.client_id = client_id or os.getenv('REDDIT_CLIENT_ID') or reddit_config.get('client_id')
        self.client_secret = client_secret or os.getenv('REDDIT_CLIENT_SECRET') or reddit_config.get('client_secret')
        self.user_agent = user_agent or os.getenv('REDDIT_USER_AGENT', reddit_config.get('user_agent', 'DevMistral/1.0'))
        self.reddit = None
        
        if PRAW_AVAILABLE and self.client_id and self.client_secret:
            try:
                self.reddit = praw.Reddit(
                    client_id=self.client_id,
                    client_secret=self.client_secret,
                    user_agent=self.user_agent
                )
                print(f"✓ Reddit API initialized successfully")
            except Exception as e:
                print(f"Warning: Could not initialize PRAW: {e}")
    
    def _scrape_sync(self, company_name: str, max_reviews: int) -> List[RedditReview]:
        """Synchronous scraping using PRAW"""
        reviews = []
        
        if not self.reddit:
            return reviews
        
        try:
            subreddits = [
                'cscareerquestions', 'jobs', 'careerguidance',
                'HealthcareIT', 'consulting', 'AskCulinarySchool'
            ]
            
            search_query = f"{company_name} reviews OR work"
            reviewed_posts = set()
            
            for sub_name in subreddits:
                if len(reviews) >= max_reviews:
                    break
                
                try:
                    sub = self.reddit.subreddit(sub_name)
                    
                    for post in sub.search(search_query, time_filter='year', limit=20):
                        if len(reviews) >= max_reviews:
                            break
 
                        if post.id in reviewed_posts or post.stickied:
                            continue
                        
                        if len(post.selftext) < 20:
                            continue
                        
                        full_text = f"{post.title} {post.selftext}".lower()
                        if company_name.lower() in full_text:
                            reviews.append(RedditReview(
                                platform="Reddit",
                                title=post.title[:150],
                                content=post.selftext[:500],
                                date=datetime.fromtimestamp(post.created_utc).isoformat(),
                                author=str(post.author) if post.author else "[deleted]"
                            ))
                            reviewed_posts.add(post.id)
                
                except Exception:
                    continue
        
        except Exception as e:
            print(f"Error scraping Reddit: {e}")
        
        return reviews
    
    async def scrape_reviews_async(self, company_name: str, 
                                   max_reviews: int = 10) -> List[RedditReview]:
        """Async wrapper for scraping"""
        if not self.reddit:
            print("ℹ️  Reddit API credentials not configured.")
            print("To enable Reddit scraping, set environment variables:")
            print("  REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT")
            print("Get credentials from https://www.reddit.com/prefs/apps")
            return []
        
        try:
            reviews = await asyncio.to_thread(
                self._scrape_sync, company_name, max_reviews
            )
            if reviews:
                print(f"✓ Found {len(reviews)} Reddit posts about {company_name}")
            return reviews
        except Exception as e:
            print(f"Error with Reddit scraping: {e}")
            return []
