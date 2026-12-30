from abc import ABC, abstractmethod
from rich import print

import pandas as pd

import threading
import time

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
    """Base Scraper class."""

    def __init__(self, ATS: str, DELAY: int):
        """
        Initialize a Scaper class
        
        Args:
            ATS (str): String of the title of the ATS being used.
            DELAY (int): How many seconds of delay to use between requests to the ATS.
        """
        self.ATS = ATS
        self.DELAY = DELAY

    @staticmethod
    def _truncate(s, n):
        """Truncates a string output for sexy printing :)"""
        return s if len(s) <= n else s[:n-1] + "…"

    @abstractmethod
    def _fetch_company_job(self, slug: str) -> list | int | Exception:
        """
        Fetch a companies job listings.

        Args:
            slug (str): Input slug to use in scraping.
    
        Returns:
            list | int | Exception: A list of results on success. An int with the status code on
                healthy ``requests.exceptions.HTTPError`` responses. The ``Exception`` on 
                unknown errors.
        """
        pass

    @abstractmethod
    def _fetch_job_detail(self, job_id) -> dict | int | Exception:
        """
        Will fetch a job description using a job listing
        
        Returns:
            list | int | Exception: A job detail on success. An int with the status code on
                healthy ``requests.exceptions.HTTPError`` responses. The ``Exception`` on 
                unknown errors.
        """
    
    @abstractmethod
    def _process_job(self, job) ->  dict:
        """
        Normalizes a job into a structured output. Refer to scraper doc to find output format.
        
        Args:
            job: Unprocessed job.
        
        Returns:
            dict: A normalized output of the job.
        """
        pass

    @abstractmethod
    def _process_detail(self) -> dict:
        """TODO"""
        pass

    def _get_company_jobs(
            self,
            companies: pd.DataFrame,
            stop_event: threading.Event | None = None,
            limit: int=-1,
            verbose: bool=True,
    ) -> tuple[dict, dict]:
        """
        Scrape platform for jobs using the defined inputs.

        Args:
            companies (pd.DataFrame): A list of companies pertaining to the current ATS.
            stop_event (threading.Event): A flag used during concurrent runs, if ``Ctrl+C`` is 
                used during a concurrent run; execution is stopped safely. Defaults to None.
            limit (int): Maximum number of companies to check. Use -1 to search all possible 
                companies. Defaults to -1
            verbose (bool): Whether to print output. Defaults to True.
        
        Returns:
            tuple[dict, dict]: A pair ``(jobs, history)``, where: 
                jobs: Dictionary of unprocessed jobs entries
                history: Dictionary of information about the scrape, such as the time and 
                invalid keys
        """
        vprint = print if verbose else lambda *args, **kwargs : None
        slugs = companies.slug

        history = {
            "invalid": set(),
            "n_valid_slugs": 0,
            "n_valid_jobs": None,
            "n_total_jobs": 0,
            "start_time": time.time(),
            "scrape_time": None
        }
        jobs = dict()
        i = 0

        vprint('[bold]id   slug                                               response           total/error[/bold]')
        for slug in slugs:
            if i == limit or (stop_event and stop_event.is_set()): break

            res = self._fetch_company_job(slug)

            # valid result
            if isinstance(res, list):
                history["n_valid_slugs"] += 1
                history["n_total_jobs"]  += len(res)
                jobs[slug] = res
                vprint(f"{i:<4} {self._truncate(slug, 40):<40}           [bold green]valid[/bold green]             {len(res)}")
            elif isinstance(res, int):
                history["invalid"].add(slug)
                vprint(f"{i:<4} {self._truncate(slug, 40):<40}           [bold red]invalid            [{res}][/bold red]")
            else:
                history["invalid"].add(slug)
                vprint(f"{i:<4} {self._truncate(slug, 40):<40}           [bold red]unknown error      [{res}][/bold red]")
            
            i += 1
            time.sleep(self.DELAY)

        history["scrape_time"] = time.time() - history["start_time"]
        return jobs, history

    def _process_company_jobs(self, unprocessed_jobs: dict) -> pd.DataFrame:
        """
        Process jobs into a structured and normalized format.
        
        Args:
            unprocessed_jobs (dict): Dict containing unprocessed job entries, by slug 
                (``{slug: [jobs]}``)
        
        Returns:
            pd.DataFrame: DataFrame of processed and normalized job entries.
        """
        rows = []
        for slug in unprocessed_jobs.keys():
            jobs = unprocessed_jobs[slug]
            for job in jobs:
                rows.append(self._process_job(job))

        df = pd.DataFrame(rows)
        # add_timestamp
        df["date_scraped"] = pd.Timestamp.now(tz="UTC")
        df["source"] = self.ATS

        # remove duplicate entries
        #   duplicates may occur in instances where we have two slugs with different capitlziation
        #   within our company slug file

        df = df.drop_duplicates(subset=['_company_key', 'board_id'], keep='first')
        df = df.drop(columns=['_company_key'])
        return df

    def _get_job_details(self):
        pass

    def _process_job_details(self):
        pass

    def scrape_from_slugs(
            self,
            companies: pd.DataFrame,
            stop_event: threading.Event | None = None,
            limit: int=-1,
            verbose: bool=True,
    ):
        """
        Scrape platform for jobs using the defined inputs.
        
        Args:
            companies (pd.DataFrame): A list of companies pertaining to the current ATS.
            stop_event (threading.Event): A flag used during concurrent runs, if ``Ctrl+C`` is 
                used during a concurrent run; execution is stopped safely. Defaults to None.
            limit (int): Maximum number of companies to check. Use -1 to search all possible 
                companies. Defaults to -1
            verbose (bool): Whether to print output. Defaults to True.
        
        Returns:
            tuple[pd.DataFrame, dict]: A pair ``(jobs, history)``, where: 
                jobs: DataFrame of processed job entries.
                history: Dictionary of information about the scrape, such as the time and 
                invalid keys
        """

        unprocessed_jobs, history = self._get_company_jobs(companies, stop_event, limit, verbose)
        processed_jobs = self._process_company_jobs(unprocessed_jobs)
        history["n_valid_jobs"] = len(processed_jobs)

        return processed_jobs, history

    def scrape_from_jobs(self):
        pass