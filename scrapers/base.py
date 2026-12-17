from abc import ABC, abstractmethod

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import pandas as pd

import threading

# TODO make scraper V2
# TODO create tests during development
# TODO alter scrape structure to get better information per-job
# TODO make --in-dir and --out-dir required
# TODO separate concerns, the scraper should only scrape! Not do the whole shabang. Leave IO to the script.
# -------- #
# COMMAND - FROM ROOT

# python ./scripts/scrape_jobs.py all --in-dir ./data/companies --out-dir ./data/jobs
# python ./scripts/scrape_jobs.py all --in-dir ./data/companies --out-dir ./data/jobs --limit 5
# -------- #

"""Implement a base Scaper class which all other scrapers will inherit."""

class Scraper(ABC):
    """Base Scraper Class."""
    def __init__(self, companies: pd.DataFrame, stop_event: threading.Event | None = None):
        """Initializes a Scraper instance.
        
        Params
        ---
            companies: pd.DataFrame
                A list of companies pertaining to the current ATS.

            stop_event: threading.Event | None = None
                A flag used during concurrent runs, if Ctrl+C is used during a concurrent run. This 
                will stop execution of scraping, if applicable.
        """
        self.companies = companies
        self.stop_event = stop_event or threading.Event()

        self.session = requests.Session()
        retries = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
        self.session.mount("https://", HTTPAdapter(max_retries=retries))

    def _truncate_output(self, s, n):
        """Truncates a string output for sexy printing :)"""
        return s if len(s) <= n else s[:n-1] + "…"

    @abstractmethod
    def fetch(self):
        """Fetch a companies job listings."""
        pass

    @abstractmethod
    def process(self) -> dict:
        """Process one job entry into a structured row."""
        pass

    def get_jobs(self,) -> list[dict]:
        return self.JOBS

    def get_invalid(self) -> set[str]:
        """Get companies which resulted in error responses (invalid companies)."""
        return self.INVALID

    def get_scrape_time(self) -> float:
        """Returns scrape time in seconds."""
        return self.SCRAPE_TIME
