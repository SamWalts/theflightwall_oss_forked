#!/usr/bin/env python3
"""Maintenance-only downloads for OurAirports and BTS on-time history."""
import argparse
import csv
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import tempfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import urllib.error
import urllib.request
import uuid
import zipfile

AIRPORT_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
ZONES_URL = "https://raw.githubusercontent.com/mborsetti/airportsdata/main/airportsdata/airports.csv"
ZONES_LICENSE = "https://raw.githubusercontent.com/mborsetti/airportsdata/main/LICENSE"
BTS_BASE = "https://transtats.bts.gov/PREZIP/"
CHUNK = 65536
MAX_DOWNLOAD = 256 * 1024 * 1024
MAX_EXPANDED = 2 * 1024 * 1024 * 1024
MAX_LINE = 128 * 1024
MAX_RECORD = 256 * 1024


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def bts_url(month):
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
        raise ValueError("month must be YYYY-MM")
    year, number = month.split("-")
    return BTS_BASE + f"On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{int(number)}.zip"


def download(url, path):
    digest = hashlib.sha256()
    size = 0
    request = urllib.request.Request(url, headers={"User-Agent": "FlightWall-dataset-worker/1"})
    with urllib.request.urlopen(request, timeout=60) as response, path.open("xb") as out:
        if not response.geturl().startswith("https://"):
            raise ValueError("download redirected away from HTTPS")
        expected = response.headers.get("Content-Length")
        if expected and int(expected) > MAX_DOWNLOAD:
            raise ValueError("download exceeds limit")
        while chunk := response.read(CHUNK):
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise ValueError("download exceeds limit")
            digest.update(chunk)
            out.write(chunk)
        if expected and size != int(expected):
            raise ValueError("incomplete download")
        out.flush()
        os.fsync(out.fileno())
    return digest.hexdigest()


class BoundedLines:
    """Limit physical lines and logical CSV records, including quoted newlines."""
    def __init__(self, stream):
        self.stream = stream
        self.used = 0

    def __iter__(self):
        return self

    def __next__(self):
        line = self.stream.readline(MAX_LINE + 1)
        if not line:
            raise StopIteration
        self.used += len(line)
        if len(line) > MAX_LINE or self.used > MAX_RECORD:
            raise ValueError("CSV record exceeds limit")
        return line


def records(stream):
    lines = BoundedLines(stream)
    reader = csv.reader(lines, strict=True)
    while True:
        lines.used = 0
        try:
            yield next(reader)
        except StopIteration:
            return


def check_zip_directory(path):
    # zipfile reads its entire central directory. Bound it before opening.
    size = path.stat().st_size
    with path.open("rb") as f:
        f.seek(max(0, size - 65557))
        tail = f.read(65557)
    offset = tail.rfind(b"PK\x05\x06")
    if offset < 0 or len(tail) - offset < 22:
        raise ValueError("invalid ZIP end record")
    if offset >= 20 and tail[offset - 20:offset - 16] == b"PK\x06\x07":
        raise ValueError("ZIP64 is not supported")
    _, disk, directory_disk, disk_entries, entries, directory_size, directory_offset, comment = struct.unpack_from("<4s4H2LH", tail, offset)
    if (disk or directory_disk or disk_entries != entries or entries > 128 or
            directory_size > 128 * 1024 or directory_offset + directory_size > size or
            offset + 22 + comment != len(tail)):
        raise ValueError("unsupported or oversized ZIP directory")


def airport_import(conn, path):
    conn.execute("CREATE TABLE airports (ident TEXT PRIMARY KEY, icao TEXT, iata TEXT, name TEXT, latitude REAL, longitude REAL, type TEXT) WITHOUT ROWID")
    conn.execute("CREATE INDEX airports_icao ON airports(icao)")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = records(stream)
        header = next(rows, [])
        required = ["ident", "name", "latitude_deg", "longitude_deg", "type"]
        if not all(k in header for k in required) or not ("gps_code" in header or "icao_code" in header):
            raise ValueError("unexpected OurAirports header")
        indexes = {k: header.index(k) for k in header}
        def value(row, key):
            i = indexes.get(key)
            return row[i].strip() if i is not None and i < len(row) else ""
        count = 0
        for row in rows:
            if len(row) != len(header):
                raise ValueError("invalid airport row")
            ident = value(row, "ident")
            lat, lon = float(value(row, "latitude_deg")), float(value(row, "longitude_deg"))
            if not ident or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("invalid airport coordinates or identifier")
            icao = value(row, "icao_code") or value(row, "gps_code")
            conn.execute("INSERT INTO airports VALUES (?,?,?,?,?,?,?)", (ident, icao or None,
                value(row, "iata_code") or None, value(row, "name"), lat, lon, value(row, "type")))
            count += 1
        return count


def zones_import(conn, path):
    conn.execute("CREATE TABLE zones (icao TEXT PRIMARY KEY, iata TEXT, timezone TEXT NOT NULL) WITHOUT ROWID")
    conn.execute("CREATE INDEX zones_iata ON zones(iata)")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = records(stream)
        header = next(rows, [])
        if not all(key in header for key in ("icao", "iata", "tz")):
            raise ValueError("unexpected airportsdata header")
        indexes = [header.index(key) for key in ("icao", "iata", "tz")]
        count = 0
        for row in rows:
            if len(row) != len(header):
                raise ValueError("invalid timezone row")
            icao, iata, zone = (row[i].strip() for i in indexes)
            if not icao or not iata or not zone:
                continue
            if not re.fullmatch(r"[A-Z0-9]{3}", iata) or len(icao) > 8 or len(zone) > 80:
                raise ValueError("invalid airport timezone")
            try:
                ZoneInfo(zone)
            except (ValueError, ZoneInfoNotFoundError):
                continue
            conn.execute("INSERT INTO zones VALUES (?,?,?)", (icao, iata, zone))
            count += 1
        return count


def bts_import(conn, path, month):
    conn.execute("""CREATE TABLE flights (id INTEGER PRIMARY KEY, flight_date TEXT NOT NULL,
        carrier TEXT NOT NULL, flight_number TEXT NOT NULL, origin_iata TEXT NOT NULL,
        destination_iata TEXT NOT NULL, scheduled_departure_local TEXT NOT NULL,
        cancelled INTEGER NOT NULL, diverted INTEGER NOT NULL, scheduled_minutes INTEGER)""")
    conn.execute("CREATE INDEX flights_number_date ON flights(carrier,flight_number,flight_date)")
    check_zip_directory(path)
    with zipfile.ZipFile(path) as archive:
        candidates = [i for i in archive.infolist() if i.filename.lower().endswith(".csv") and not i.is_dir()]
        if len(candidates) != 1 or candidates[0].file_size > MAX_EXPANDED:
            raise ValueError("expected one bounded BTS CSV")
        with archive.open(candidates[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            rows = records(stream)
            header = next(rows, [])
            keys = [h.strip().upper() for h in header]
            aliases = [("FL_DATE", "FLIGHTDATE"), ("OP_UNIQUE_CARRIER", "OP_CARRIER", "REPORTING_AIRLINE"),
                ("OP_CARRIER_FL_NUM", "FLIGHT_NUMBER_REPORTING_AIRLINE"), ("ORIGIN",),
                ("DEST",), ("CRS_DEP_TIME", "CRSDEPTIME"), ("CANCELLED",), ("DIVERTED",)]
            try:
                indexes = [next(keys.index(k) for k in group if k in keys) for group in aliases]
            except StopIteration:
                raise ValueError("unexpected BTS header") from None
            count = 0
            duration_index = next((keys.index(k) for k in ("CRS_ELAPSED_TIME", "CRSELAPSEDTIME") if k in keys), None)
            for row in rows:
                if len(row) != len(header):
                    raise ValueError("invalid BTS row")
                day, carrier, flight, origin, dest, dep, cancelled, diverted = (row[i].strip() for i in indexes)
                if not day.startswith(month + "-") or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
                    raise ValueError("BTS date outside requested month")
                if cancelled not in ("0", "1", "0.00", "1.00") or diverted not in ("0", "1", "0.00", "1.00"):
                    raise ValueError("invalid BTS flags")
                # Preserve local HHMM as reported, including 2400. No timezone is inferred.
                duration = row[duration_index].strip() if duration_index is not None else ""
                try:
                    minutes = int(float(duration))
                    if not 0 < minutes <= 1200:
                        minutes = None
                except (ValueError, OverflowError):
                    minutes = None
                conn.execute("INSERT INTO flights(flight_date,carrier,flight_number,origin_iata,destination_iata,scheduled_departure_local,cancelled,diverted,scheduled_minutes) VALUES (?,?,?,?,?,?,?,?,?)",
                    (day, carrier, flight, origin, dest, dep, int(float(cancelled)), int(float(diverted)), minutes))
                count += 1
            return count


def publish(root, dataset, url, month=None):
    base = Path(root) / dataset
    base.mkdir(parents=True, exist_ok=True)
    with (base / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stage = Path(tempfile.mkdtemp(prefix=".staging-", dir=base))
        try:
            payload = stage / "download"
            sha = download(url, payload)
            pointer = base / "active.json"
            existing = base / (month + ".json") if dataset == "bts" else pointer
            if existing.exists():
                with existing.open() as f:
                    active = json.load(f)
                if active.get("sha256") == sha and active.get("month") == month and active.get("schema_version") == 2:
                    return active
            db = stage / "data.sqlite3"
            conn = sqlite3.connect(db)
            try:
                conn.executescript("PRAGMA cache_size=-1024; PRAGMA mmap_size=0; PRAGMA temp_store=FILE; CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT) WITHOUT ROWID;")
                count = (airport_import(conn, payload) if dataset == "ourairports" else
                         zones_import(conn, payload) if dataset == "airportzones" else bts_import(conn, payload, month))
                if not count:
                    raise ValueError("empty dataset")
                license_name = {"ourairports": "Public domain", "airportzones": "MIT", "bts": "US DOT BTS public data; cite BTS"}[dataset]
                if dataset == "airportzones":
                    download(ZONES_LICENSE, stage / "LICENSE")
                    with (stage / "LICENSE").open("rb") as notice:
                        valid_license = b"MIT License" in notice.read(8192)
                    if not valid_license:
                        raise ValueError("unexpected airportsdata license")
                manifest = dict(schema_version=2, dataset=dataset, source_url=url, license=license_name, sha256=sha,
                    rows=count, month=month, retrieved_at=datetime.now(timezone.utc).isoformat(),
                    generation=uuid.uuid4().hex)
                conn.executemany("INSERT INTO metadata VALUES (?,?)", ((k, str(v)) for k, v in manifest.items()))
                conn.commit()
                if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("database integrity check failed")
            finally:
                conn.close()
            payload.unlink()
            (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            with db.open("rb") as f:
                os.fsync(f.fileno())
            with (stage / "manifest.json").open("rb") as f:
                os.fsync(f.fileno())
            generation = base / manifest["generation"]
            os.replace(stage, generation)
            sync_directory(base)
            temp = base / (".active-" + uuid.uuid4().hex)
            temp.write_text(json.dumps(manifest) + "\n")
            with temp.open("rb") as f:
                os.fsync(f.fileno())
            os.replace(temp, pointer)
            sync_directory(base)
            if dataset == "bts":
                month_pointer = base / (month + ".json")
                temp = base / (".month-" + uuid.uuid4().hex)
                temp.write_text(json.dumps(manifest) + "\n")
                os.replace(temp, month_pointer)
                sync_directory(base)
            return manifest
        finally:
            if stage.exists():
                shutil.rmtree(stage)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=("ourairports", "airportzones", "bts"))
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--month", help="BTS reporting month YYYY-MM; default is two months ago")
    p.add_argument("--backfill-months", type=int, default=1, help="BTS months ending at the selected month, maximum 6")
    p.add_argument("--missing-only", action="store_true", help="skip existing current-schema BTS months")
    args = p.parse_args()
    if not 1 <= args.backfill_months <= 6 or (args.month and args.backfill_months != 1):
        p.error("use 1–6 backfill months without an explicit --month")
    if args.dataset == "bts" and not args.month:
        now = datetime.now(timezone.utc)
        year, month = divmod(now.year * 12 + now.month - 1 - 2, 12)
        args.month = f"{year:04d}-{month + 1:02d}"
    try:
        if args.dataset == "bts" and (args.backfill_months > 1 or args.missing_only):
            from route_reference import read_small_json
            year, month = map(int, args.month.split("-"))
            for offset in reversed(range(args.backfill_months)):
                y, m = divmod(year * 12 + month - 1 - offset, 12)
                selected = f"{y:04d}-{m + 1:02d}"
                pointer = args.data_dir / "bts" / (selected + ".json")
                if args.missing_only and pointer.exists() and read_small_json(pointer).get("schema_version") == 2:
                    continue
                print(json.dumps(publish(args.data_dir, "bts", bts_url(selected), selected)))
            return
        url = AIRPORT_URL if args.dataset == "ourairports" else ZONES_URL if args.dataset == "airportzones" else bts_url(args.month)
        print(json.dumps(publish(args.data_dir, args.dataset, url, args.month), indent=2))
    except (OSError, ValueError, sqlite3.Error, csv.Error, zipfile.BadZipFile) as e:
        p.exit(1, f"Dataset maintenance failed: {e}\n")


if __name__ == "__main__":
    main()
