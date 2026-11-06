import importlib
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from flask_session import Session
from icalendar import Calendar
from requests.exceptions import Timeout

from pycin.pycin import Query
from pycinwa.models.models import Cinema, Event, Movie


class TestBaseline(unittest.TestCase):
    """Characterize the inherited application, not the target contract."""

    @classmethod
    def setUpClass(cls):
        cls.storage = tempfile.TemporaryDirectory()
        cls.previously_imported = "app" in sys.modules
        previous_directory = os.getcwd()
        try:
            os.chdir(cls.storage.name)
            cls.app = importlib.import_module("app").app
        finally:
            os.chdir(previous_directory)
        cls.previous_testing = cls.app.config["TESTING"]
        cls.previous_upload_folder = cls.app.config["UPLOAD_FOLDER"]
        cls.previous_session_interface = cls.app.session_interface
        cls.previous_session_file_dir = cls.app.config.get("SESSION_FILE_DIR")
        cls.app.config["TESTING"] = True
        cls.app.config["UPLOAD_FOLDER"] = cls.storage.name
        cls.app.config["SESSION_FILE_DIR"] = os.path.join(cls.storage.name,
                                                       "sessions")
        Session(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.app.config["TESTING"] = cls.previous_testing
        cls.app.config["UPLOAD_FOLDER"] = cls.previous_upload_folder
        cls.app.session_interface = cls.previous_session_interface
        if cls.previous_session_file_dir is None:
            cls.app.config.pop("SESSION_FILE_DIR", None)
        else:
            cls.app.config["SESSION_FILE_DIR"] = cls.previous_session_file_dir
        if not cls.previously_imported:
            sys.modules.pop("app", None)
        cls.storage.cleanup()

    def setUp(self):
        self.client = self.app.test_client()
        self.event = Event(
            "event-1", "https://example.invalid/booking",
            Movie("movie-1", "Baseline Movie", 90, None, None, ()),
            datetime(2026, 11, 7, 18, 0),
            Cinema("cinema-1", "Baseline Cinema"), False, (),
        )
        self.assertEqual(self.client.get("/").status_code, 302)

    def search(self):
        with patch("pycinwa.main.route.fetch_events",
                   return_value=Query([self.event])):
            return self.client.get("/main/")

    def test_search_filters_and_movie_page(self):
        with patch("pycinwa.main.route.fetch_events",
                   side_effect=lambda dates: Query([self.event])):
            result = self.client.get(
                "/main/?date=2026-11-07&title=baseline"
                "&max_length=90&cinemas=cinema-1"
            )
            self.assertEqual(result.status_code, 200)
            self.assertIn(b"Baseline Movie", result.data)
            empty = self.client.get("/main/?title=not-present")
            self.assertEqual(empty.status_code, 200)
            with self.client.session_transaction() as state:
                self.assertEqual(state["fetched"], [])
        with patch("pycin.fetch_events", return_value=Query([self.event])):
            movies = self.client.get("/movies/")
            self.assertEqual(movies.status_code, 200)
            self.assertIn(b"Baseline Movie", movies.data)

    def test_watchlist_export_remove_and_reset(self):
        self.assertEqual(self.search().status_code, 200)
        self.assertEqual(self.client.get(
            "/main/api/add-to-watchlist/event-1").status_code, 302)
        page = self.client.get("/watchlist/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Baseline Movie", page.data)
        with self.client.post("/watchlist/export") as response:
            self.assertEqual(response.status_code, 200)
            events = Calendar.from_ical(response.data).walk("VEVENT")
            self.assertEqual(len(events), 1)
            self.assertEqual(str(events[0]["SUMMARY"]), "Baseline Movie")
            self.assertEqual(events[0].decoded("DTSTART"), self.event.date)
            self.assertEqual(events[0].decoded("DTEND"),
                             datetime(2026, 11, 7, 19, 30))
        self.assertEqual(self.client.get(
            "/main/api/remove-from-watchlist/event-1").status_code, 302)
        self.assertEqual(self.client.post("/watchlist/reset").status_code, 302)
        with self.client.session_transaction() as state:
            self.assertEqual(state["watchlist"], [])
        with self.client.post("/watchlist/export") as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(Calendar.from_ical(response.data).walk("VEVENT"), [])

    def test_unknown_screening_preserves_list_and_can_be_corrected(self):
        self.search()
        self.client.get("/main/api/add-to-watchlist/event-1")
        for operation in ("add-to-watchlist", "remove-from-watchlist"):
            result = self.client.get("/main/api/" + operation + "/unknown")
            self.assertEqual(result.status_code, 302)
            self.assertIn("/error/", result.location)
            self.assertEqual(self.client.get(result.location).status_code, 200)
            with self.client.session_transaction() as state:
                self.assertEqual([event.id for event in state["watchlist"]],
                                 ["event-1"])
        self.client.get("/main/api/remove-from-watchlist/event-1")
        self.client.get("/main/api/add-to-watchlist/event-1")
        with self.client.session_transaction() as state:
            self.assertEqual([event.id for event in state["watchlist"]],
                             ["event-1"])

    def test_missing_initialization_raises_key_error(self):
        fresh_client = self.app.test_client()
        with self.assertRaises(KeyError):
            fresh_client.get("/main/api/add-to-watchlist/event-1")
        with patch("pycinwa.main.route.fetch_events",
                   return_value=Query([self.event])):
            with self.assertRaises(KeyError):
                fresh_client.get("/main/")

    def test_invalid_filters_raise_value_error(self):
        with self.assertRaises(ValueError):
            self.client.get("/main/?date=invalid")
        with patch("pycinwa.main.route.fetch_events",
                   return_value=Query([self.event])):
            with self.assertRaises(ValueError):
                self.client.get("/main/?max_length=invalid")

    def test_upstream_timeout_propagates_but_saved_list_is_readable(self):
        self.search()
        self.client.get("/main/api/add-to-watchlist/event-1")
        with patch("pycinwa.main.route.fetch_events",
                   side_effect=Timeout("controlled baseline timeout")):
            with self.assertRaises(Timeout):
                self.client.get("/main/")
        self.assertEqual(self.client.get("/watchlist/").status_code, 200)
        with self.client.post("/watchlist/export") as response:
            self.assertEqual(len(Calendar.from_ical(response.data).walk("VEVENT")),
                             1)

    def test_not_found_redirects_to_http_200_error_page(self):
        response = self.client.get("/not-a-route")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/error/", response.location)
        self.assertEqual(self.client.get(response.location).status_code, 200)

    def test_duplicates_and_export_uid_changes_are_current_behavior(self):
        self.search()
        for _ in range(2):
            self.client.get("/main/api/add-to-watchlist/event-1")
        with self.client.session_transaction() as state:
            self.assertEqual(len(state["watchlist"]), 2)
        identifiers = []
        for _ in range(2):
            with self.client.post("/watchlist/export") as response:
                events = Calendar.from_ical(response.data).walk("VEVENT")
                self.assertEqual(len(events), 2)
                identifiers.append(str(events[0]["UID"]))
        self.assertNotEqual(identifiers[0], identifiers[1])
