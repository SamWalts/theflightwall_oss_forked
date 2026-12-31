"""Offline scheduled-route windows. Input is an explicitly licensed local CSV."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from datetime import datetime, timezone

FIELDS = ['callsign', 'origin', 'destination', 'scheduled_departure', 'match_from', 'match_until']
CALLSIGN = re.compile(r'(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{3,8}')
AIRPORT = re.compile(r'[A-Z0-9]{4}')
MAX_LINE = 8192
MAX_ROWS = 2_000_000


def callsign_key(value):
    if not isinstance(value, str) or len(value) > 16:
        return None
    value = value.strip().upper()
    return value if CALLSIGN.fullmatch(value) else None


def timestamp(value):
    # Require an explicit offset, including across DST transitions and midnight.
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('timestamps require an explicit UTC offset')
    return parsed.astimezone(timezone.utc).timestamp()


def import_csv(source, destination, source_name, revision, license_name):
    for value in (source_name, revision, license_name):
        if not value or len(value) > 128 or any(ord(c) < 32 for c in value):
            raise ValueError('source, revision and license must be nonempty bounded labels')
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.schedule-', suffix='.sqlite3', dir=destination.parent)
    os.close(fd)
    digest = hashlib.sha256()
    conn = None
    try:
        conn = sqlite3.connect(name)
        conn.executescript('''PRAGMA cache_size=-1024; PRAGMA mmap_size=0; PRAGMA temp_store=FILE;
          CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
          CREATE TABLE schedules (callsign TEXT NOT NULL, origin TEXT NOT NULL, destination TEXT NOT NULL,
            departure REAL NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
            PRIMARY KEY(callsign, start, end, origin, destination, departure)) WITHOUT ROWID;
          PRAGMA user_version=1;''')
        count = 0
        with Path(source).open('rb') as stream:
            def read_row():
                raw = stream.readline(MAX_LINE + 1)
                if len(raw) > MAX_LINE:
                    raise ValueError('CSV line exceeds limit')
                digest.update(raw)
                if not raw:
                    return None
                return next(csv.reader([raw.decode('utf-8-sig')], strict=True))
            if read_row() != FIELDS:
                raise ValueError('CSV header must be ' + ','.join(FIELDS))
            while True:
                row = read_row()
                if row is None:
                    break
                count += 1
                if count > MAX_ROWS or len(row) != len(FIELDS):
                    raise ValueError('too many rows or invalid CSV row')
                call, origin, dest, departure, start, end = row
                call = callsign_key(call)
                origin, dest = origin.strip().upper(), dest.strip().upper()
                if not call or not AIRPORT.fullmatch(origin) or not AIRPORT.fullmatch(dest) or origin == dest:
                    raise ValueError('invalid callsign or airport pair')
                departure, start, end = map(timestamp, (departure, start, end))
                if not start <= departure < end or end - start > 36 * 3600:
                    raise ValueError('window must contain departure and be at most 36 hours')
                conn.execute('INSERT INTO schedules VALUES (?,?,?,?,?,?)', (call, origin, dest, departure, start, end))
        if not count:
            raise ValueError('empty schedule')
        conn.executemany('INSERT INTO metadata VALUES (?,?)', [
            ('source', source_name), ('revision', revision), ('license', license_name),
            ('sha256', digest.hexdigest()), ('rows', str(count))])
        conn.commit()
        if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('schedule integrity check failed')
        conn.close()
        conn = None
        os.replace(name, destination)
        return count
    finally:
        if conn is not None:
            conn.close()
        if os.path.exists(name):
            os.unlink(name)


class ScheduleSession:
    def __init__(self, path=None):
        self.conn = None
        self.meta = {}
        if path is None:
            return
        try:
            self.conn = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)
            self.conn.execute('PRAGMA cache_size=-1024')
            self.conn.execute('PRAGMA mmap_size=0')
            self.conn.execute('PRAGMA temp_store=FILE')
            if self.conn.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise ValueError('unsupported schedule version')
            for key in ('source', 'revision', 'license', 'sha256'):
                row = self.conn.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
                if not row or not isinstance(row[0], str) or not 0 < len(row[0]) <= 128:
                    raise ValueError('invalid schedule metadata')
                self.meta[key] = row[0]
        except (OSError, ValueError, sqlite3.Error):
            self.close()

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def resolve(self, callsign, observed_at):
        key = callsign_key(callsign)
        if not self.conn or not key:
            return None
        try:
            rows = self.conn.execute('''SELECT origin,destination,departure FROM schedules
                WHERE callsign=? AND start<=? AND end>? LIMIT 129''', (key, observed_at, observed_at)).fetchall()
        except sqlite3.Error:
            return None
        if not rows or len(rows) > 128 or len({(r[0], r[1]) for r in rows}) != 1:
            return None
        origin, destination, departure = rows[0]
        return {'kind': 'scheduled', 'origin': origin, 'destination': destination,
                'scheduled_departure_utc': datetime.fromtimestamp(departure, timezone.utc).isoformat().replace('+00:00', 'Z') if len(rows) == 1 else None,
                'source': self.meta['source'], 'revision': self.meta['revision'],
                'flight_instance_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    imp = sub.add_parser('import')
    for arg in ('csv', 'database', 'source', 'revision', 'license'):
        imp.add_argument('--' + arg, required=True)
    lookup = sub.add_parser('lookup')
    lookup.add_argument('--database', required=True)
    lookup.add_argument('callsign')
    lookup.add_argument('--at', required=True, help='Observation time with UTC offset')
    args = parser.parse_args()
    try:
        if args.command == 'import':
            print('Imported', import_csv(args.csv, args.database, args.source, args.revision, args.license), 'rows')
        else:
            session = ScheduleSession(args.database)
            try:
                print(json.dumps(session.resolve(args.callsign, timestamp(args.at)), indent=2))
            finally:
                session.close()
    except (ValueError, OSError, sqlite3.Error, csv.Error) as error:
        parser.exit(1, f'Schedule maintenance failed: {error}\n')


if __name__ == '__main__':
    main()
