# setup
import requests
import pandas as pd
from collections import defaultdict
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time
from contextlib import redirect_stdout
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import sys

# -------- #
# COMMAND - FROM ROOT

# python ./scripts/scrapersv2.py all --in-dir ./data/companies --out-dir ./data/jobs
# python ./scripts/scrapersv2.py all --in-dir ./data/companies --out-dir ./data/jobs --limit 5
# -------- #

class Scraper():
    '''Base scraper class.'''
    def __init__(self, in_dir: str, out_dir: str):
            '''Intialize a scraper instance.

            Params:
                in_dir: 
                    str - Filepath to a company-data csv for the corresponding ATS system.
    
                out_dir:
                    str - Filepath to desired results location.
            '''
            csv_in = os.path.join(in_dir, self.ATS + "_companies.csv")
            self.df = pd.read_csv(csv_in)
            self.csv_out = os.path.join(out_dir, self.ATS + '_jobs.csv')
            self.session = requests.Session()
            retries = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
            self.session.mount('https://', HTTPAdapter(max_retries=retries))

    def _truncate(self, s, n):
        return s if len(s) <= n else s[:n-1] + "…"

    def fetch():
        # fetch single companies job postings.
        raise NotImplementedError

    def get_jobs(
            self,
            limit: int= -1
        ) -> dict:
        '''Scrape platform for jobs using the defined inputs. Override function if not using slug 
        format.

        Params:
            limit:
                int=-1 - Limit of companies to check. -1 to search all possible companies.
            
        Returns:
            dict - A dictionary of results. results[company_identifier] = job list | error code
        '''

        # --- create variables
        self.INVALID = set() # invalid company identifiers
        results = defaultdict()
        i = 0
        # stats
        valid = 0
        has_jobs = 0
        total_jobs = 0

        # --- begin scrape
        start_time = time.time()
        print('id   slug                                               response           total/error')
        for slug in self.df.slug:
            if i == limit: break
            # - fetch
            res = self.fetch(slug) # should return a list of jobs, or an int with an error code

            # - validate
            if isinstance(res, list):
                valid += 1
                if len(res) > 0:
                    has_jobs += 1
                    total_jobs += len(res)
                print(f"{i:<4} {self._truncate(slug, 40):<40}           \033[92mvalid\033[0m              {len(res)}")
            else:
                self.INVALID.add(slug)
                print(f"{i:<4} {self._truncate(slug, 40):<40}           \033[91minvalid            [{res}]\033[0m")

            # - update
            results[slug] = res
            i += 1

            # respect rate limit
            time.sleep(self.DELAY) # inherited from child
        end_time = time.time()

        self.SCRAPE_TIME = end_time - start_time

        # --- print stats
        print('-'*103)
        if i > 0:
            print(f'''{self.ATS} scrape results:
    scraping time:        {end_time-start_time:.1f}s ({(end_time-start_time) / 60:.2f}m)
    scraped slugs:        {i}
    total jobs:           {total_jobs}
    -
    valid slugs:          {valid} ({(valid/i)*100:.1f}%)
    valid with jobs:      {has_jobs} 
    invalid:              {len(self.INVALID)} ({(len(self.INVALID)/i)*100:.1f}%)
''')
        else:
            print('no jobs scraped.')

        return results

    def process() -> pd.DataFrame:
        # process jobs into a single-row format.
        raise NotImplementedError

    def run(
            self,
            limit: int=-1,
        ) -> pd.DataFrame:
        '''Will perform the entire scraping and processing loop. Saves results to *self.out_dir*.
        
        Params:
            limit:
                int=-1 - Limit of company slugs to check. -1 to search all possible slugs.
        Returns:
                    pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
                    the following columns: [slug, company_name, title, board_id, url, date_posted, 
                    date_scraped]
        '''
        unprocessed = self.get_jobs(limit)
        processed = self.process(unprocessed)

        # save as csv
        print(f'saving results to "{self.csv_out}"')
        processed.to_csv(self.csv_out, index_label='id')
        print(f'results saved to "{self.csv_out}"')
        return processed
    
    def get_invalid(self) -> set[str]:
        return self.INVALID

    def get_scrape_time(self) -> tuple[int, int] | None:
        '''Returns scrape time in seconds, scrape time in minutes, or None.'''
        if self.SCRAPE_TIME:
            return self.SCRAPE_TIME, self.SCRAPE_TIME / 60
        else:
            return None

class Greenhouse(Scraper):
    '''Greenhouse (*greenhouse.io*) scraper.
            
        ### Rate limit: 
            Greenhouse defines no rate limit on their job board API, however they define a 
            50-per-10-second limit on their audit log API, so to respect this we will use a 
            **.2s** delay.
    '''
    DELAY=0.2 
    ATS='greenhouse'

    def __init__(self, in_dir: str, out_dir: str):
        super().__init__(in_dir, out_dir)

    def fetch(self, slug: str) -> list | int:
        '''Will fetch a companies job listings using the Greenhouse Job Board API.
        
        Params:
            slug:
                str - The slug to request.
        
        Returns:
            list | str - A list of all jobs; if an error occurs, the int status code will be returned.
        '''
        try:
            # retrieve
            res = self.session.get(f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs')

            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json['jobs']
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f'------ unknown error occured for value {slug}: {e}')
            return -1

    def process(
            self,
            results: dict, 
        ) -> pd.DataFrame:
        '''Will process a given input of job results.
        
        Params:
            results: 
                dict - Unprocessed scrape results.
        
        Returns:
            pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
            the following columns: [slug, company_name, title, board_id, url, date_posted, 
            date_scraped]
        '''
        df = pd.DataFrame(columns=['slug', 'company_name', 'title', 'board_id', 'url', 'date_posted', '_company_key'])

        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
                rows = []
                for job in jobs:
                    data = {
                        'slug':             slug,
                        'company_name':     str(job['company_name']).strip(),
                        'title':            str(job['title']).strip().lower(), 
                        'board_id':         job['id'],  
                        'url':              job['absolute_url'],
                        'date_posted':      pd.to_datetime(job['first_published'], utc=True), 
                        '_company_key':     str(job['company_name']).strip().lower()
                    }
                    rows.append(data)
                rows_df = pd.DataFrame(rows)
                df = pd.concat([df, rows_df], ignore_index=True)

        # add timestamp
        df['date_scraped'] = pd.Timestamp.now(tz='UTC')
        df['source'] = 'greenhouse'
        # remove duplicates
        #   duplicates may occur in instances where we have two slugs with different capitilzation 
        #   within our company slug file.
        df = df.drop_duplicates(subset=['_company_key', 'board_id'], keep='first')
        df = df.drop(columns=['_company_key'])
        return df

class SmartRecruiters(Scraper):
    '''SmartRecruiters (*smartrecruiters.com*) scraper.

    Rate limit:
    ---
        Smart recruiters lists an allowed 10 requests per second. We will use a **0.1s** delay.
    '''
    DELAY=0.1
    ATS="smartrecruiters"

    def __init__(self, in_dir: str, out_dir: str):
        super().__init__(in_dir, out_dir)

    def fetch(self, slug: str) -> list | int:
        '''Will fetch a companies job listings.
        
        Params:
            slug:
                str - The slug to request.
        
        Returns:
            list | str - A list of all jobs; if an error occurs, the int status code will be returned.
        '''
        # smartrecruiters will give a max of 100 jobs at once.
        # in the event a company has more than 100 jobs open, we must using a sliding window
        checked = 0
        total = None
        content = []
        res = None
        try:
            while total is None or checked < total:
                # respect rate limit when sliding window
                if checked > 0: time.sleep(0.1) 
    
                # retrieve
                res = self.session.get(
                    f'https://api.smartrecruiters.com/v1/companies/{slug}/postings',
                    params={
                        'limit': 100,
                        'offset': checked
                        }
                    )
    
                # check 
                res.raise_for_status()
    
                # process            
                res_json = res.json()
                if total is None: total = res_json['totalFound'] # update total
                content += res_json['content']
    
                # slide window
                checked += 100
            return content   
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f'------ unknown error occured for value {slug}: {e}')
            return -1

    def process(
            self,
            results: dict, 
        ) -> pd.DataFrame:
        '''Will process a given input of job results.
        
        Params:
            results: 
                dict - Unprocessed scrape results.
        
        Returns:
            pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
            the following columns: [slug, company_name, title, board_id, url, date_posted, 
            date_scraped]
        '''
        df = pd.DataFrame(columns=['slug', 'company_name', 'title', 'board_id', 'url', 'date_posted', '_company_key'])
        
        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
                rows = []
                for job in jobs:
                    data = {
                        'slug':             slug,
                        'company_name':     str(job['company']['name']).strip(),
                        'title':            str(job['name']).strip().lower(), 
                        'board_id':         job['id'],  
                        'url':              job['ref'],
                        'date_posted':      pd.to_datetime(job['releasedDate'], utc=True), 
                        '_company_key':     str(job['company']['name']).strip().lower()
                    }
                    rows.append(data)
                rows_df = pd.DataFrame(rows)
                df = pd.concat([df, rows_df], ignore_index=True)

        # add timestamp
        df['date_scraped'] = pd.Timestamp.now(tz='UTC')
        df['source'] = 'smart_recruiters'
        # remove duplicates
        #   duplicates may occur in instances where we have two slugs with different capitilzation 
        #   within our company slug file.
        df = df.drop_duplicates(subset=['_company_key', 'board_id'], keep='first')
        df = df.drop(columns=['_company_key'])
        return df

class Ashby(Scraper):
    '''Ashby (*ashbyhq.com*) scraper.
    
    Rate limit
    ---
    Ashby does not define a rate limit on their API website, we will use a **.2s** delay.
    '''
    DELAY=0.2
    ATS="ashby"

    def __init__(self, in_dir: str, out_dir: str):
        super().__init__(in_dir, out_dir)

    def fetch(self, slug: str) -> list | int:
        '''Will fetch a companies job listings.
        
        Params:
            slug:
                str - The slug to request.
        
        Returns:
            list | str - A list of all jobs; if an error occurs, the int status code will be returned.
        '''
        res = None
        try:
            # retrieve
            res = self.session.get(f'https://api.ashbyhq.com/posting-api/job-board/{slug}')

            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json['jobs']
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f'------ unknown error occured for value {slug}: {e}')
            return -1

    def process(
            self,
            results: dict, 
        ) -> pd.DataFrame:
        '''Will process a given input of job results.
        
        Params:
            results: 
                dict - Unprocessed scrape results.
        
        Returns:
            pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
            the following columns: [slug, company_name, title, board_id, url, date_posted, 
            date_scraped]
        '''
        df = pd.DataFrame(columns=['slug', 'company_name', 'title', 'board_id', 'url', 'date_posted', '_company_key'])

        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
                rows = []
                for job in jobs:
                    data = {
                        'slug':             slug,
                        'company_name':     None, # not listed in ashby job api results
                        'title':            str(job['title']).strip().lower(), 
                        'board_id':         job['id'],  
                        'url':              job['jobUrl'],
                        'date_posted':      pd.to_datetime(job['publishedAt'], utc=True), 
                        '_company_key':     str(slug).lower()
                    }
                    rows.append(data)
                rows_df = pd.DataFrame(rows)
                df = pd.concat([df, rows_df], ignore_index=True)

        # add timestamp
        df['date_scraped'] = pd.Timestamp.now(tz='UTC')
        df['source'] = 'ashby'
        # remove duplicates
        #   duplicates may occur in instances where we have two slugs with different capitilzation 
        #   within our company slug file.
        df = df.drop_duplicates(subset=['_company_key', 'board_id'], keep='first')
        df = df.drop(columns=['_company_key'])
        return df

class Breezy(Scraper):
    '''Breezy (*breezy.hr*) scraper.
    
    Rate limit
    ---
    Breezy defines an 100-requests/min rate limit, we will use a **0.6s** delay.
    '''
    DELAY=0.6
    ATS="breezy"

    def __init__(self, in_dir: str, out_dir: str):
        super().__init__(in_dir, out_dir)

    def fetch(self, slug: str) -> list | int:
        '''Will fetch a companies job listings.
        
        Params:
            slug:
                str - The slug to request.
        
        Returns:
            list | str - A list of all jobs; if an error occurs, the int status code will be returned.
        '''
        res = None
        try:
            # retrieve
            res = self.session.get(f'https://{slug}.breezy.hr/json')
            
            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f'------ unknown error occured for value {slug}: {e}')
            return -1

    def process(
            self,
            results: dict, 
        ) -> pd.DataFrame:
        '''Will process a given input of job results.
        
        Params:
            results: 
                dict - Unprocessed scrape results.
        
        Returns:
            pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
            the following columns: [slug, company_name, title, board_id, url, date_posted, 
            date_scraped]
        '''
        df = pd.DataFrame(columns=['slug', 'company_name', 'title', 'board_id', 'url', 'date_posted', '_company_key'])

        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
                rows = []
                for job in jobs:
                    data = {
                        'slug':             slug,
                        'company_name':     str(job['company']['name']).strip(),
                        'title':            str(job['name']).strip().lower(), 
                        'board_id':         job['id'],  
                        'url':              job['url'],
                        'date_posted':      pd.to_datetime(job['published_date'], utc=True), 
                        '_company_key':     str(job['company']['name']).strip().lower()
                    }
                    rows.append(data)
                rows_df = pd.DataFrame(rows)
                df = pd.concat([df, rows_df], ignore_index=True)

        # add timestamp
        df['date_scraped'] = pd.Timestamp.now(tz='UTC')
        df['source'] = 'breezy'
        # remove duplicates
        #   duplicates may occur in instances where we have two slugs with different capitilzation 
        #   within our company slug file.
        df = df.drop_duplicates(subset=['_company_key', 'board_id'], keep='first')
        df = df.drop(columns=['_company_key'])
        return df

class Recruitee(Scraper):
    '''Recruitee (*breezy.com*) scraper.
    
    Rate limit
    ---
    Recruitee defines an 1000-requests/min rate limit, we will use a **0.1s** delay.
    '''
    DELAY=0.1
    ATS="recruitee"

    def __init__(self, in_dir: str, out_dir: str):
        super().__init__(in_dir, out_dir)

    def fetch(self, slug: str) -> list | int:
        '''Will fetch a companies job listings.
        
        Params:
            slug:
                str - The slug to request.
        
        Returns:
            list | str - A list of all jobs; if an error occurs, the int status code will be returned.
        '''
        res = None
        try:
            # retrieve
            res = self.session.get(f'https://{slug}.recruitee.com/api/offers/')
            
            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json['offers']
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f'------ unknown error occured for value {slug}: {e}')
            return -1

    def process(
            self,
            results: dict, 
        ) -> pd.DataFrame:
        '''Will process a given input of job results.
        
        Params:
            results: 
                dict - Unprocessed scrape results.
        
        Returns:
            pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
            the following columns: [slug, company_name, title, board_id, url, date_posted, 
            date_scraped]
        '''
        df = pd.DataFrame(columns=['slug', 'company_name', 'title', 'board_id', 'url', 'date_posted', '_company_key'])

        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
                rows = []
                for job in jobs:
                    data = {
                        'slug':             slug,
                        'company_name':     str(job['company_name']).strip(),
                        'title':            str(job['sharing_title']).strip().lower(), 
                        'board_id':         job['id'],  
                        'url':              job['careers_url'],
                        'date_posted':      pd.to_datetime(job['published_at'], utc=True), 
                        '_company_key':     str(job['company_name']).strip().lower()
                    }
                    rows.append(data)
                rows_df = pd.DataFrame(rows)
                df = pd.concat([df, rows_df], ignore_index=True)

        # add timestamp
        df['date_scraped'] = pd.Timestamp.now(tz='UTC')
        df['source'] = 'recruitee'
        # remove duplicates
        #   duplicates may occur in instances where we have two slugs with different capitilzation 
        #   within our company slug file.
        df = df.drop_duplicates(subset=['_company_key', 'board_id'], keep='first')
        df = df.drop(columns=['_company_key'])
        return df

# -------- #

def run_all(in_dir, out_dir, limit):
    '''Run all scrapers concurrently.'''
    original_stdout = sys.stdout
    scrapers = [
        Greenhouse(in_dir, out_dir),
        SmartRecruiters(in_dir, out_dir),
        Ashby(in_dir, out_dir),
        Breezy(in_dir, out_dir),
        Recruitee(in_dir, out_dir)
    ]
    workers = len(scrapers)
    
    print(f"Beginning concurrent scrape for {workers} ATS systems.")
    with open(os.devnull, "w") as f, redirect_stdout(f): # remove prints
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(scraper.run, limit): scraper.ATS
                for scraper in scrapers
            }

            for future in as_completed(futures):
                ats = futures[future]
                try:
                    res = future.result()
                    n_jobs = len(res)
                    if n_jobs > 0:
                        print(f"\033[92m{ats} scrape complete with {n_jobs} total jobs found.\033[0m", file=original_stdout)
                    else:
                        print(f"\033[91m{ats} scrape complete with 0 total jobs found.\033[0m", file=original_stdout)
                except Exception as exc:
                    print(f"\033[91m{ats} scrape failed with error: {exc}", file=original_stdout)

    print("-"*103)
    print("all scrapers complete.")

def main(ats, in_dir, out_dir, limit):
    scraper = None

    match ats:
        case 'all':
            run_all(in_dir, out_dir, limit)
            return
        case 'greenhouse':
            scraper = Greenhouse(in_dir, out_dir)
        case 'smartrecruiters':
            scraper = SmartRecruiters(in_dir, out_dir)
        case 'ashby':
            scraper = Ashby(in_dir, out_dir)
        case 'breezy':
            scraper = Breezy(in_dir, out_dir)
        case 'recruitee':
            scraper = Recruitee(in_dir, out_dir)
        case _:
            print('Invalid ATS system.')
            return

    scraper.run(limit)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Fetch job postings for an ATS system.")

    parser.add_argument('ats', help="Use 'all' for all ATS, or use single ATS names. Ex: greenhouse")
    parser.add_argument('--in-dir', help='Directory with ATS company name CSVs. Ex: greenhouse_companies.csv.')
    parser.add_argument('--out-dir', help='Directory where scapers will output job CSVs. Ex: greenhouse_jobs.csv.')
    parser.add_argument('--limit', type=int, default=-1, help='Maximum companies to scrape. -1 for all companies. Default=-1')

    args = parser.parse_args()

    main(args.ats, args.in_dir, args.out_dir, args.limit)

# TODO Claude evaluation:
# Your concurrency design is sound. Each scraper gets one thread and runs its own sequential loop with its own requests.Session, so the per-site rate limits still hold and the threads share nothing they write to. The red flags are in what happens around those threads.

# Concurrency-related

# No request timeouts. None of the session.get(...) calls pass timeout= (for example scrapersv2.py:180), and requests doesn't set one by default. If one connection hangs, that thread blocks forever, and ThreadPoolExecutor.__exit__ then waits on it forever. This is the biggest problem.
# redirect_stdout affects the whole program (scrapersv2.py:624). It replaces sys.stdout for every thread, not just the workers. It happens to work because you print with file=original_stdout, but it also hides your ------ unknown error messages, so failures go unseen. A verbose flag on each scraper would be cleaner.
# Ctrl+C can't stop it. The executor's threads aren't daemon threads, and shutting it down waits for them to finish. Interrupting a full run just hangs until every scraper is done. You'd need a threading.Event that the get_jobs loop checks, plus executor.shutdown(cancel_futures=True).
# One missing CSV stops the whole run. The scrapers are built at scrapersv2.py:614-620, outside any try. If one *_companies.csv is missing, or --in-dir is left out (it defaults to None, so os.path.join raises an error), nothing runs. It also assumes out_dir already exists.
# Error handling
# 5. Rate-limit failures show up as -1. When the Retry adapter uses up its retries on 429 or 5xx responses, requests raises RetryError, not HTTPError. Those failures land in the generic except and return -1 ("unknown") instead of the status code. With stdout redirected, the message about it is hidden too.

# Smaller issues

# Calling pd.concat inside the loop in every process gets slower as results grow (quadratic) and raises a FutureWarning when concatenating onto the empty starting frame. Collect all the rows first and build the DataFrame once.
# INVALID and SCRAPE_TIME are only set in get_jobs. Calling get_scrape_time() before a run raises AttributeError.
# The base fetch() and process() stubs are missing self.
# defaultdict() with no default function behaves exactly like a plain {}.
# The Recruitee docstring says "breezy.com".
# The same try/except is copied in five fetch methods. A shared _get_json helper on Scraper would replace them.
# I've put fixes for all of these, plus a way to test them, in the plan below.