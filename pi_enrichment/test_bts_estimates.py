from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from bts_estimates import BtsEstimator, local_departure
from flight_feed import FlightFeed


class EstimatesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        zones = self.root / "airportzones"
        history = self.root / "bts"
        zones.mkdir()
        history.mkdir()
        zgen, hgen = "a" * 32, "b" * 32
        (zones / zgen).mkdir()
        (history / hgen).mkdir()
        with closing(sqlite3.connect(zones / zgen / "data.sqlite3")) as conn:
            conn.execute("CREATE TABLE zones(icao TEXT, iata TEXT, timezone TEXT)")
            conn.execute("INSERT INTO zones VALUES ('KORD','ORD','America/Chicago')")
            conn.commit()
        (zones / "active.json").write_text(json.dumps({"schema_version": 2, "generation": zgen}))
        with closing(sqlite3.connect(history / hgen / "data.sqlite3")) as conn:
            conn.execute("""CREATE TABLE flights(flight_date TEXT,carrier TEXT,flight_number TEXT,
                origin_iata TEXT,destination_iata TEXT,scheduled_departure_local TEXT,
                scheduled_minutes INTEGER,cancelled INTEGER,diverted INTEGER)""")
            for day in ("2026-11-05", "2026-11-12", "2026-11-19"):
                conn.execute("INSERT INTO flights VALUES (?,?,?,?,?,?,?,?,?)",
                    (day, "UA", "123", "ORD", "DEN", "0800", 120, 0, 0))
                conn.execute("INSERT INTO flights VALUES (?,?,?,?,?,?,?,?,?)",
                    (day, "UA", "123", "ORD", "IAH", "1800", 150, 0, 0))
            conn.commit()
        (history / "2026-11.json").write_text(json.dumps(
            {"schema_version": 2, "generation": hgen, "month": "2026-11"}))
        self.carriers = sqlite3.connect(":memory:")
        self.addCleanup(self.carriers.close)
        self.carriers.execute("CREATE TABLE airlines(icao TEXT, iata TEXT, code TEXT)")
        self.carriers.execute("INSERT INTO airlines VALUES ('UAL','UA','UAL')")
        self.routes = SimpleNamespace(conn=self.carriers)

    def stamp(self, value):
        return datetime.fromisoformat(value).timestamp()

    def test_time_windows_and_ambiguity(self):
        for at, dest in (("2026-12-31T14:30:00+00:00", "DEN"),
                         ("2027-01-01T00:30:00+00:00", "IAH")):
            estimator = BtsEstimator(self.root, self.routes, self.stamp(at))
            try:
                result = estimator.resolve("UAL123")
                self.assertEqual(result["destination"], dest)
                self.assertFalse(result["flight_instance_verified"])
                self.assertEqual(result["historical_samples"], 3)
            finally:
                estimator.close()
        estimator = BtsEstimator(self.root, self.routes, self.stamp("2026-12-31T14:30:00+00:00"))
        try:
            self.carriers.execute("INSERT INTO airlines VALUES ('OTHER','UA','OTHER')")
            self.assertIsNone(estimator.resolve("UAL123"))
        finally:
            estimator.close()

    def test_dst_and_midnight(self):
        zone = ZoneInfo("America/Chicago")
        self.assertIsNone(local_departure(date(2026, 11, 1), "0130", zone))
        self.assertIsNone(local_departure(date(2026, 3, 8), "0230", zone))
        self.assertEqual(local_departure(date(2026, 12, 31), "2400", zone).hour, 6)

    def test_conflicting_routes_are_unknown(self):
        path = self.root / "bts" / ("b" * 32) / "data.sqlite3"
        with closing(sqlite3.connect(path)) as conn:
            for day in ("2026-11-05", "2026-11-12", "2026-11-19"):
                conn.execute("INSERT INTO flights VALUES (?,?,?,?,?,?,?,?,?)",
                    (day, "UA", "123", "ORD", "IAH", "0800", 120, 0, 0))
            conn.commit()
        estimator = BtsEstimator(self.root, self.routes, self.stamp("2026-12-31T14:30:00+00:00"))
        try:
            self.assertIsNone(estimator.resolve("UAL123"))
        finally:
            estimator.close()

    def test_feed_projection(self):
        at = self.stamp("2026-12-31T14:30:00+00:00")
        snapshot = self.root / "aircraft.json"
        snapshot.write_text(json.dumps({"now": at, "aircraft": [
            {"hex": "ABC123", "flight": "UAL123", "lat": 40, "lon": -90, "seen": 0, "seen_pos": 0}]}))
        routes = self.routes
        class Store:
            def get_aircraft(self, _): return {}
        class Routes:
            @contextmanager
            def session(self):
                yield routes
        feed = FlightFeed(Store(), snapshot, clock=lambda: at, bts_dir=self.root, route_store=Routes())
        flight = feed.flights()["flights"][0]
        self.assertEqual(flight["estimated_route"]["destination"], "DEN")
        self.assertEqual(flight["destination"], "DEN")


if __name__ == "__main__":
    unittest.main()
