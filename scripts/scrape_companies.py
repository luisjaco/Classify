# setup
import requests
import pandas as pd
from collections import defaultdict
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import time
import threading # for save exits
import json

# -------- #
# COMMAND - FROM ROOT

# python ./scripts/scrape_companies.py all --in-dir ./data/companies --out-dir ./data/jobs
# python ./scripts/scrape_companies.py all --in-dir ./data/companies --out-dir ./data/jobs --limit 5
# -------- #

class Scraper():
    '''Base scraper class.'''
    def __init__(self, in_dir: str, out_dir: str, stop_event: threading.Event | None = None):
            '''Intialize a scraper instance.

            Params:
                in_dir: 
                    str - Filepath to a company-data csv for the corresponding ATS system.
    
                out_dir:
                    str - Filepath to desired results location.
            '''
            ## directory check
            if not os.path.exists(in_dir): raise FileNotFoundError("\"in_dir\" not found.")
            if not os.path.exists(out_dir): raise FileNotFoundError("\"out_dir\" not found.")

            self.stop_event = stop_event or threading.Event()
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
            limit: int= -1,
            verbose: bool=True,
        ) -> dict:
        '''Scrape platform for jobs using the defined inputs. Override function if not using slug 
        format.

        Params:
            limit:
                int=-1 - Limit of companies to check. -1 to search all possible companies.
            verbose:
                bool=True - Whether or not to print output
        Returns:
            dict - A dictionary of results. results[company_identifier] = job list | error code
        '''
        # honor verbose
        vprint = print if verbose else lambda *args, **kwargs : None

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
        vprint('id   slug                                               response           total/error')
        for slug in self.df.slug:
            if i == limit or self.stop_event.is_set(): break
            # - fetch
            res = self.fetch(slug) # should return a list of jobs, or an int with an error code

            # - validate
            if isinstance(res, list):
                valid += 1
                if len(res) > 0:
                    has_jobs += 1
                    total_jobs += len(res)
                vprint(f"{i:<4} {self._truncate(slug, 40):<40}           \033[92mvalid\033[0m              {len(res)}")
            else:
                self.INVALID.add(slug)
                vprint(f"{i:<4} {self._truncate(slug, 40):<40}           \033[91minvalid            [{res}]\033[0m")

            # - update
            results[slug] = res
            i += 1

            # respect rate limit
            time.sleep(self.DELAY) # inherited from child
        end_time = time.time()

        self.SCRAPE_TIME = end_time - start_time

        # --- print stats
        vprint('-'*103)
        if i > 0:
            vprint(f'''{self.ATS} scrape results:
    scraping time:        {end_time-start_time:.1f}s ({(end_time-start_time) / 60:.2f}m)
    scraped slugs:        {i}
    total jobs:           {total_jobs}
    -
    valid slugs:          {valid} ({(valid/i)*100:.1f}%)
    valid with jobs:      {has_jobs} 
    invalid:              {len(self.INVALID)} ({(len(self.INVALID)/i)*100:.1f}%)
''')
        else:
            vprint('no jobs scraped.')

        return results

    def process() -> pd.DataFrame:
        # process jobs into a single-row format.
        raise NotImplementedError

    def run(
            self,
            limit: int=-1,
            verbose: bool=True,
        ) -> pd.DataFrame:
        '''Will perform the entire scraping and processing loop. Saves results to *self.out_dir*.
        
        Params:
            limit:
                int=-1 - Limit of company slugs to check. -1 to search all possible slugs.
            verbose:
                bool=True - Whether or not to print output
        Returns:
                    pd.DataFrame - DataFrame containing processed scrape information. DataFrame will contain
                    the following columns: [slug, company_name, title, board_id, url, date_posted, 
                    date_scraped]
        '''
        # honor verbose
        vprint = print if verbose else lambda *args, **kwargs : None
        unprocessed = self.get_jobs(limit, verbose)
        processed = self.process(unprocessed)

        # save as csv
        vprint(f'saving results to "{self.csv_out}"')
        processed.to_csv(self.csv_out, index_label='id')
        vprint(f'results saved to "{self.csv_out}"')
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

        ### Documentation:
            https://docs.greenhouse.io/job-board.html#introduction
            
    '''
    DELAY=0.2 
    ATS='greenhouse'

    def __init__(self, in_dir: str, out_dir: str, stop_event: threading.Event | None = None):
        super().__init__(in_dir, out_dir, stop_event)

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
            res = self.session.get(f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs', timeout=10)

            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json['jobs']
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f"-{self.ATS}- error occured (code: {res.status_code}) for value {slug}: {e}")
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
        rows = []
        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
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

        df = pd.DataFrame(rows)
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

    Documentation:
    ---
        https://developers.smartrecruiters.com/docs/the-smartrecruiters-platform
    '''
    DELAY=0.1
    ATS="smartrecruiters"

    def __init__(self, in_dir: str, out_dir: str, stop_event: threading.Event | None = None):
        super().__init__(in_dir, out_dir, stop_event)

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
                        }, 
                    timeout=10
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
            print(f"-{self.ATS}- error occured (code: {res.status_code}) for value {slug}: {e}")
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
        rows = []    
        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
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

        df = pd.DataFrame(rows)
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
    
    Rate limit:
    ---
        Ashby does not define a rate limit on their API website, we will use a **.2s** delay.

    Documentation:
    ---
        https://developers.ashbyhq.com/docs/public-job-posting-api
    '''
    DELAY=0.2
    ATS="ashby"

    def __init__(self, in_dir: str, out_dir: str, stop_event: threading.Event | None = None):
        super().__init__(in_dir, out_dir, stop_event)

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
            res = self.session.get(f'https://api.ashbyhq.com/posting-api/job-board/{slug}', timeout=10)

            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json['jobs']
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f"-{self.ATS}- error occured (code: {res.status_code}) for value {slug}: {e}")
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
        rows = []
        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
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

        df = pd.DataFrame(rows)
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
    
    Rate limit:
    ---
    Breezy defines an 100-requests/min rate limit, we will use a **0.6s** delay.

    Documentation:
    ---
    https://developer.breezy.hr/reference/overview
    This API interface actually does not allow unauthenticated requests. We use a "hacky" method 
    based on the websites themselves. This may or may not be removed in the future.
    '''
    DELAY=0.6
    ATS="breezy"

    def __init__(self, in_dir: str, out_dir: str, stop_event: threading.Event | None = None):
        super().__init__(in_dir, out_dir, stop_event)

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
            res = self.session.get(f'https://{slug}.breezy.hr/json', timeout=10)
            
            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f"-{self.ATS}- error occured (code: {res.status_code}) for value {slug}: {e}")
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
        rows = []
        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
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

        df = pd.DataFrame(rows)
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
    '''Recruitee (*recruitee.com*) scraper.
    
    Rate limit
    ---
    Recruitee defines an 1000-requests/min rate limit, we will use a **0.1s** delay.

    Documentation:
    ---
    https://docs.recruitee.com/reference/quickstart
    Like Breezy, we use a "hacky" method, which may or may not be removed in the future.
    '''
    DELAY=0.1
    ATS="recruitee"

    def __init__(self, in_dir: str, out_dir: str, stop_event: threading.Event | None = None):
        super().__init__(in_dir, out_dir, stop_event)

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
            res = self.session.get(f'https://{slug}.recruitee.com/api/offers/', timeout=10)
            
            # detect error
            res.raise_for_status()

            # return jobs
            res_json = res.json()
            return res_json['offers']
        except requests.exceptions.HTTPError as e:
            return res.status_code
        except Exception as e:
            print(f"-{self.ATS}- error occured (code: {res.status_code}) for value {slug}: {e}")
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
        rows = []
        # iterate through all slugs, and extract information from all valid job listings
        for slug in results.keys():
            jobs = results[slug]
            # process jobs
            if isinstance(jobs, list) and len(jobs) > 0:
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

        df = pd.DataFrame(rows)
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
    stop_event = threading.Event()

    try:
        scrapers = [
            cls(in_dir, out_dir, stop_event) 
            for cls in (Greenhouse, SmartRecruiters, Ashby, Breezy, Recruitee)
        ]
    except Exception as e:
        print(f"exception occured when creating scraper classes: {e}")
        return

    history = {
        s.ATS: {
            "success": False,
            "time_s": -1,
            "total_jobs": -1
        }
        for s in scrapers
    }
    total_jobs = 0

    def handle(future):
        ats = futures[future]
        try:
            ats_time = time.time()
            res = future.result()
            n_jobs = len(res)
            print(f"\033[92m{ats} scrape complete: {n_jobs} jobs.\033[0m")
            history[ats]["success"] = True
            history[ats]["time_s"] = round(ats_time - start_time, 2)
            history[ats]["total_jobs"] = n_jobs
            total_jobs += n_jobs
        except Exception as exc:
            print(f"\033[91m{ats} scrape failed: {exc}")
        handled.add(future)

    start_time = time.time()
    executor = ThreadPoolExecutor(max_workers=len(scrapers))
    print(f"Beginning concurrent scrape for {len(scrapers)} ATS systems.")
    futures = {executor.submit(s.run, limit, False): s.ATS for s in scrapers}
    
    handled = set()
    interrupted = False
    try:
        for future in as_completed(futures):
            handle(future)

    except KeyboardInterrupt:
        print("\nCtrl+C received, stopping scrapers...")
        stop_event.set()
        interrupted = True
        for future in as_completed(set(futures) - handled):
            handle(future)
    finally:
        executor.shutdown(wait=True, cancel_futures=True)

    end_time = time.time()
    history['total_time_s'] = round(end_time - start_time, 2)
    history['timestamp'] = time.strftime("%Y-%m-%d_%H-%M-%S")
    history['total_jobs'] = total_jobs

    logfile = os.path.join(out_dir, "log.txt")
    with open(logfile, "w") as f:
        f.write(json.dumps(history, indent=4))

    print("-"*103)
    print("stopped early." if interrupted else "all scrapers complete.")
    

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


# TODO includeCompensation param in Ashby
# TODO add more details in scraping for breezy, recruitee + other scrapers.