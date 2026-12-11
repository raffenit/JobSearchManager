import asyncio
import os
import re
import json
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
from datetime import datetime
from playwright.async_api import async_playwright
import nltk
from job_scrapers.reddit_scraper import PRAWRedditClient

try:
    import praw
    PRAW_AVAILABLE = True
except ImportError:
    PRAW_AVAILABLE = False

# Download required NLTK data
try:
    nltk.data.find('sentiment/vader_lexicon')
except LookupError:
    nltk.download('vader_lexicon')


@dataclass
class Review:
    """Data class for a company review"""
    platform: str
    title: str
    content: str
    rating: Optional[float] = None
    date: Optional[str] = None
    author: Optional[str] = None


@dataclass
class SentimentScore:
    """Data class for sentiment analysis results"""
    platform: str
    positive_score: float
    negative_score: float
    neutral_score: float
    compound_score: float  # -1 to 1: -1 is most negative, 1 is most positive
    sample_size: int
    positive_themes: list[str] = None  # Common positive points
    negative_themes: list[str] = None  # Common negative points


class GlassdoorClient:
    """Scrapes reviews from Glassdoor"""
    
    BASE_URL = "https://www.glassdoor.com"
    
    async def scrape_reviews(self, company_name: str, max_reviews: int = 10) -> list[Review]:
        """
        Scrape reviews from Glassdoor using Playwright
        Note: Glassdoor requires careful handling due to anti-scraping measures
        """
        reviews = []
        browser = None
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                )
                page = await context.new_page()
                page.set_default_timeout(15000)
                
                # Search for company
                search_url = f"{self.BASE_URL}/Search/companies"
                try:
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=15000)
                except:
                    print("Warning: Glassdoor search page timeout, attempting with basic content")
                    return reviews
                
                # Note: Full implementation would require handling login and dynamic content
                # This is a template that needs refinement based on current Glassdoor structure
                try:
                    await page.fill('input[placeholder*="search" i]', company_name, timeout=5000)
                    await asyncio.sleep(1)
                    
                    # Click first result
                    try:
                        await page.click("a >> text=/companies/", timeout=5000)
                    except:
                        pass
                    
                    await asyncio.sleep(2)
                except:
                    pass
                
                # Scroll to load reviews
                try:
                    for _ in range(2):
                        await page.evaluate("window.scrollBy(0, window.innerHeight)")
                        await asyncio.sleep(0.5)
                except:
                    pass
                
                # Extract reviews (simplified - actual selectors may vary)
                try:
                    review_elements = await page.query_selector_all("[data-test='review']")
                    
                    for element in review_elements[:max_reviews]:
                        try:
                            title = await element.query_selector("h2, [data-test='review-title']")
                            content = await element.query_selector("[data-test='review-body']")
                            rating_el = await element.query_selector("[data-test='rating']")
                            
                            if title and content:
                                title_text = await title.inner_text()
                                content_text = await content.inner_text()
                                rating = None
                                
                                if rating_el:
                                    rating_text = await rating_el.inner_text()
                                    try:
                                        rating = float(rating_text.split('/')[0])
                                    except:
                                        pass
                                
                                reviews.append(Review(
                                    platform="Glassdoor",
                                    title=title_text,
                                    content=content_text,
                                    rating=rating
                                ))
                        except Exception as e:
                            continue
                except:
                    pass
                
                if browser:
                    await browser.close()
        except Exception as e:
            print(f"Error scraping Glassdoor: {e}")
            if browser:
                try:
                    await browser.close()
                except:
                    pass
        
        return reviews


class BlindClient:
    """Scrapes reviews from Blind (company anonymity platform)"""
    
    BASE_URL = "https://www.teamblind.com"
    
    async def scrape_reviews(self, company_name: str, max_reviews: int = 10) -> list[Review]:
        """
        Scrape posts from Blind (team anonymity platform)
        """
        reviews = []
        browser = None
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                )
                page = await context.new_page()
                page.set_default_timeout(15000)
                
                # Search for company
                search_url = f"{self.BASE_URL}/search?q={company_name.replace(' ', '+')}"
                try:
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=15000)
                except:
                    print("Warning: Blind search timeout")
                    if browser:
                        await browser.close()
                    return reviews
                
                await asyncio.sleep(1)
                
                # Click on company tab if available
                try:
                    await page.click("button, a >> text=/companies/i", timeout=3000)
                    await asyncio.sleep(1)
                except:
                    pass
                
                # Scroll to load posts
                try:
                    for _ in range(2):
                        await page.evaluate("window.scrollBy(0, window.innerHeight)")
                        await asyncio.sleep(0.5)
                except:
                    pass
                
                # Extract posts
                try:
                    post_elements = await page.query_selector_all("[class*='post'], article")
                    
                    for element in post_elements[:max_reviews]:
                        try:
                            # Blind doesn't use formal ratings, just posts
                            post_text = await element.inner_text()
                            if len(post_text) > 20:
                                reviews.append(Review(
                                    platform="Blind",
                                    title="Anonymous Post",
                                    content=post_text[:500]  # Limit content length
                                ))
                        except:
                            continue
                except:
                    pass
                
                if browser:
                    await browser.close()
        except Exception as e:
            print(f"Error scraping Blind: {e}")
            if browser:
                try:
                    await browser.close()
                except:
                    pass
        
        return reviews


class RedditClient:
    """Scrapes posts and comments from Reddit using official PRAW API"""
    
    def __init__(self, client_id: str = None, client_secret: str = None, user_agent: str = None):
        """
        Initialize Reddit client with API credentials.
        Credentials are loaded in priority order:
          1. Direct parameters (client_id, client_secret, user_agent)
          2. Environment variables (REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT)
          3. config.json (reddit.client_id, reddit.client_secret, reddit.user_agent)
        """
        config = self._load_config_json()
        reddit_config = config.get('reddit', {})
        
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
            except Exception as e:
                print(f"Warning: Could not initialize PRAW: {e}")
                print("Reddit sentiment data will not be available")
    
    @staticmethod
    def _load_config_json():
        """Load config.json for credential fallback"""
        try:
            config_path = Path(__file__).parent.parent.parent / "res" / "config.json"
            if config_path.exists():
                with open(config_path, "r") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}
    
    async def scrape_reviews(self, company_name: str, max_reviews: int = 10) -> list[Review]:
        """
        Scrape company-related posts from Reddit using PRAW
        """
        reviews = []
        
        if not self.reddit:
            print("Reddit API not configured. To enable Reddit scraping:")
            print("  1. Go to https://www.reddit.com/prefs/apps")
            print("  2. Create an app (select 'script')")
            print("  3. Set environment variables:")
            print("     export REDDIT_CLIENT_ID='your_id'")
            print("     export REDDIT_CLIENT_SECRET='your_secret'")
            print("     export REDDIT_USER_AGENT='DevMistral/1.0'")
            return reviews
        
        try:
            # Subreddits commonly discussing companies and employment
            subreddits_to_search = [
                'cscareerquestions',
                'jobs',
                'careerguidance',
                'AskCulinarySchool',
                'HealthcareIT',
                'consulting'
            ]
            
            search_query = f"{company_name} (reviews OR experience OR company)"
            reviewed_posts = set()  # Track posts we've already added
            
            for subreddit_name in subreddits_to_search:
                if len(reviews) >= max_reviews:
                    break
                
                try:
                    subreddit = self.reddit.subreddit(subreddit_name)
                    
                    # Search within the subreddit
                    for submission in subreddit.search(search_query, time_filter='month', limit=10):
                        if len(reviews) >= max_reviews:
                            break
                        
                        if submission.id in reviewed_posts:
                            continue
                        
                        reviewed_posts.add(submission.id)
                        
                        # Skip stickied posts and very short content
                        if submission.stickied or len(submission.selftext) < 20:
                            continue
                        
                        # Check if company name is mentioned
                        content = f"{submission.title} {submission.selftext}"
                        if company_name.lower() in content.lower():
                            reviews.append(Review(
                                platform="Reddit",
                                title=submission.title[:150],
                                content=submission.selftext[:500],
                                rating=submission.score / 100 if submission.score > 0 else None,  # Normalize upvotes as rating
                                date=datetime.fromtimestamp(submission.created_utc).isoformat(),
                                author=str(submission.author) if submission.author else "[deleted]"
                            ))
                
                except Exception as e:
                    print(f"Error searching r/{subreddit_name}: {e}")
                    continue
            
            if reviews:
                print(f"✓ Retrieved {len(reviews)} Reddit posts about {company_name}")
            else:
                print(f"✓ No Reddit posts found about {company_name} in search")
        
        except Exception as e:
            print(f"Error scraping Reddit: {e}")
        
        return reviews


class SentimentAnalyzer:
    """Analyzes sentiment of text using VADER sentiment analysis"""
    
    def __init__(self):
        from nltk.sentiment.vader import SentimentIntensityAnalyzer
        self.sia = SentimentIntensityAnalyzer()
    
    def analyze(self, text: str) -> dict:
        """
        Analyze sentiment of text and return scores
        Returns dict with keys: 'neg', 'neu', 'pos', 'compound'
        compound: -1 (most negative) to 1 (most positive)
        """
        return self.sia.polarity_scores(text)
    
    def get_sentiment_label(self, compound_score: float) -> str:
        """Convert compound score to label"""
        if compound_score >= 0.05:
            return "POSITIVE"
        elif compound_score <= -0.05:
            return "NEGATIVE"
        else:
            return "NEUTRAL"
    
    def extract_themes(self, reviews: list[Review], top_n: int = 3) -> tuple[list[str], list[str]]:
        """
        Extract common positive and negative themes from reviews
        Returns tuple of (positive_themes, negative_themes)
        """
        positive_sentences = []
        negative_sentences = []
        
        for review in reviews:
            text = f"{review.title} {review.content}"
            # Split into sentences
            sentences = re.split(r'[.!?]+', text)
            
            for sentence in sentences:
                sentence = sentence.strip()
                if len(sentence) > 10:  # Filter out very short text
                    scores = self.analyze(sentence)
                    if scores['compound'] >= 0.5:  # Strong positive
                        positive_sentences.append(sentence[:100])  # Limit length
                    elif scores['compound'] <= -0.5:  # Strong negative
                        negative_sentences.append(sentence[:100])
        
        # Extract most common themes by finding similar/related sentences
        positive_themes = self._get_common_themes(positive_sentences, top_n)
        negative_themes = self._get_common_themes(negative_sentences, top_n)
        
        return positive_themes, negative_themes
    
    def _get_common_themes(self, sentences: list[str], top_n: int = 3) -> list[str]:
        """
        Extract top N common themes from sentences using keyword extraction
        """
        if not sentences:
            return []
        
        # Extract keywords from sentences
        keywords_dict = {}
        common_words = {'the', 'a', 'an', 'and', 'or', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
                       'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should', 'may',
                       'might', 'can', 'to', 'of', 'in', 'for', 'on', 'with', 'at', 'by', 'from', 'but'}
        
        for sentence in sentences:
            # Extract words
            words = re.findall(r'\b\w+\b', sentence.lower())
            for word in words:
                if word not in common_words and len(word) > 3:
                    keywords_dict[word] = keywords_dict.get(word, 0) + 1
        
        # Sort by frequency and return top themes
        sorted_keywords = sorted(keywords_dict.items(), key=lambda x: x[1], reverse=True)
        themes = [f"{word} ({count})" for word, count in sorted_keywords[:top_n]]
        
        return themes if themes else ["No clear themes"]
    
    def extract_common_phrases(self, reviews: list[Review], top_n: int = 3) -> tuple[list[str], list[str]]:
        """
        Extract actual common phrases (more readable than just keywords)
        """
        positive_phrases = []
        negative_phrases = []
        
        for review in reviews:
            text = f"{review.title} {review.content}"
            sentences = re.split(r'[.!?]+', text)
            
            for sentence in sentences:
                sentence = sentence.strip()
                if len(sentence) > 15:
                    scores = self.analyze(sentence)
                    if scores['compound'] >= 0.5:
                        positive_phrases.append(sentence)
                    elif scores['compound'] <= -0.5:
                        negative_phrases.append(sentence)
        
        # Deduplicate similar phrases and return most common
        positive_summary = list(set(positive_phrases))[:top_n]
        negative_summary = list(set(negative_phrases))[:top_n]
        
        return positive_summary, negative_summary


class CompanySentiment:
    """Main class for gathering and analyzing company sentiment"""
    
    def __init__(self, reddit_config=None):
        self.glassdoor = GlassdoorClient()
        self.blind = BlindClient()

        client_id = None
        client_secret = None
        user_agent = None
        if reddit_config and isinstance(reddit_config, dict):
            client_id = reddit_config.get("client_id")
            client_secret = reddit_config.get("client_secret")
            user_agent = reddit_config.get("user_agent")

        self.reddit = PRAWRedditClient(client_id=client_id, client_secret=client_secret, user_agent=user_agent)
        self.sentiment_analyzer = SentimentAnalyzer()
    
    async def get_company_sentiment(self, company_name: str, max_reviews_per_platform: int = 10) -> dict:
        """
        Get sentiment score for a company across all platforms
        
        Args:
            company_name: Name of the company to analyze
            max_reviews_per_platform: Maximum reviews to scrape from each platform
        
        Returns:
            dict with overall sentiment score and platform-specific breakdowns
        """
        print(f"Gathering sentiment data for {company_name}...")
        
        # Scrape reviews from all platforms in parallel
        glassdoor_reviews, blind_reviews, reddit_reviews = await asyncio.gather(
            self.glassdoor.scrape_reviews(company_name, max_reviews_per_platform),
            self.blind.scrape_reviews(company_name, max_reviews_per_platform),
            self.reddit.scrape_reviews(company_name, max_reviews_per_platform),
            return_exceptions=True
        )
        
        # Handle exceptions
        glassdoor_reviews = glassdoor_reviews if isinstance(glassdoor_reviews, list) else []
        blind_reviews = blind_reviews if isinstance(blind_reviews, list) else []
        reddit_reviews = reddit_reviews if isinstance(reddit_reviews, list) else []
        
        # Analyze sentiment for each platform
        glassdoor_sentiment = self._analyze_platform_sentiment(glassdoor_reviews, "Glassdoor")
        blind_sentiment = self._analyze_platform_sentiment(blind_reviews, "Blind")
        reddit_sentiment = self._analyze_platform_sentiment(reddit_reviews, "Reddit")
        
        # Calculate overall sentiment
        all_scores = []
        if glassdoor_sentiment:
            all_scores.append(glassdoor_sentiment.compound_score)
        if blind_sentiment:
            all_scores.append(blind_sentiment.compound_score)
        if reddit_sentiment:
            all_scores.append(reddit_sentiment.compound_score)
        
        overall_score = sum(all_scores) / len(all_scores) if all_scores else 0
        
        return {
            "company": company_name,
            "timestamp": datetime.now().isoformat(),
            "overall_sentiment": {
                "compound_score": overall_score,
                "label": self.sentiment_analyzer.get_sentiment_label(overall_score),
                "total_reviews": len(glassdoor_reviews) + len(blind_reviews) + len(reddit_reviews)
            },
            "platforms": {
                "glassdoor": glassdoor_sentiment,
                "blind": blind_sentiment,
                "reddit": reddit_sentiment
            },
            "raw_reviews": {
                "glassdoor": glassdoor_reviews,
                "blind": blind_reviews,
                "reddit": reddit_reviews
            }
        }
    
    def _analyze_platform_sentiment(self, reviews: list[Review], platform: str) -> Optional[SentimentScore]:
        """Analyze aggregated sentiment for a platform"""
        if not reviews:
            return None
        
        positive_sum = 0
        negative_sum = 0
        neutral_sum = 0
        compound_sum = 0
        
        for review in reviews:
            # Combine title and content for analysis
            text = f"{review.title} {review.content}"
            scores = self.sentiment_analyzer.analyze(text)
            
            positive_sum += scores['pos']
            negative_sum += scores['neg']
            neutral_sum += scores['neu']
            compound_sum += scores['compound']
        
        count = len(reviews)
        
        # Extract common themes
        positive_themes, negative_themes = self.sentiment_analyzer.extract_common_phrases(reviews, top_n=3)
        
        return SentimentScore(
            platform=platform,
            positive_score=positive_sum / count,
            negative_score=negative_sum / count,
            neutral_score=neutral_sum / count,
            compound_score=compound_sum / count,
            sample_size=count,
            positive_themes=positive_themes,
            negative_themes=negative_themes
        )
    
    def print_sentiment_report(self, sentiment_data: dict) -> str:
        """Generate a formatted report of sentiment analysis"""
        report = []
        company = sentiment_data['company']
        
        # Create prominent header with company name
        report.append(f"\n{'='*70}")
        report.append(f"{'SENTIMENT ANALYSIS REPORT':^70}")
        report.append(f"{'='*70}")
        report.append(f"{company:^70}")
        report.append(f"{'='*70}")
        report.append(f"Timestamp: {sentiment_data['timestamp']}")
        report.append(f"\nOVERALL SENTIMENT FOR {company.upper()}:")
        report.append(f"  Label: {sentiment_data['overall_sentiment']['label']}")
        report.append(f"  Score: {sentiment_data['overall_sentiment']['compound_score']:.2f}")
        report.append(f"  Total Reviews: {sentiment_data['overall_sentiment']['total_reviews']}")
        
        report.append(f"\n{'PLATFORM BREAKDOWN':-^60}")
        
        for platform, sentiment in sentiment_data['platforms'].items():
            if sentiment:
                report.append(f"\n{platform.upper()}:")
                report.append(f"  Positive: {sentiment.positive_score:.2f}")
                report.append(f"  Negative: {sentiment.negative_score:.2f}")
                report.append(f"  Neutral: {sentiment.neutral_score:.2f}")
                report.append(f"  Compound: {sentiment.compound_score:.2f}")
                report.append(f"  Sample Size: {sentiment.sample_size}")
                
                # Add common themes
                if sentiment.positive_themes:
                    report.append(f"\n  💚 POSITIVE POINTS:")
                    for theme in sentiment.positive_themes:
                        report.append(f"     • {theme}")
                
                if sentiment.negative_themes:
                    report.append(f"\n  ❌ NEGATIVE POINTS:")
                    for theme in sentiment.negative_themes:
                        report.append(f"     • {theme}")
            else:
                report.append(f"\n{platform.upper()}: No data available")
        
        report.append(f"\n{'='*70}\n")
        
        return "\n".join(report)


# Example usage
if __name__ == "__main__":
    async def main():
        sentiment = CompanySentiment()
        results = await sentiment.get_company_sentiment("Google", max_reviews_per_platform=5)
        print(sentiment.print_sentiment_report(results))
    
    asyncio.run(main())
