import pytest
import threading
import pandas as pd

from scrapers.base import Scraper

class FakeScraper(Scraper):
    ATS = "Fake"
    DELAY = 0

    def __init__(self, slugs, responses, stop_event=None):
        self.df = pd.DataFrame({"slug": slugs})
        self.responses = responses
        self.stop_event = stop_event or threading.Event()

    def fetch(self, slug):
        return self.responses[slug]

    def process(self, results):
        return pd.DataFrame([
            {"slug": s, "n": len(r)} 
            for s, r in results.items() 
            if isinstance(r, list)
        ])

@pytest.fixture
def fake():
    return FakeScraper(["a", "b", "bad"], {"a": [1, 2], "b": [], "bad": 404})

def test_cannot_instantiate_base():
    with pytest.raises(TypeError):
        Scraper(companies=pd.DataFrame({"slug": ["one", "two", "baloney"]}, stop_event=None))

def test_can_instantiate_child_proper(fake):
    fake

def test_cannot_instantiate_child_missing_abstract():
    class Incomplete(Scraper):
        def fetch(self):
            return []
        # no process
    
    with pytest.raises(TypeError):
        Incomplete(companies=pd.DataFrame({"slug": ["one", "two", "baloney"]}, stop_event=None))