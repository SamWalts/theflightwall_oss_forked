from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import dataset_worker as worker
import schedule_sync
import route_sync


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_airports_publish_and_failed_update(self):
        source = self.root / "airports.csv"
        source.write_text("ident,type,name,latitude_deg,longitude_deg,gps_code,iata_code\n"
                          "KORD,large_airport,Chicago,41.9,-87.9,KORD,ORD\n")
        def download(_, dest):
            shutil.copyfile(source, dest)
            return str(source.stat().st_size)
        with patch.object(worker, "download", side_effect=download):
            first = worker.publish(self.root, "ourairports", "https://example.test")
            active = self.root / "ourairports/active.json"
            self.assertEqual(json.loads(active.read_text())["generation"], first["generation"])
            db = self.root / "ourairports" / first["generation"] / "data.sqlite3"
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT iata FROM airports").fetchone(), ("ORD",))
            self.assertEqual(worker.publish(self.root, "ourairports", "https://example.test"), first)
            source.write_text("bad")
            # Force a different digest for the failed import.
            with self.assertRaises(ValueError):
                worker.publish(self.root, "ourairports", "https://example.test")
            self.assertEqual(json.loads(active.read_text())["generation"], first["generation"])

    def test_bts_zip_and_month_validation(self):
        path = self.root / "month.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("month.csv", "FL_DATE,OP_UNIQUE_CARRIER,OP_CARRIER_FL_NUM,ORIGIN,DEST,CRS_DEP_TIME,CANCELLED,DIVERTED,CRS_ELAPSED_TIME\n"
                             "2026-01-02,UA,00123,ORD,DEN,0800,0.00,0.00,120.00\n")
        with closing(sqlite3.connect(":memory:")) as conn:
            self.assertEqual(worker.bts_import(conn, path, "2026-01"), 1)
            self.assertEqual(conn.execute("SELECT flight_number,scheduled_departure_local FROM flights").fetchone(),
                             ("00123", "0800"))
            self.assertEqual(conn.execute("SELECT scheduled_minutes FROM flights").fetchone(), (120,))
        with closing(sqlite3.connect(":memory:")) as conn, self.assertRaises(ValueError):
            worker.bts_import(conn, path, "2026-02")
        with self.assertRaises(ValueError):
            worker.bts_url("../../bad")

    def test_airport_zones_import(self):
        path = self.root / "zones.csv"
        path.write_text("icao,iata,tz\nKORD,ORD,America/Chicago\nKXXX,XXX,Invalid/Zone\n")
        with closing(sqlite3.connect(":memory:")) as conn:
            self.assertEqual(worker.zones_import(conn, path), 1)
            self.assertEqual(conn.execute("SELECT timezone FROM zones WHERE iata='ORD'").fetchone(),
                             ("America/Chicago",))

    def test_schedule_sync_keeps_last_good(self):
        source = self.root / "source.csv"
        source.write_text("callsign,origin,destination,scheduled_departure,match_from,match_until\n"
                          "UAL123,KORD,KDEN,2026-01-02T12:00:00Z,2026-01-02T11:00:00Z,2026-01-02T15:00:00Z\n")
        db = self.root / "schedule.sqlite3"
        def download(_, dest):
            import hashlib
            shutil.copyfile(source, dest)
            return hashlib.sha256(source.read_bytes()).hexdigest()
        with patch.object(schedule_sync, "download", side_effect=download):
            schedule_sync.sync("https://example.test/schedule.csv", db, "test", "synthetic")
            original = db.read_bytes()
            source.write_text("invalid")
            with self.assertRaises(ValueError):
                schedule_sync.sync("https://example.test/schedule.csv", db, "test", "synthetic")
            self.assertEqual(db.read_bytes(), original)
        with self.assertRaises(ValueError):
            schedule_sync.sync("https://user:secret@example.test/data", db, "test", "test")

    def test_vrs_latest_resolves_and_skips_active_revision(self):
        revision = "a" * 40
        pointer = self.root / "active.json"
        pointer.write_text(json.dumps({"active": "generation", "previous": None}))
        # Exercise the orchestration without contacting GitHub or importing VRS.
        with patch.object(route_sync.subprocess, "run") as request, \
             patch.object(route_sync, "read_pointer", return_value={"active": "generation"}), \
             patch.object(route_sync, "read_small_json", return_value={
                 "revision": revision, "selected_airlines": ["BAW", "UAL"]}), \
             patch.object(route_sync, "import_generation") as importer:
            request.return_value.stdout = (revision + "\trefs/heads/main\n").encode()
            self.assertEqual(route_sync.sync(self.root, "latest", "UAL,BAW"), "Already active")
            importer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
