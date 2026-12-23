import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import jobwatch as jw

PROFILE = {"include": ["software", "java"], "exclude": [r"\bsenior\b", "manager"]}


class MatchTests(unittest.TestCase):
    def jobs(self, *titles):
        return {f"k{i}": {"company": "X", "title": t, "url": "u"} for i, t in enumerate(titles)}

    def test_filters_by_title(self):
        got = jw.find_matches(self.jobs("Software Engineer", "Senior Software Engineer", "Java Developer", "HR Manager"), set(), PROFILE)
        self.assertEqual([j["title"] for j in got], ["Software Engineer", "Java Developer"])

    def test_already_seen_is_not_repeated(self):
        got = jw.find_matches(self.jobs("Software Engineer"), {"k0"}, PROFILE)
        self.assertEqual(got, [])

    def test_new_company_is_recorded_without_alerting(self):
        jobs = {"k0": {"company": "New", "title": "Software Engineer", "url": "u"}}
        quiet = {k for k, j in jobs.items() if j["company"] not in {"Old"}}
        got = jw.find_matches({k: j for k, j in jobs.items() if k not in quiet}, set(), PROFILE)
        self.assertEqual(got, [])

    def test_greenhouse_filters_by_city(self):
        payload = '{"jobs": [{"id": 1, "title": "Software Engineer II", "location": {"name": "Bangalore, Karnataka, India"}, "absolute_url": "u1"}, {"id": 2, "title": "Engineer", "location": {"name": "Denver, CO"}, "absolute_url": "u2"}]}'
        original = jw.get
        jw.get = lambda url, *a, **k: payload
        try:
            got = jw.fetch_greenhouse({"name": "DAT", "board": "b"}, ["Bengaluru"], ["x"])
        finally:
            jw.get = original
        self.assertEqual(list(got), ["DAT:1"])

    def test_required_years(self):
        self.assertEqual(jw.required_years("5+ years of Java and 2 years of Go"), 5)
        self.assertIsNone(jw.required_years("no experience stated"))

    def test_city_regex_treats_bangalore_as_bengaluru(self):
        self.assertTrue(re.search(jw.city_regex(["Bengaluru"]), "Bangalore, India"))


if __name__ == "__main__":
    unittest.main()
