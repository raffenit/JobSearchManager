# JobBoardClients.py

import requests
import asyncio
import re
import json
import os
import datetime
import sys
from pathlib import Path
from playwright.async_api import async_playwright

def _load_board_credentials_from_config():
    """Load job board credentials from config.json"""
    try:
        config_path = Path(__file__).parent.parent.parent / "res" / "config.json"
        if config_path.exists():
            with open(config_path, "r") as f:
                config = json.load(f)
                # Return boards dict keyed by board_name
                boards_list = config.get('boards', [])
                return {b['board_name']: b for b in boards_list}
    except Exception:
        pass
    return {}

class JobBoard:
    def __init__(self, board_name: str, api_key: str = None, auth_token: str = None, base_url: str = None) -> None:
        self.board_name = board_name
        # Try params first, then environment vars, then config.json
        board_config = _load_board_credentials_from_config().get(board_name, {})
        self.api_key = api_key or os.getenv(f'{board_name.upper()}_API_KEY', '') or board_config.get('api_key')
        self.auth_token = auth_token or os.getenv(f'{board_name.upper()}_AUTH_TOKEN', '') or board_config.get('auth_token')
        self.base_url = base_url or board_config.get('base_url')

    async def scrape(self, search_params: str) -> list[dict]:
        return []

class LinkedInClient(JobBoard):
    async def scrape(self, search_params: str) -> list[dict]:
        jobs = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
                    viewport={"width": 1920, "height": 1080}
                )
                page = await context.new_page()
                
                # f_TPR=r86400 is LinkedIn's filter for "Past 24 hours"
                # search_params comes as "keywords location", so just use it as keywords
                # LinkedIn will interpret the space+location as part of search
                from urllib.parse import quote
                encoded = quote(search_params)
                url = f"https://www.linkedin.com/jobs/search/?keywords={encoded}&f_TPR=r86400"
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    print(f"[LinkedIn] Page loaded, waiting for job cards...")
                    try:
                        await page.wait_for_selector(".base-card", timeout=10000)
                    except:
                        print(f"[LinkedIn] Timeout waiting for cards, but continuing", file=sys.stderr)
                except Exception as e:
                    print(f"[LinkedIn] Failed to load page: {e}", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                # Scroll to help with lazy loading
                for _ in range(2):
                    try:
                        await page.mouse.wheel(0, 1000)
                        await asyncio.sleep(0.5)
                    except:
                        pass

                job_cards = await page.query_selector_all(".base-card")
                print(f"[LinkedIn] Found {len(job_cards)} job cards to parse")
                
                for i, card in enumerate(job_cards):
                    try:
                        # Get title from h3.base-search-card__title
                        title_el = await card.query_selector("h3.base-search-card__title")
                        title = (await title_el.inner_text()).strip() if title_el else None
                        
                        # Get company from the <a> inside h4.base-search-card__subtitle
                        company_el = await card.query_selector("h4.base-search-card__subtitle a")
                        company = (await company_el.inner_text()).strip() if company_el else None
                        
                        # Get URL from a.base-card__full-link
                        link_el = await card.query_selector("a.base-card__full-link")
                        job_url = await link_el.get_attribute("href") if link_el else None
                        
                        # Try to get applicant count
                        app_count = 0
                        app_el = await card.query_selector("[class*='applicant']")
                        if app_el:
                            text = await app_el.inner_text()
                            match = re.search(r'(\d+)', text)
                            if match:
                                app_count = int(match.group(1))
                        
                        if title and company and job_url:
                            # Extract ID from URL
                            job_id = job_url.split("/")[-1].split("?")[0] if job_url else f"li-{i}"
                            
                            jobs.append({
                                "id": job_id,
                                "title": title,
                                "company": company,
                                "url": job_url,
                                "posted_at": datetime.datetime.utcnow().isoformat(),
                                "applicant_count": app_count,
                                "description": ""
                            })
                        else:
                            print(f"[LinkedIn] Card {i} missing data: title={bool(title)}, company={bool(company)}, url={bool(job_url)}", file=sys.stderr)
                    except Exception as e:
                        print(f"[LinkedIn] Error parsing card {i}: {e}", file=sys.stderr)
                        continue
                
                print(f"[LinkedIn] Successfully extracted {len(jobs)} jobs")
                await browser.close()
        except Exception as e:
            print(f"[LinkedIn] Fatal error: {e}", file=sys.stderr)
        return jobs

class IndeedClient(JobBoard):
    async def scrape(self, search_params: str) -> list[dict]:
        jobs = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled"]
                )
                page = await browser.new_page()
                # Stealth mode to avoid detection
                await page.add_init_script("""
                    Object.defineProperty(navigator, 'webdriver', {
                        get: () => undefined
                    });
                """)
                
                # fromage=1 is Indeed's filter for "Past 24 hours"
                # search_params comes as "keywords location", need to split for Indeed
                from urllib.parse import quote
                # Indeed expects format: /jobs?q=QUERY&l=LOCATION&fromage=1
                parts = search_params.rsplit(' ', 1)  # Split on last space to separate location
                if len(parts) == 2:
                    keywords, location = parts
                else:
                    keywords, location = search_params, ""
                
                keywords_encoded = quote(keywords.replace('+', ' '))  # Convert + back to space for encoding
                location_encoded = quote(location) if location else ""
                
                url = f"https://www.indeed.com/jobs?q={keywords_encoded}"
                if location_encoded:
                    url += f"&l={location_encoded}"
                url += "&fromage=1"
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    print(f"[Indeed] Page loaded, checking for blocks...")
                    
                    # Check if blocked
                    blocked_text = await page.evaluate(
                        "() => document.body.innerText.includes('blocked')"
                    )
                    if blocked_text:
                        print(f"[Indeed] BLOCKED BY CLOUDFLARE - Skipping this source", file=sys.stderr)
                        await browser.close()
                        return jobs
                        
                except Exception as e:
                    print(f"[Indeed] Failed to load page: {e}", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                job_cards = await page.query_selector_all(".job_seen_beacon")
                print(f"[Indeed] Found {len(job_cards)} jobs (Note: Indeed is often blocked - use LinkedIn/Monster)")
                
                for card in job_cards:
                    try:
                        title_el = await card.query_selector("h2.jobTitle span")
                        company_el = await card.query_selector("[data-testid='company-name']")
                        link_el = await card.query_selector("h2.jobTitle a")
                        
                        if title_el and company_el and link_el:
                            title = await title_el.inner_text()
                            company = await company_el.inner_text()
                            href = await link_el.get_attribute("href")
                            job_url = f"https://www.indeed.com{href}"
                            job_id = await link_el.get_attribute("data-jk")

                            jobs.append({
                                "id": job_id,
                                "title": title,
                                "company": company,
                                "url": job_url,
                                "posted_at": datetime.datetime.utcnow().isoformat(),
                                "applicant_count": 0,
                                "description": ""
                            })
                    except Exception as e:
                        print(f"[Indeed] Error parsing job card: {e}", file=sys.stderr)
                        continue
                await browser.close()
        except Exception as e:
            print(f"[Indeed] Fatal error during scrape: {e}", file=sys.stderr)
        return jobs

class DiceClient(JobBoard):
    async def scrape(self, search_params: str) -> list[dict]:
        jobs = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                
                # Dice URL format: /jobs?q=keywords&l=location
                from urllib.parse import quote
                parts = search_params.rsplit(' ', 1)
                if len(parts) == 2:
                    keywords, location = parts
                else:
                    keywords, location = search_params, ""
                
                keywords_encoded = quote(keywords.replace('+', ' '))
                location_encoded = quote(location) if location else ""
                
                url = f"https://www.dice.com/jobs?q={keywords_encoded}"
                if location_encoded:
                    url += f"&l={location_encoded}"
                
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    print(f"[Dice] Page loaded, waiting for job cards...")
                    # Wait for any job-related content to load
                    await page.wait_for_timeout(3000)
                except Exception as e:
                    print(f"[Dice] Failed to load page {url}: {e}", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                # Scroll to load more jobs
                for _ in range(3):
                    try:
                        await page.mouse.wheel(0, 1500)
                        await asyncio.sleep(1)
                    except:
                        pass

                # Try multiple selectors for Dice job cards
                job_selectors = [
                    "[data-cy='card-job-link']",
                    "[data-testid*='job']",
                    ".job-card",
                    ".card-job",
                    "a[href*='/jobs/']",
                    ".search-result",
                    ".job-link",
                    "[class*='job']",
                    "article",
                    ".result"
                ]
                
                job_cards = []
                for selector in job_selectors:
                    try:
                        cards = await page.query_selector_all(selector)
                        if len(cards) > 0:
                            print(f"[Dice] Found {len(cards)} potential job elements with selector: {selector}")
                            job_cards = cards
                            break
                    except:
                        continue
                
                if not job_cards:
                    # Last resort: look for any links that might be job links
                    try:
                        all_links = await page.query_selector_all("a[href*='job']")
                        if len(all_links) > 5:  # If we have many job-related links
                            print(f"[Dice] Found {len(all_links)} job-related links")
                            job_cards = all_links[:20]  # Take first 20
                    except:
                        pass
                    
                    if not job_cards:
                        print(f"[Dice] No job cards found with any selector", file=sys.stderr)
                        await browser.close()
                        return jobs
                
                for i, card in enumerate(job_cards[:20]):  # Limit to first 20
                    try:
                        # Try to get title from various possible elements
                        title = None
                        title_selectors = ["h3", "h2", ".job-title", "[data-cy*='title']", "a", "."]
                        for ts in title_selectors:
                            try:
                                if ts == ".":  # Special case for the element itself
                                    title = await card.inner_text()
                                else:
                                    title_el = await card.query_selector(ts)
                                    if title_el:
                                        title = await title_el.inner_text()
                                if title and len(title.strip()) > 3 and not title.lower().startswith("http"):
                                    # Clean up the title
                                    title = title.strip()
                                    # Remove extra whitespace and newlines
                                    title = ' '.join(title.split())
                                    if len(title) > 3:
                                        break
                            except:
                                continue
                        
                        # Get company - look in the element or nearby
                        company = "Unknown Company"
                        company_selectors = ["[data-cy*='company']", ".company", ".employer", "span", "div"]
                        for cs in company_selectors:
                            try:
                                if cs in ["span", "div"]:
                                    # Look for text that might be company name
                                    all_text = await card.inner_text()
                                    lines = all_text.split('\n')
                                    for line in lines:
                                        line = line.strip()
                                        if len(line) > 2 and line != title and not line.lower().startswith("http"):
                                            company = line
                                            break
                                else:
                                    company_el = await card.query_selector(cs)
                                    if company_el:
                                        company = await company_el.inner_text()
                                if company and len(company.strip()) > 2 and company != title:
                                    company = company.strip()
                                    break
                            except:
                                continue
                        
                        # Get job URL
                        job_url = None
                        try:
                            if hasattr(card, 'tag_name') and card.tag_name == "a":
                                job_url = await card.get_attribute("href")
                            else:
                                link_el = await card.query_selector("a")
                                if link_el:
                                    job_url = await link_el.get_attribute("href")
                            
                            if job_url and not job_url.startswith("http"):
                                job_url = f"https://www.dice.com{job_url}"
                        except:
                            pass
                        
                        # Extract job ID from URL or use index
                        job_id = f"dice-{i}"
                        if job_url:
                            try:
                                job_id = job_url.split("/")[-1].split("?")[0]
                            except:
                                pass
                        
                        if title and job_url and title != company:
                            jobs.append({
                                "id": job_id,
                                "title": title.strip(),
                                "company": company.strip(),
                                "url": job_url,
                                "posted_at": datetime.datetime.utcnow().isoformat(),
                                "applicant_count": 0,
                                "description": ""
                            })
                    except Exception as e:
                        print(f"[Dice] Error parsing card {i}: {e}", file=sys.stderr)
                        continue
                
                print(f"[Dice] Successfully extracted {len(jobs)} jobs")
                await browser.close()
        except Exception as e:
            print(f"[Dice] Fatal error: {e}", file=sys.stderr)
        return jobs

class MonsterClient(JobBoard):
    async def scrape(self, search_params: str) -> list[dict]:
        jobs = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                
                # Monster URL format: /jobs/search?q=keywords&where=location
                from urllib.parse import quote
                parts = search_params.rsplit(' ', 1)
                if len(parts) == 2:
                    keywords, location = parts
                else:
                    keywords, location = search_params, ""
                
                keywords_encoded = quote(keywords.replace('+', ' ').replace(' ', '-'))
                location_encoded = quote(location.replace(',', '__2C-').replace(' ', '-')) if location else ""
                
                url = f"https://www.monster.com/jobs/search?q={keywords_encoded}"
                if location_encoded:
                    url += f"&where={location_encoded}"
                
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    print(f"[Monster] Page loaded, waiting for job cards...")
                    await page.wait_for_timeout(3000)
                except Exception as e:
                    print(f"[Monster] Failed to load page {url}: {e}", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                # Scroll to load more jobs
                for _ in range(3):
                    try:
                        await page.mouse.wheel(0, 1500)
                        await asyncio.sleep(1)
                    except:
                        pass

                # Try multiple selectors for Monster job cards
                job_selectors = [
                    "[data-testid='job-card']",
                    "[data-testid='JobCard']",
                    ".job-card",
                    ".card-job",
                    "[data-cy*='job']",
                    ".jobsearch-ResultsList-item"
                ]
                
                job_cards = []
                for selector in job_selectors:
                    try:
                        cards = await page.query_selector_all(selector)
                        if len(cards) > 0:
                            print(f"[Monster] Found {len(cards)} job cards with selector: {selector}")
                            job_cards = cards
                            break
                    except:
                        continue
                
                if not job_cards:
                    print(f"[Monster] No job cards found with any selector", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                for i, card in enumerate(job_cards[:20]):  # Limit to first 20
                    try:
                        # Try to get title
                        title = None
                        title_selectors = ["h3 a", "h2 a", ".job-title a", "[data-testid*='title'] a", "a[href*='/job/']"]
                        for ts in title_selectors:
                            try:
                                title_el = await card.query_selector(ts)
                                if title_el:
                                    title = await title_el.inner_text()
                                    if title and len(title.strip()) > 3:
                                        break
                            except:
                                continue
                        
                        # Get company
                        company = "Unknown Company"
                        company_selectors = ["[data-testid*='company']", ".company", ".employer", ".job-company"]
                        for cs in company_selectors:
                            try:
                                company_el = await card.query_selector(cs)
                                if company_el:
                                    company = await company_el.inner_text()
                                    if company and len(company.strip()) > 2:
                                        break
                            except:
                                continue
                        
                        # Get URL
                        job_url = None
                        try:
                            link_el = await card.query_selector("a")
                            if link_el:
                                job_url = await link_el.get_attribute("href")
                                if job_url and not job_url.startswith("http"):
                                    job_url = f"https://www.monster.com{job_url}"
                        except:
                            pass
                        
                        # Extract job ID
                        job_id = f"monster-{i}"
                        if job_url:
                            try:
                                job_id = job_url.split("/")[-1].split("?")[0]
                            except:
                                pass
                        
                        if title and job_url:
                            jobs.append({
                                "id": job_id,
                                "title": title.strip(),
                                "company": company.strip(),
                                "url": job_url,
                                "posted_at": datetime.datetime.utcnow().isoformat(),
                                "applicant_count": 0,
                                "description": ""
                            })
                    except Exception as e:
                        print(f"[Monster] Error parsing card {i}: {e}", file=sys.stderr)
                        continue
                
                print(f"[Monster] Successfully extracted {len(jobs)} jobs")
                await browser.close()
        except Exception as e:
            print(f"[Monster] Fatal error: {e}", file=sys.stderr)
        return jobs

class ZipRecruiterClient(JobBoard):
    async def scrape(self, search_params: str) -> list[dict]:
        jobs = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                
                # ZipRecruiter URL format: /jobs-search?search=keywords&location=location
                from urllib.parse import quote
                parts = search_params.rsplit(' ', 1)
                if len(parts) == 2:
                    keywords, location = parts
                else:
                    keywords, location = search_params, ""
                
                keywords_encoded = quote(keywords.replace('+', ' '))
                location_encoded = quote(location) if location else ""
                
                url = f"https://www.ziprecruiter.com/jobs-search?search={keywords_encoded}"
                if location_encoded:
                    url += f"&location={location_encoded}"
                
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    print(f"[ZipRecruiter] Page loaded, waiting for job cards...")
                    await page.wait_for_timeout(3000)
                except Exception as e:
                    print(f"[ZipRecruiter] Failed to load page {url}: {e}", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                # Scroll to load more jobs
                for _ in range(3):
                    try:
                        await page.mouse.wheel(0, 1500)
                        await asyncio.sleep(1)
                    except:
                        pass

                # Try multiple selectors for ZipRecruiter job cards
                job_selectors = [
                    "[data-testid='job-card']",
                    "[data-testid='JobCard']",
                    ".job-card",
                    ".job_result",
                    "[data-cy*='job']",
                    ".job-listing"
                ]
                
                job_cards = []
                for selector in job_selectors:
                    try:
                        cards = await page.query_selector_all(selector)
                        if len(cards) > 0:
                            print(f"[ZipRecruiter] Found {len(cards)} job cards with selector: {selector}")
                            job_cards = cards
                            break
                    except:
                        continue
                
                if not job_cards:
                    print(f"[ZipRecruiter] No job cards found with any selector", file=sys.stderr)
                    await browser.close()
                    return jobs
                
                for i, card in enumerate(job_cards[:20]):  # Limit to first 20
                    try:
                        # Try to get title
                        title = None
                        title_selectors = ["h2 a", "h3 a", ".job-title a", "[data-testid*='title'] a", "a[href*='/job/']"]
                        for ts in title_selectors:
                            try:
                                title_el = await card.query_selector(ts)
                                if title_el:
                                    title = await title_el.inner_text()
                                    if title and len(title.strip()) > 3:
                                        break
                            except:
                                continue
                        
                        # Get company
                        company = "Unknown Company"
                        company_selectors = ["[data-testid*='company']", ".company", ".employer", ".job-company"]
                        for cs in company_selectors:
                            try:
                                company_el = await card.query_selector(cs)
                                if company_el:
                                    company = await company_el.inner_text()
                                    if company and len(company.strip()) > 2:
                                        break
                            except:
                                continue
                        
                        # Get URL
                        job_url = None
                        try:
                            link_el = await card.query_selector("a")
                            if link_el:
                                job_url = await link_el.get_attribute("href")
                                if job_url and not job_url.startswith("http"):
                                    job_url = f"https://www.ziprecruiter.com{job_url}"
                        except:
                            pass
                        
                        # Extract job ID
                        job_id = f"zip-{i}"
                        if job_url:
                            try:
                                job_id = job_url.split("/")[-1].split("?")[0]
                            except:
                                pass
                        
                        if title and job_url:
                            jobs.append({
                                "id": job_id,
                                "title": title.strip(),
                                "company": company.strip(),
                                "url": job_url,
                                "posted_at": datetime.datetime.utcnow().isoformat(),
                                "applicant_count": 0,
                                "description": ""
                            })
                    except Exception as e:
                        print(f"[ZipRecruiter] Error parsing card {i}: {e}", file=sys.stderr)
                        continue
                
                print(f"[ZipRecruiter] Successfully extracted {len(jobs)} jobs")
                await browser.close()
        except Exception as e:
            print(f"[ZipRecruiter] Fatal error: {e}", file=sys.stderr)
        return jobs

def get_job_board_client(config_entry: dict) -> JobBoard:
    name = config_entry.get("board_name")
    if name == "LinkedIn":
        return LinkedInClient(board_name=name, **{k: v for k, v in config_entry.items() if k != "board_name"})
    elif name == "Indeed":
        return IndeedClient(board_name=name, **{k: v for k, v in config_entry.items() if k != "board_name"})
    elif name == "Dice":
        return DiceClient(board_name=name, **{k: v for k, v in config_entry.items() if k != "board_name"})
    elif name == "Monster":
        return MonsterClient(board_name=name, **{k: v for k, v in config_entry.items() if k != "board_name"})
    elif name == "ZipRecruiter":
        return ZipRecruiterClient(board_name=name, **{k: v for k, v in config_entry.items() if k != "board_name"})
    else:
        return JobBoard(board_name=name, **{k: v for k, v in config_entry.items() if k != "board_name"})