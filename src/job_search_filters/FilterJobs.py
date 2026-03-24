"""
Module: Filter utilities for job listings.

Implements four distinct filters:

1. **Time filter** – keeps only listings posted in the last 24 hours.
2. **Scam filter** – excludes listings whose descriptions contain common scam keywords such as "work from home", "no experience needed", or "earn $".
3. **Reddit sentiment filter** – analyzes company reputation from Reddit discussions, considering both overall sentiment and job title relevance.
4. **Applicants filter** – drops listings that have more than 100 applicants.

The :func:`apply_filters` orchestrator applies all four filters sequentially and returns a list of listings that pass every check.
"""
from datetime import datetime, timedelta
import re

# ────────────────────────────────────────────────────────────────
# 1. Time filter – only keep listings posted in the last 24 h
def filter_recent(listing):
    # `listing['posted_at']` should be a datetime object or ISO string
    posted = listing.get("posted_at")
    if isinstance(posted, str):
        posted = datetime.fromisoformat(posted)
    return posted >= datetime.utcnow() - timedelta(days=1)

# ────────────────────────────────────────────────────────────────
# 2. Scam filter – drop obvious scams (keywords, missing company name etc.)
def filter_scam(listing):
    scam_keywords = ["work from home", "no experience needed", "earn $"]
    description = listing.get("description", "").lower()
    return not any(k in description for k in scam_keywords)

# ────────────────────────────────────────────────────────────────
# 3. Reddit sentiment filter – analyze company reputation from Reddit discussions
def filter_reddit_sentiment(listing, threshold=0.0, reddit_config=None):
    """
    Filter based on Reddit sentiment analysis of company mentions.
    Returns tuple: (passed_filter: bool, sentiment_data: dict)
    sentiment_data contains: company, sentiment_score, relevant_posts, total_posts, job_title_match
    """
    try:
        from job_scrapers.reddit_scraper import PRAWRedditClient
        from company_sentiment.CompanySentiment import SentimentAnalyzer
    except ImportError:
        # If sentiment analysis modules not available, pass all jobs
        print("Warning: Reddit sentiment analysis modules not available, skipping filter")
        return True, {
            "company": listing.get("company", "Unknown"),
            "sentiment_score": 0.0,
            "relevant_posts": 0,
            "total_posts": 0,
            "job_title_match": False,
            "error": "sentiment_analysis_unavailable"
        }

    company_name = listing.get("company", "").strip()
    job_title = listing.get("title", "").strip()

    if not company_name or company_name == "Unknown Company":
        return True, {
            "company": company_name or "Unknown",
            "sentiment_score": 0.0,
            "relevant_posts": 0,
            "total_posts": 0,
            "job_title_match": False,
            "error": "unknown_company"
        }

    try:
        sentiment_analyzer = SentimentAnalyzer()

        client_id = None
        client_secret = None
        user_agent = None
        if reddit_config and isinstance(reddit_config, dict):
            client_id = reddit_config.get("client_id")
            client_secret = reddit_config.get("client_secret")
            user_agent = reddit_config.get("user_agent")

        reddit_client = PRAWRedditClient(client_id=client_id, client_secret=client_secret, user_agent=user_agent)

        if not reddit_client.reddit:
            fallback_text = f"{job_title} {listing.get('description', '')}".strip()
            compound_score = 0.0
            if fallback_text:
                compound_score = sentiment_analyzer.analyze(fallback_text)["compound"]

            print(f"[Reddit] Reddit API not configured; using fallback text sentiment ({compound_score:.3f}) for {company_name}")
            return True, {
                "company": company_name,
                "sentiment_score": round(compound_score, 3),
                "relevant_posts": 0,
                "total_posts": 0,
                "job_title_match": False,
                "avg_sentiment": round(compound_score, 3),
                "relevance_bonus": 0.0,
                "error": "reddit_api_not_configured"
            }

        reddit_reviews = reddit_client._scrape_sync(company_name, max_reviews=20)

        if not reddit_reviews:
            fallback_text = f"{job_title} {listing.get('description', '')}".strip()
            compound_score = 0.0
            if fallback_text:
                compound_score = sentiment_analyzer.analyze(fallback_text)["compound"]

            print(f"[Reddit] No Reddit posts for {company_name}; using fallback text sentiment ({compound_score:.3f})")
            return True, {
                "company": company_name,
                "sentiment_score": round(compound_score, 3),
                "relevant_posts": 0,
                "total_posts": 0,
                "job_title_match": False,
                "avg_sentiment": round(compound_score, 3),
                "relevance_bonus": 0.0,
                "error": "no_reddit_data"
            }

        # Analyze sentiment of all Reddit posts
        total_compound = 0.0
        relevant_posts = 0

        for review in reddit_reviews:
            text = f"{review.title} {review.content}"
            scores = sentiment_analyzer.analyze(text)
            total_compound += scores['compound']

            # Check if job title is relevant to the discussion
            job_keywords = set(job_title.lower().split())
            text_keywords = set(text.lower().split())
            overlap = len(job_keywords.intersection(text_keywords))

            # Boost relevance if job title keywords appear in discussion
            if overlap > 0:
                relevant_posts += 1

        avg_sentiment = total_compound / len(reddit_reviews) if reddit_reviews else 0.0

        # Adjust score based on job title relevance
        relevance_bonus = min(0.2, relevant_posts * 0.05)  # Max 0.2 bonus
        final_score = avg_sentiment + relevance_bonus

        # Debug output
        print(f"[Reddit] {company_name}: {len(reddit_reviews)} posts, "
              f"avg sentiment: {avg_sentiment:.2f}, "
              f"relevant posts: {relevant_posts}, "
              f"final score: {final_score:.2f}")

        sentiment_data = {
            "company": company_name,
            "sentiment_score": round(final_score, 3),
            "relevant_posts": relevant_posts,
            "total_posts": len(reddit_reviews),
            "job_title_match": relevant_posts > 0,
            "avg_sentiment": round(avg_sentiment, 3),
            "relevance_bonus": round(relevance_bonus, 3),
            "error": None
        }

        return final_score >= threshold, sentiment_data

    except Exception as e:
        print(f"Warning: Error in Reddit sentiment analysis for {company_name}: {e}")
        return True, {
            "company": company_name,
            "sentiment_score": 0.0,
            "relevant_posts": 0,
            "total_posts": 0,
            "job_title_match": False,
            "error": str(e)
        }

# ────────────────────────────────────────────────────────────────
# 4. Applicants filter – drop listings with >100 applicants
def filter_applicants(listing):
    return listing.get("applicant_count", 0) <= 100

# ────────────────────────────────────────────────────────────────
# 5. Orchestrator – run all filters in sequence
def apply_filters(listings, threshold=0.0, reddit_config=None):
    """Return a tuple of (filtered_listings, sentiment_data_list).
    
    filtered_listings: list of jobs that pass all filters
    sentiment_data_list: list of dicts with sentiment analysis for each company
    """
    filtered = []
    sentiment_data_list = []
    
    for listing in listings:
        # Apply individual filters
        if not filter_recent(listing):
            continue
        if not filter_scam(listing):
            continue
        if not filter_applicants(listing):
            continue
            
        # Reddit sentiment filter returns (passed, sentiment_data)
        sentiment_passed, sentiment_data = filter_reddit_sentiment(listing, threshold, reddit_config)
        sentiment_data_list.append(sentiment_data)
        
        if sentiment_passed:
            filtered.append(listing)
    
    return filtered, sentiment_data_list