# File: src/CompareJobResume.py
"""
Module: Resume‑to‑Job Matcher

Implements the comparison logic used to rank job listings against your résumé:
- Parses required skills, experience, and qualifications from each posting.
- Calculates similarity scores based on keyword overlap, role relevance,
  and company reputation metrics (Glassdoor).
- Returns a sorted list of candidates for cover letter generation.
"""

from openai import OpenAI
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np
import os
from dotenv import load_dotenv

# Load environment variables (best practice instead of hardcoding)
load_dotenv()

def get_openai_client():
    """Get OpenAI client with API key from environment or config."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        # Try to load from config.json as fallback
        try:
            import json
            from pathlib import Path
            config_path = Path(__file__).parent.parent / "res" / "config.json"
            with open(config_path, "r") as f:
                config = json.load(f)
                api_key = config.get("openai_api_key")
        except:
            pass
    
    if not api_key:
        raise ValueError("OpenAI API key not found. Set OPENAI_API_KEY environment variable or add to config.json")
    
    return OpenAI(api_key=api_key)

# Remove global client initialization - create lazily when needed
# client = get_openai_client()

def embed(text):
    client = get_openai_client()  # Create client when needed
    response = client.embeddings.create(input=text, model="text-embedding-3-small")
    return response.data[0].embedding

def similarity_score(text1: str, text2: str):
    if not text1 or not text2:
        return 0.0
    
    vector1 = np.array(embed(text1)).reshape(1, -1)
    vector2 = np.array(embed(text2)).reshape(1, -1)
    
    score = cosine_similarity(vector1, vector2)[0][0]
    return score

def compare_job_resume(job_description: str, resume_text: str):
    """
    Returns a similarity score between 0 and 1.
    If no job description is provided, returns 0.
    """
    if not job_description or len(job_description) < 50:
        return 0.0
    return similarity_score(job_description, resume_text)