import requests
from bs4 import BeautifulSoup
from urllib.parse import quote
from datetime import timedelta
import re
from apify_client import ApifyClient
import os
from dotenv import load_dotenv
load_dotenv()

TIMEOUT = 15  # seconds, so one slow site cannot hang the search


INTERN_TITLE = re.compile(r"\b(intern|interns|internship|trainee|apprentice)\b", re.IGNORECASE)


def matched_skills(skills, text):
    """The user's skills that appear as whole words in a job's text."""
    # shortcut: exact wording only ("JS" != "JavaScript"), add aliases if matches look too low
    return [s for s in skills if s.strip() and re.search(
        rf"(?<![A-Za-z0-9+#]){re.escape(s.strip())}(?![A-Za-z0-9+#])", text, re.IGNORECASE)]

class JobScraper:
    """Base class for Job Scrapers to ensure consistent data structure."""
    
    def _format_job(self, title=None, location=None, description="", company=None, url=None, full_text="", pay=None):
        return {
            "pay": pay,
            "match_text": f"{title or ''} {full_text}",  # used for skill matching, not sent to the browser
            "title": title,
            "location": location,
            "description": description,
            "company": company,
            "url": url
        }

class LinkedInScraper(JobScraper):
    def __init__(self):
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml"
        }

    def fetch_jobs(self, title="Software Engineer", location="United States", internship=False, remote=False):
        if internship:
            location = location or "India"
        encoded_title = quote(title)
        encoded_location = quote(location)
        list_url = f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={encoded_title}&location={encoded_location}&start=0"
        if internship:
            list_url += "&f_JT=I"  # job type: internship
        if remote:
            list_url += "&f_WT=2"  # workplace: remote

        response = requests.get(list_url, headers=self.headers, timeout=TIMEOUT)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, 'html.parser')
        jobs = []

        for li in soup.find_all("li"):
            title_el = li.find("a", href=lambda href: href and "/jobs/view/" in href)
            if not title_el:
                continue

            job_title = title_el.get_text(strip=True)
            job_url = title_el.get("href").split("?")[0]

            company_el = li.find(class_="base-search-card__subtitle")
            if not company_el:
                company_el = li.find("a", href=lambda href: href and "/company/" in href)
            
            company = company_el.get_text(strip=True) if company_el else None
            location_el = li.find(class_="job-search-card__location")
            location_text = location_el.get_text(strip=True) if location_el else None

            if job_title:
                # LinkedIn guest search doesn't provide full description in the list view
                jobs.append(self._format_job(
                    title=job_title,
                    location=location_text or location,
                    description="Visit URL for full description", 
                    company=company,
                    url=job_url
                ))
        return jobs

class NaukriScraper(JobScraper):
    def __init__(self):
        self.token = os.getenv("APIFY_TOKEN")
        self.client = ApifyClient(self.token) if self.token else None

    def fetch_jobs(self, query="software engineer", location="Bangalore", max_results=5):
        if not self.client:
            raise RuntimeError("APIFY_TOKEN not configured")

        run_input = {
            "query": query,
            "location": location,
            "max_results": int(max_results),
        }
        run = self.client.actor("muhammetakkurtt/naukri-job-scraper").call(
            run_input=run_input, run_timeout=timedelta(seconds=60),
            wait_duration=timedelta(seconds=40), logger=None)
        items = self.client.dataset(run.default_dataset_id).list_items().items
        if not items and run.status != "SUCCEEDED":
            raise RuntimeError(f"Naukri run ended as {run.status}")

        jobs = []
        for j in items:
            text = j.get("jobDescription") or ""
            jobs.append(self._format_job(
                title=j.get("Job Title") or j.get("title"),
                location=location,
                description=f"Job Description: {text[:300]}. Salary: {j.get('salary')}",
                company=j.get("Company") or j.get("company"),
                url=j.get("jdURL"),
                full_text=text,
            ))
        return jobs

class SerpApiScraper(JobScraper):
    def __init__(self):
        self.api_key = os.getenv("Serp_API_Key")

    def fetch_jobs(self, title="Software Engineer", location="United States", internship=False, remote=False):
        if internship:
            title = f"{title} internship"
            location = location or "India"
        if remote:
            location = f"work from home {location}"
        query_string = f"{title or ''} {location or ''}".strip()
        url = f"https://serpapi.com/search.json?engine=google_jobs&q={quote(query_string)}&api_key={self.api_key}"

        response = requests.get(url, timeout=TIMEOUT)
        response.raise_for_status()
        raw_jobs = response.json().get("jobs_results", [])

        jobs = []
        for j in raw_jobs:
            apply_options = j.get("apply_options", [])
            apply_url = apply_options[0].get("link") if apply_options else ""

            jobs.append(self._format_job(
                title=j.get("title"),
                location=j.get("location") or location,
                description=j.get("description", "")[:300],
                pay=j.get("detected_extensions", {}).get("salary"),
                company=j.get("company_name"),
                url=apply_url,
                full_text=j.get("description", ""),
            ))
        return jobs

if __name__ == "__main__":
    li_scraper = LinkedInScraper()
    print("LinkedIn Results:", li_scraper.fetch_jobs("Developer", "New York"))
    nu_scraper = NaukriScraper()
    #print("Naukri Scraper :" , nu_scraper.fetch_jobs("AI Engineering","Delhi"))
    serp_scraper = SerpApiScraper()
    print("SerpApi Results:", serp_scraper.fetch_jobs("Backend Developer", "Delhi"))