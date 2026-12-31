import pytest
import threading
import pandas as pd
import json
from scrapers.base import Scraper

### PATCHES

FAKE_JOBS = {
        "acme-corp": [
            {"id": 101, "slug": "acme-corp", "title": "Data Analyst"},
        ],
        "globex": [
            {"id": 201, "slug": "globex", "title": "Junior Data Scientist"},
            {"id": 202, "slug": "globex", "title": "ML Engineer"},
            {"id": 203, "slug": "globex", "title": "Analytics Intern"},
        ],
        "GLOBEX": [
            {"id": 201, "slug": "globex", "title": "Junior Data Scientist"},
            {"id": 202, "slug": "globex", "title": "ML Engineer"},
            {"id": 203, "slug": "globex", "title": "Analytics Intern"},
        ],
        "initech": 404,  # HTTP status code returned instead of jobs
        "umbrella-co": json.JSONDecodeError(
            "Expecting value: malformed response body", "<html>oops", 0
        ),
        "apple": [] # empty list
}

FAKE_COMPANIES = pd.DataFrame([
    {"id": 1, "slug": "acme-corp"},
    {"id": 2, "slug": "globex"},
    {"id": 3, "slug": "initech"},
    {"id": 4, "slug": "umbrella-co"},
    {"id": 5, "slug": "apple"},
    {"id": 6, "slug": "GLOBEX"}
])

FAKE_UNPROCESSED_JOBS = {
    'acme-corp': [
        {'id': 101, 'slug': 'acme-corp', 'title': 'Data Analyst'}
    ],
    'globex': [
        {'id': 201, 'slug': 'globex', 'title': 'Junior Data Scientist'},
        {'id': 202, 'slug': 'globex', 'title': 'ML Engineer'},
        {'id': 203, 'slug': 'globex', 'title': 'Analytics Intern'}
    ]
}

FAKE_JOB_DETAILS = {
    101: {
        "description": "Data Analyst job at NYU. Pays an OK amount of money.",
        "salary": 65_000,
        "years_experience": 1,
    },
    201: {
        "description": "Junior Data Scientist at Globex. Build models on customer data using Python and SQL.",
        "salary": 90_000,
        "years_experience": 0,
    },
    202: {
        "description": "ML Engineer at Globex. Deploy and monitor models in production with PyTorch and AWS.",
        "salary": 130_000,
        "years_experience": 3,
    },
    203: {
        "description": "Analytics Intern at Globex. Summer internship, unpaid or stipend varies.",
        "salary": None,
        "years_experience": None,
    },
}

class FakeScraper(Scraper):
    def __init__(self, JOBS):
        super().__init__(
            ATS="FAKE",
            DELAY=0
        )

        self.ID_COUNTER = 1

    def _fetch_company_job(self, slug):
        """Do nothing with the slug, give a response."""
        res = FAKE_JOBS[slug]

        return res

    def _fetch_job_detail(self, job_id):
        """TODO"""
        pass

    def _process_job(self, job):
        return {
            "board_id": job["id"],
            "_company_key": job["slug"],
            "slug": job["slug"],
            "title": job["title"]
        }

    def _process_detail(self):
        "TODO"
        pass

@pytest.fixture
def fake():
    """Provides a FakeScraper instance and cleans up after each test."""
    fake = FakeScraper(FAKE_JOBS)

    yield fake

def test_abstract_method_error():
    with pytest.raises(TypeError):
        base = Scraper()

def test_get_company_jobs(fake):
    res, history = fake._get_company_jobs(FAKE_COMPANIES)

    assert set(res.keys()) == {"apple", "acme-corp", "globex", "GLOBEX"}
    assert len(res["globex"]) == 3
    assert history["invalid"] == {"initech", "umbrella-co"}
    assert history["n_valid_slugs"] == 4
    assert history["n_total_jobs"] == 7
   
def test_process_company_jobs(fake):
    res = fake._process_company_jobs(FAKE_UNPROCESSED_JOBS)
    first_row = dict(res.iloc[0])

    assert len(res) == 4
    assert first_row["board_id"] == 101 and first_row["source"] == "FAKE"

def test_scrape_from_slugs(fake):
    res, history = fake.scrape_from_slugs(FAKE_COMPANIES)
    first_row = dict(res.iloc[0])

    assert history["invalid"] == {"initech", "umbrella-co"}
    assert history["n_valid_slugs"] == 4
    assert history["n_valid_jobs"] == 4
    assert history["n_total_jobs"] == 7

    assert set(res["slug"].unique()) == {"acme-corp", "globex"}
    assert res["date_scraped"].notna().all()
    assert (res["source"] == "FAKE").all()

    assert first_row["board_id"] == 101
    assert first_row["slug"] == "acme-corp"

@pytest.mark.xfail(reason="not implemented", strict=True)
def test_get_job_details(fake):
    res, history = fake._get_job_details(FAKE_JOBS)

    assert isinstance(res, pd.DataFrame)
    # okay, what would an implemented get_job_details do?
    #   it would get some type of json result of new job details

@pytest.mark.xfail(reason="not implemented", strict=True)
def test_process_job_details(fake):
    res, history = fake._get_job_details(FAKE_JOBS)

    assert isinstance(res, pd.DataFrame)

@pytest.mark.xfail(reason="not implemented", strict=True)
def test_scrape_from_jobs(fake):
    res, history = fake.scrape_from_jobs(FAKE_JOBS)

    assert isinstance(res, pd.DataFrame)
