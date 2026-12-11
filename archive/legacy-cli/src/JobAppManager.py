"""
Module: Job Scraper Core

This script orchestrates the job‑listing workflow:
- Scrapes listings from configured job boards.
- Filters recent postings (≤24 h) and writes metadata to CSV.
- Excludes likely scams, low Reddit sentiment scores, and high‑applicant posts.
- Determines top 10 matches against your resume via CompareJobResume.py.
- Generates personalized cover letters for the filtered jobs using data from LinkedIn, Linktree, and the local resume file.
"""

import hashlib
import datetime
import asyncio
import os
import json
import csv
from pathlib import Path
import pdfminer
import sys
sys.path.insert(0, os.path.dirname(__file__))
from job_scrapers.JobBoardClients import get_job_board_client
from job_search_filters.FilterJobs import apply_filters
from resume_matching.CompareJobResume import compare_job_resume
from resume_matching.CoverLetterBuilder import CoverLetterBuilder

# ----------------- Configuration paths -----------------------------------
CONFIG_PATH = "res/config.json"
CACHE_DIR   = ".jobboard_scraper_cache"
CSV_DIR = ".jobboard_scraper_output"

# ----------------- Helper functions --------------------------------------
def read_config() -> dict:
    """Read configuration JSON and return a dictionary."""
    with open(CONFIG_PATH, "r") as f:
        return json.load(f)

def read_cache(board_name: str) -> set[str]:
    """Return the set of seen job IDs for a board."""
    cache_file = Path(CACHE_DIR) / f"{board_name}.json"
    if not cache_file.exists():
        return set()
    with open(cache_file, "r", encoding="utf8") as f:
        return set(json.load(f))

def write_cache(board_name: str, ids: set[str]) -> None:
    """Persist the updated list of seen job IDs."""
    cache_file = Path(CACHE_DIR) / f"{board_name}.json"
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(cache_file, "w", encoding="utf8") as f:
        json.dump(list(ids), f)

# ----------------- Bookmark handling -------------------------------------
def load_brave_bookmarks() -> dict:
    """Load Brave bookmarks JSON."""
    path = Path.home() / ".config/brave.com/Brave Browser/Bookmarks"
    try:
        with open(path, "r", encoding="utf8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"roots": {"bookmark_bar": {"children": []}}}

def save_brave_bookmarks(bookmarks: dict) -> None:
    """Overwrite the Brave bookmarks file."""
    path = Path.home() / ".config/brave.com/Brave Browser/Bookmarks"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8") as f:
        json.dump(bookmarks, f, indent=2)

def add_to_brave_folder(url: str, title: str) -> None:
    """Add a single URL to the Brave bookmark folder named 'JobBoardScraper'."""
    bookmarks = load_brave_bookmarks()

    folder_name = "JobBoardScraper"
    nodes = bookmarks.get("roots", {}).get("bookmark_bar", {}).get("children", [])
    folder_node = next((n for n in nodes if n.get("name") == folder_name), None)

    if not folder_node:
        folder_node = {
            "date_added": str(int(datetime.datetime.now().timestamp())),
            "id": str(hashlib.sha256(folder_name.encode()).hexdigest()),
            "type": "folder",
            "name": folder_name,
            "children": []
        }
        nodes.append(folder_node)

    bookmark_entry = {
        "date_added": str(int(datetime.datetime.now().timestamp())),
        "id": str(hashlib.sha256(url.encode()).hexdigest()),
        "type": "url",
        "name": title,
        "url": url
    }
    folder_node.setdefault("children", []).append(bookmark_entry)

    save_brave_bookmarks(bookmarks)
    print(f"[Brave] Added {title} to '{folder_name}'")

# ----------------- CSV output -------------------------------------
def write_jobs_to_csv(board_name: str, jobs: list[dict], config: dict) -> None:
    """Write a list of job dicts to a CSV file."""
    csv_dir = config["output_paths"].get("csv_dir", ".jobboard_scraper_output")
    os.makedirs(csv_dir, exist_ok=True)
    csv_path = Path(csv_dir) / f"{board_name}.csv"
    fieldnames = ["id", "title", "company", "url", "scraped_at", "applicant_count", "unique_id"]
    with open(csv_path, "w", newline='', encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for job in jobs:
            row = job.copy()
            row["scraped_at"] = datetime.datetime.utcnow().isoformat()
            # Parse unique_id from id and modify id to company - title
            id_parts = row["id"].split('-')
            if id_parts and id_parts[-1].isdigit():
                row["unique_id"] = id_parts[-1]
                row["id"] = f"{row['company']} - {row['title']}"
            else:
                row["unique_id"] = ""
            writer.writerow(row)
    print(f"[CSV] Wrote {len(jobs)} jobs for '{board_name}' to {csv_path}")

def save_sentiment_data(sentiment_data_list: list[dict], config: dict) -> None:
    """Write sentiment analysis data to a CSV file."""
    csv_dir = config["output_paths"].get("csv_dir", ".jobboard_scraper_output")
    os.makedirs(csv_dir, exist_ok=True)
    csv_path = Path(csv_dir) / "company_sentiment.csv"
    fieldnames = ["company", "sentiment_score", "avg_sentiment", "relevance_bonus", "relevant_posts", "total_posts", "job_title_match", "error", "analyzed_at"]
    with open(csv_path, "w", newline='', encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        for sentiment_data in sentiment_data_list:
            row = sentiment_data.copy()
            row["analyzed_at"] = datetime.datetime.utcnow().isoformat()
            writer.writerow(row)
    print(f"[CSV] Wrote {len(sentiment_data_list)} sentiment records to {csv_path}")

def read_resume_text(resume_path: str) -> str:
    """Extract text from resume PDF file."""
    try:
        return pdfminer.high_level.extract_text(Path(resume_path))
    except Exception as e:
        print(f"Warning: Could not read resume PDF: {e}")
        return ""

def rank_jobs_by_resume_match(jobs: list[dict], resume_text: str, top_n: int = 10) -> list[dict]:
    """Rank jobs by similarity to resume and return top N matches."""
    if not resume_text:
        print("Warning: No resume text available for ranking, returning all jobs")
        return jobs[:top_n]
    
    # Calculate similarity scores for each job
    job_scores = []
    for job in jobs:
        # Use job description if available, otherwise use title + company
        job_text = job.get("description", f"{job.get('title', '')} {job.get('company', '')}")
        score = compare_job_resume(job_text, resume_text)
        job_scores.append((job, score))
    
    # Sort by score descending
    job_scores.sort(key=lambda x: x[1], reverse=True)
    
    # Return top N jobs with their scores
    top_jobs = []
    for job, score in job_scores[:top_n]:
        job_copy = job.copy()
        job_copy["resume_match_score"] = score
        top_jobs.append(job_copy)
    
    print(f"Top {len(top_jobs)} jobs ranked by resume match:")
    for i, job in enumerate(top_jobs, 1):
        print(".3f")
    
    return top_jobs

def generate_cover_letters(top_jobs: list[dict], cover_letter_builder: CoverLetterBuilder, output_dir: str) -> None:
    """Generate personalized cover letters for top matching jobs."""
    os.makedirs(output_dir, exist_ok=True)
    
    for job in top_jobs:
        try:
            # Prepare job metadata for cover letter
            job_metadata = {
                "title": job.get("title", ""),
                "company": job.get("company", ""),
                "url": job.get("url", ""),
                "skills": job.get("description", "")  # In a real implementation, we'd extract skills from description
            }
            
            # Generate cover letter
            cover_letter = cover_letter_builder.build_letter(job_metadata)
            
            # Save to file
            filename = f"{job['company'].replace(' ', '_')}_{job['id']}.txt"
            filepath = Path(output_dir) / filename
            
            with open(filepath, "w", encoding="utf8") as f:
                f.write(f"Job Title: {job['title']}\n")
                f.write(f"Company: {job['company']}\n")
                f.write(f"Job URL: {job['url']}\n")
                f.write(f"Resume Match Score: {job.get('resume_match_score', 0):.3f}\n")
                f.write(f"Posted: {job.get('posted_at', 'Unknown')}\n")
                f.write("-" * 50 + "\n\n")
                f.write(cover_letter)
            
            print(f"[Cover Letter] Generated for {job['title']} at {job['company']} -> {filepath}")
            
        except Exception as e:
            print(f"Error generating cover letter for {job.get('title', 'Unknown')}: {e}")

# ----------------- Main logic ---------------------------------------------
async def main() -> None:
    config = read_config()
    
    # Load boards into JobBoard objects
    board_clients = {b["board_name"]: get_job_board_client(b) for b in config["boards"]}
    
    all_new_jobs = []

    # Pull new jobs for each search
    for search in config["job_searches"]:
        board_name = search["board"]
        if board_name in board_clients:
            client = board_clients[board_name]
            search_params = search['search_params']
            # Convert dict to string format if needed
            if isinstance(search_params, dict):
                keywords = search_params.get('keywords', '')
                location = search_params.get('location', '')
                search_str = f"{keywords} {location}" if location else keywords
            else:
                search_str = search_params
            print(f"[{board_name}] Searching for: {search_str}...")
            jobs = await client.scrape(search_str)
            # Add board info to each job for filtering/sorting later
            for j in jobs:
                j["board"] = board_name
            all_new_jobs.extend(jobs)

    print(f"Total jobs found: {len(all_new_jobs)}")

    # Apply filters (Last 24h, Scam, Reddit Sentiment, Applicants)
    sentiment_threshold = config["filters"].get("reddit_sentiment_threshold", 0.0)
    reddit_config = config.get("reddit", {})
    filtered_jobs, sentiment_data = apply_filters(all_new_jobs, sentiment_threshold, reddit_config)
    print(f"Total jobs after filtering: {len(filtered_jobs)}")

    # Save sentiment data to CSV
    if sentiment_data:
        save_sentiment_data(sentiment_data, config)

    # Read resume
    resume_path = config.get("resume_path")
    resume_text = read_resume_text(resume_path) if resume_path else ""

    # Rank all filtered jobs by resume match
    filtered_jobs = rank_jobs_by_resume_match(filtered_jobs, resume_text, top_n=len(filtered_jobs))

    # Generate cover letters for all filtered jobs
    if filtered_jobs:
        linkedin_url = config.get("linkedin_url", "")
        linktree_url = config.get("linktree_url", "")
        cover_letter_dir = config["output_paths"].get("cover_letter_dir", "./Cover Letters")
        
        cover_letter_builder = CoverLetterBuilder(linkedin_url, linktree_url, resume_path or "")
        generate_cover_letters(filtered_jobs, cover_letter_builder, cover_letter_dir)

    # Top jobs are the first 10
    top_jobs = filtered_jobs[:10]

    # Group by board for cache and CSV
    for board_name in board_clients.keys():
        board_jobs = [j for j in filtered_jobs if j.get("board") == board_name]
        
        seen_ids = read_cache(board_name)
        added = 0

        if not board_jobs:
            print(f"[{board_name}] No new filtered jobs found.")
            continue 

        for job in board_jobs:
            if job["id"] not in seen_ids:
                add_to_brave_folder(job["url"], f"{job['title']} at {job['company']}")
                seen_ids.add(job["id"])
                added += 1

        write_cache(board_name, seen_ids)
        write_jobs_to_csv(board_name, board_jobs, config)

        print(f"[{board_name}] Found {len(board_jobs)} jobs after filtering, added {added} new bookmarks.")

if __name__ == "__main__":
    asyncio.run(main())