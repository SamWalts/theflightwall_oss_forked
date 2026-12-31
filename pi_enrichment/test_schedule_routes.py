import csv
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest

from flight_feed import FlightFeed
from schedule_routes import FIELDS, ScheduleSession, import_csv, timestamp


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv = self.root / 'schedule.csv'
        self.db = self.root / 'schedule.sqlite3'

    def write(self, rows):
        with self.csv.open('w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(FIELDS)
            writer.writerows(rows)

    def install(self):
        return import_csv(self.csv, self.db, 'synthetic', 'test-1', 'test fixture')

    def session(self):
        session = ScheduleSession(self.db)
        self.addCleanup(session.close)
        return session

    def test_offsets_overnight_and_boundaries(self):
        self.write([
            ['UAL123', 'KORD', 'KDEN', '2026-12-31T23:00:00-06:00', '2026-12-31T22:30:00-06:00', '2027-01-01T02:00:00-06:00'],
            ['UAL123', 'KORD', 'KIAH', '2027-01-01T08:00:00-06:00', '2027-01-01T07:30:00-06:00', '2027-01-01T10:00:00-06:00'],
        ])
        self.install()
        session = self.session()
        self.assertEqual(session.resolve(' ual123 ', timestamp('2027-01-01T07:00:00Z'))['destination'], 'KDEN')
        self.assertIsNone(session.resolve('UAL123', timestamp('2027-01-01T08:00:00Z')))
        self.assertEqual(session.resolve('UAL123', timestamp('2027-01-01T14:00:00Z'))['destination'], 'KIAH')

    def test_overlap_unknown_and_failed_import_preserves_previous(self):
        row = ['UAL123', 'KORD', 'KDEN', '2026-12-31T12:00:00Z', '2026-12-31T11:00:00Z', '2026-12-31T15:00:00Z']
        self.write([row, [*row[:2], 'KIAH', *row[3:]]])
        self.install()
        self.assertIsNone(self.session().resolve('UAL123', timestamp(row[3])))
        self.write([[*row[:3], '2026-12-31T12:00:00', *row[4:]]])
        with self.assertRaises(ValueError):
            self.install()
        self.assertIsNone(self.session().resolve('UAL123', timestamp(row[3])))
        self.assertIsNone(self.session().resolve('UAL123', timestamp('2026-12-31T17:00:00Z')))

    def test_feed_preserves_partial_telemetry_and_evidence(self):
        self.write([['UAL123', 'KORD', 'KDEN', '2026-12-31T12:00:00Z', '2026-12-31T11:00:00Z', '2026-12-31T15:00:00Z']])
        self.install()
        now = timestamp('2026-12-31T12:10:00Z')
        snapshot = self.root / 'aircraft.json'
        snapshot.write_text(json.dumps({'now': now, 'aircraft': [
            {'hex': 'ABC123', 'flight': 'UAL123', 'lat': 40, 'lon': -90, 'seen': 0, 'seen_pos': 0},
            {'hex': 'DEF123', 'lat': 40, 'lon': -90, 'seen': 0, 'seen_pos': 0}]}))
        class Store:
            def get_aircraft(self, _): return {}
        feed = FlightFeed(Store(), snapshot, clock=lambda: now, schedule_path=self.db)
        flights = feed.flights()['flights']
        self.assertEqual(flights[0]['destination'], 'KDEN')
        self.assertFalse(flights[0]['scheduled_route']['flight_instance_verified'])
        self.assertIsNone(flights[1]['scheduled_route'])
        feed.schedule_path = self.root / 'missing.db'
        self.assertEqual(len(feed.flights()['flights']), 2)

    def test_missing_offset_and_invalid_callsign(self):
        with self.assertRaises(ValueError):
            timestamp('2026-12-31T12:00:00')
        self.write([['BAD!', 'KORD', 'KDEN', '2026-12-31T12:00:00Z', '2026-12-31T11:00:00Z', '2026-12-31T15:00:00Z']])
        with self.assertRaises(ValueError):
            self.install()


if __name__ == '__main__':
    unittest.main()
