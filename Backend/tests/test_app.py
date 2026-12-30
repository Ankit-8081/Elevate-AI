"""Run from the Backend folder:  python -m unittest discover tests

No database, network or API keys needed: the database is faked.
"""
import os
import sys
import unittest
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

# fake settings, set before the app loads so a real .env is never used
os.environ.update(SECRET_KEY="test" * 10, GOOGLE_API_KEY="x", GROQ_API_KEY="x", TAVILY_API_KEY="x",
                  DATABASE_URL="postgresql://nobody@localhost:1/none", CLOUDINARY_URL="")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db

db.get_db = MagicMock()

from fastapi import HTTPException
from pydantic import ValidationError

import auth
import code_runner
import main
import web_scraping


class Accounts(unittest.TestCase):
    def test_password_length(self):
        for bad in ("short", "x" * 73):
            with self.assertRaises(ValidationError):
                auth.SignupRequest(name="A", linkedin="", email="a@b.com", password=bad)
        auth.SignupRequest(name="A", linkedin="", email="a@b.com", password="long enough")

    def test_login_ends_when_password_changes(self):
        real = auth.get_db
        auth.get_db = MagicMock()
        self.addCleanup(setattr, auth, "get_db", real)
        row = auth.get_db.return_value.cursor.return_value.fetchone
        token = auth.create_token("a@b.com", "old-hash")
        row.return_value = {"password": "old-hash"}
        self.assertEqual(auth.verify_token(token), "a@b.com")
        row.return_value = {"password": "new-hash"}
        with self.assertRaises(HTTPException):
            auth.verify_token(token)

    def test_rate_limit(self):
        auth.rate_limit("test-key", 1)
        with self.assertRaises(HTTPException) as caught:
            auth.rate_limit("test-key", 1)
        self.assertEqual(caught.exception.status_code, 429)


class SharedData(unittest.TestCase):
    def test_broken_roadmap_is_ignored(self):
        for bad in ("not json", "5", '[{"title": "t", "skills": 3}]', None):
            self.assertEqual(auth.load_roadmap(bad), [])

    def test_tags(self):
        self.assertEqual(main.parse_tags('["a"]'), ["a"])
        self.assertIsNone(main.parse_tags('{"a": 1}'))
        self.assertIsNone(main.parse_tags("[1]"))

    def test_cache(self):
        build = MagicMock(side_effect=[1, 2])
        self.assertEqual(main.cached("t", 60, build), 1)
        self.assertEqual(main.cached("t", 60, build), 1)
        self.assertEqual(main.cached("t", 0, build), 2)


class Features(unittest.TestCase):
    def test_skill_match_uses_whole_words(self):
        found = web_scraping.matched_skills(["C", "C++", "Java", "Node.js"], "c++, JavaScript and node.js")
        self.assertEqual(found, ["C++", "Node.js"])

    def test_streak_day_changes_at_midnight_in_india(self):
        def day(hour, minute):
            return auth.today_ist(datetime(2026, 1, 1, hour, minute, tzinfo=timezone.utc))
        self.assertEqual(day(18, 29), date(2026, 1, 1))
        self.assertEqual(day(18, 30), date(2026, 1, 2))

    def test_internship_titles(self):
        for title in ("Software Intern", "ML Internship", "Graduate Trainee"):
            self.assertTrue(web_scraping.INTERN_TITLE.search(title), title)
        for title in ("Internal Tools Engineer", "International Sales Manager"):
            self.assertFalse(web_scraping.INTERN_TITLE.search(title), title)

    def test_interview_run_needs_your_own_interview(self):
        with self.assertRaises(HTTPException) as caught:
            code_runner.check_limits("a@b.com", "no-such-session")
        self.assertEqual(caught.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
